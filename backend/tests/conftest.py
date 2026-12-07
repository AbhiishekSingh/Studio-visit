"""Tests run against a real PostgreSQL database (FCV_TEST_DATABASE_URL), rebuilt with Alembic at the start
of the session. Each test runs inside a transaction that is rolled back, so tests do not affect each other."""
import os
import subprocess
import sys

os.environ.setdefault("FCV_ENV", "test")
os.environ.setdefault("FCV_EMAIL_BACKEND", "console")
os.environ.setdefault("FCV_EMAIL_SEND_IMMEDIATELY", "false")
TEST_URL = os.environ.get("FCV_TEST_DATABASE_URL", "postgresql+psycopg://postgres@localhost:5432/fcvisit_test")
os.environ["FCV_DATABASE_URL"] = TEST_URL

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, select, text  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.core import clock  # noqa: E402
from app.core import db as dbmod  # noqa: E402
from app.core.config import get_settings  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.fixture(scope="session")
def engine():
    admin_url = TEST_URL.rsplit("/", 1)[0] + "/postgres"
    name = TEST_URL.rsplit("/", 1)[1]
    adm = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    with adm.connect() as c:
        c.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        c.execute(text(f'CREATE DATABASE "{name}"'))
    adm.dispose()
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=ROOT, check=True, env={**os.environ}, capture_output=True)
    eng = dbmod.set_engine(TEST_URL)
    from app.seed import seed_masters
    with Session(eng) as s:
        seed_masters(s)
    yield eng
    eng.dispose()


@pytest.fixture()
def db(engine):
    conn = engine.connect()
    outer = conn.begin()
    s = Session(bind=conn, join_transaction_mode="create_savepoint", expire_on_commit=True, autoflush=False)
    yield s
    s.close()
    outer.rollback()
    conn.close()
    clock.shift(reset=True)


@pytest.fixture()
def client(db, monkeypatch):
    from app.core.db import get_db
    from app.main import app
    from app.api.routers import misc
    misc._hits.clear()

    def _get_db():
        yield db
    app.dependency_overrides[get_db] = _get_db
    monkeypatch.setattr(dbmod, "session", lambda: _NoClose(db))
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


class _NoClose:
    def __init__(self, s):
        self.s = s

    def __enter__(self):
        return self.s

    def __exit__(self, *a):
        return False

    def __getattr__(self, k):
        return getattr(self.s, k)


PASSWORD = "Studio@2026"
EMAILS = {"sa": "rohan.mehta@example.com", "sta": "kavita.iyer@example.com", "sm1": "arjun.batra@example.com",
          "sm2": "emily.carter@example.com", "sm3": "lakshmi.raman@example.com", "dd1": "sneha.kulkarni@example.com",
          "dd2": "farhan.qureshi@example.com"}


class Api:
    """Small helper: one signed-in user per instance."""
    def __init__(self, client, who):
        self.c = client
        r = client.post("/api/auth/login", json={"email": EMAILS[who], "password": PASSWORD})
        assert r.status_code == 200, r.text
        self.h = {"Authorization": f"Bearer {r.json()['access_token']}"}
        self.refresh_cookie = r.cookies.get("fcv_refresh")

    def get(self, url, **kw):
        return self.c.get("/api" + url, headers=self.h, **kw)

    def post(self, url, json=None, **kw):
        return self.c.post("/api" + url, headers=self.h, json=json or {}, **kw)

    def put(self, url, json=None, **kw):
        return self.c.put("/api" + url, headers=self.h, json=json or {}, **kw)

    def delete(self, url, **kw):
        return self.c.delete("/api" + url, headers=self.h, **kw)

    def ok(self, method, url, json=None, status=(200, 201), **kw):
        r = getattr(self, method)(url, json=json, **kw) if method != "get" and method != "delete" else getattr(self, method)(url, **kw)
        assert r.status_code in (status if isinstance(status, tuple) else (status,)), f"{method} {url}: {r.status_code} {r.text}"
        return r.json() if r.content else None


@pytest.fixture()
def api(client):
    cache = {}

    def make(who):
        if who not in cache:
            cache[who] = Api(client, who)
        return cache[who]
    return make


@pytest.fixture()
def ids(db):
    from app.models import Courier, Sample, SampleType, Studio, User
    st = {s.code: s.id for s in db.scalars(select(Studio))}
    samples = [s.id for s in db.scalars(select(Sample).join(SampleType).where(Sample.active, SampleType.unit == "pcs").order_by(Sample.code))]
    yardage = [s.id for s in db.scalars(select(Sample).join(SampleType).where(Sample.active, SampleType.name == "Yardage").order_by(Sample.code))]
    users = {u.email: u.id for u in db.scalars(select(User))}
    couriers = {c.name: c.id for c in db.scalars(select(Courier))}
    return {"studio": st, "swatch": samples, "yardage": yardage, "user": users, "courier": couriers}


def make_customer(a, name="Test Customer", email="test.customer@shop.example", mobile="+91 90000 00001", home=None, **kw):
    body = {"name": name, "email": email, "mobile": mobile, "city": "Noida", **kw}
    if home:
        body["home_studio_id"] = str(home)
    return a.ok("post", "/customers", body)


def issue_visit(a, customer_id, studio_id, samples, ack=True, reason="Customer wants more options"):
    v = a.ok("post", "/visits", {"customer_id": customer_id, "studio_id": str(studio_id), "visit_date": clock.local_date("Asia/Kolkata").isoformat()
                                 if studio_id else None, "purpose": "Seasonal sourcing", "alert_acknowledged": ack, "override_reason": reason,
                                 "open_draft_ack": True})
    for s in samples:
        v = a.ok("post", f"/visits/{v['id']}/lines", {"sample_id": str(s)})
    return a.ok("post", f"/visits/{v['id']}/checkout", {})


def token_of(db, visit_id):
    from app.core.security import decrypt
    from app.models import Issue
    import uuid as _u
    i = db.scalar(select(Issue).where(Issue.visit_id == _u.UUID(visit_id)))
    db.refresh(i)
    return decrypt(i.token.token_enc)
