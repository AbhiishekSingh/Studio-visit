from app.core import clock
from app.core.config import get_settings
from tests.conftest import issue_visit, make_customer, token_of


def setup_issue(api, ids, db, n=3, name="Feedback Buyer", email="fb@shop.example", mobile="+91 90000 00091"):
    sm = api("sm1")
    c = make_customer(api("sa"), name, email, mobile, home=ids["studio"]["NOI"])
    v = issue_visit(sm, c["id"], ids["studio"]["NOI"], ids["swatch"][12:12 + n])
    return sm, v, token_of(db, v["id"])


def test_public_feedback_flow(client, api, ids, db):
    sm, v, tok = setup_issue(api, ids, db)
    page = client.get(f"/api/public/feedback/{tok}").json()
    assert page["ok"] and len(page["lines"]) == 3 and "email" not in str(page).lower().replace("email reply", "")
    lid = page["lines"][0]["id"]
    r = client.post(f"/api/public/feedback/{tok}/lines/{lid}", json={"rating": 5, "interest": "Interested", "comment": "Lovely"})
    assert r.status_code == 200 and r.json()["status"] == "Partially received"
    r = client.post(f"/api/public/feedback/{tok}/lines/{lid}", json={"rating": 1, "interest": "Not interested"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "already"
    assert client.post(f"/api/public/feedback/{tok}/lines/00000000-0000-0000-0000-000000000000", json={"rating": 3, "interest": "Interested"}).json()["error"]["code"] == "no_line"
    assert client.post(f"/api/public/feedback/{tok}/lines/{page['lines'][1]['id']}", json={"rating": 9, "interest": "Interested"}).status_code == 422
    for bad in ["abc", "0" * 43, tok.upper() if tok.upper() != tok else tok + "x"]:
        assert client.get(f"/api/public/feedback/{bad}").json()["code"] == "invalid"
    # who answered is audited as the customer
    acts = sm.ok("get", f"/visits/{v['id']}/activity")
    assert any(a["actor"] == "Customer (feedback link)" and a["action"] == "Feedback received" for a in acts)


def test_link_regenerate_expire_void(client, api, ids, db):
    sm, v, tok = setup_issue(api, ids, db, 2, "Link Buyer", "link@shop.example", "+91 90000 00092")
    sa = api("sa")
    sa.ok("post", f"/visits/{v['id']}/link/regenerate", {"resend": True})
    assert client.get(f"/api/public/feedback/{tok}").json()["code"] == "revoked"
    new = token_of(db, v["id"])
    assert client.get(f"/api/public/feedback/{new}").json()["ok"]
    clock.shift(days=31)
    assert client.get(f"/api/public/feedback/{new}").json()["code"] == "expired"
    clock.shift(reset=True)
    sa.ok("post", f"/visits/{v['id']}/void", {"reason": "Customer returned samples"})
    assert client.get(f"/api/public/feedback/{new}").json()["code"] == "voided"


def test_public_rate_limit(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "public_rate_per_minute", 3)
    codes = [client.get("/api/public/feedback/" + "a" * 43).status_code for _ in range(5)]
    assert codes[:3] == [200, 200, 200] and codes[3] == 429


def test_worker_sends_and_retries(api, ids, db, monkeypatch):
    from app.services import emails
    sm, v, _ = setup_issue(api, ids, db, 1, "Mail Buyer", "mail@shop.example", "+91 90000 00093")
    monkeypatch.setattr(get_settings(), "email_backend", "fail")
    assert emails.send_due(db)["failed"] >= 1
    e = next(x for x in sm.ok("get", f"/visits/{v['id']}/emails"))
    assert e["status"] == "Failed" and e["next_attempt_at"] and len(e["attempts"]) == 1
    assert sm.post(f"/emails/{e['id']}/retry").status_code == 403  # managers cannot retry
    monkeypatch.setattr(get_settings(), "email_backend", "console")
    sta = api("sta")
    r = sta.ok("post", f"/emails/{e['id']}/retry")
    assert r["status"] == "Sent" and len(r["attempts"]) == 2
    assert sta.post(f"/emails/{e['id']}/retry").status_code == 422  # already sent


def test_retry_refused_when_link_dead(api, ids, db, monkeypatch):
    from app.services import emails
    sm, v, _ = setup_issue(api, ids, db, 1, "Dead Buyer", "dead@shop.example", "+91 90000 00094")
    monkeypatch.setattr(get_settings(), "email_backend", "fail")
    emails.send_due(db)
    sa = api("sa")
    sa.ok("post", f"/visits/{v['id']}/link/regenerate", {"resend": False})
    monkeypatch.setattr(get_settings(), "email_backend", "console")
    e = sm.ok("get", f"/visits/{v['id']}/emails")[0]
    r = sa.post(f"/emails/{e['id']}/retry")
    assert r.status_code == 422 and "no longer works" in r.json()["error"]["messages"][0]


def test_reminders_schedule(api, ids, db):
    from app.services import emails
    sm, v, tok = setup_issue(api, ids, db, 2, "Remind Buyer", "remind@shop.example", "+91 90000 00095")
    emails.send_due(db)
    assert emails.run_reminders(db)["queued"] == 0          # day 0
    clock.shift(days=3)
    q = emails.run_reminders(db)["queued"]
    assert q >= 1
    emails.send_due(db)
    assert all(r[0].id.hex != v["id"].replace("-", "") for r in emails.reminders_due(db))  # one per day
    vv = sm.ok("get", f"/visits/{v['id']}")
    assert vv["issue"]["reminders_sent"] == [3] and vv["issue"]["next_reminder"]["day"] == 7
    # all feedback in: no more reminders
    for l in vv["line_items"]:
        sm.ok("post", f"/visits/{v['id']}/lines/{l['id']}/feedback", {"rating": 3, "interest": "Need more info", "channel": "In person"})
    clock.shift(days=5)
    assert all(str(x[0].id) != v["id"] for x in emails.reminders_due(db))


def test_unconfigured_email_waits_in_queue(api, ids, db, monkeypatch):
    from app.core.config import get_settings
    from sqlalchemy import select
    from app.models import Email
    from app.services import emails as email_svc
    sm1 = api("sm1")
    c = make_customer(api("sa"), "Queue Buyer", "queue@shop.example", "+91 90000 00411", home=ids["studio"]["NOI"])
    v = issue_visit(sm1, c["id"], ids["studio"]["NOI"], ids["swatch"][48:49])
    monkeypatch.setattr(get_settings(), "email_backend", "auto")
    monkeypatch.setattr(get_settings(), "smtp_host", "")
    assert get_settings().email_mode == "unconfigured"
    out = email_svc.send_due(db)
    assert out.get("waiting_for_email_setup", 0) >= 1 and out["sent"] == 0
    e = db.scalar(select(Email).where(Email.subject.contains(v["issue"]["no"])))
    assert e.status == "Queued" and e.attempts == 0 and "not set up" in e.last_error
    sa = api("sa")
    assert sa.post(f"/emails/{e.id}/retry").status_code == 422
    assert api("sa").ok("get", "/emails/status")["mode"] == "unconfigured"
