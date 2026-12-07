"""Public feedback, emails, reports and audit."""
import csv
import io
import time
import uuid
from collections import defaultdict, deque
from datetime import date

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from app.api import serial
from app.api.deps import client_ip, public_ctx, ready_ctx
from app.core.config import get_settings
from app.core.errors import TooMany
from app.services import emails as email_svc
from app.services import feedback, reports
from app.services.context import Ctx

public = APIRouter(prefix="/public", tags=["public"])
router = APIRouter(tags=["reports"])

# Simple per-process limiter. Behind several workers, put the limit at the proxy (nginx) or use Redis.
_hits: dict[str, deque] = defaultdict(deque)


def _rate(request: Request):
    ip, now = client_ip(request) or "?", time.monotonic()
    q = _hits[ip]
    while q and now - q[0] > 60:
        q.popleft()
    if len(q) >= get_settings().public_rate_per_minute:
        raise TooMany("Too many requests. Wait a minute and try again.")
    q.append(now)


class PublicFeedbackIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    rating: int
    interest: str
    comment: str = Field("", max_length=500)


@public.get("/feedback/{token}", dependencies=[Depends(_rate)])
def public_feedback(token: str, c: Ctx = Depends(public_ctx)):
    return feedback.public_view(c, token)


@public.post("/feedback/{token}/lines/{line_id}", dependencies=[Depends(_rate)])
def public_submit(token: str, line_id: str, body: PublicFeedbackIn, c: Ctx = Depends(public_ctx)):
    return feedback.submit(c, token, line_id, body.model_dump())


# ---- emails ----
@router.get("/emails", tags=["emails"])
def emails(status: str = "", kind: str = "", limit: int = 50, offset: int = 0, c: Ctx = Depends(ready_ctx)):
    rows, total = email_svc.list_emails(c, status, kind, None, limit, offset)
    return {"items": [serial.email(e) for e in rows], "total": total}


@router.get("/emails/status", tags=["emails"])
def emails_status(c: Ctx = Depends(ready_ctx)):
    c.require("comms.view")
    return email_svc.status()


@router.post("/emails/{email_id}/retry", tags=["emails"])
def retry(email_id: uuid.UUID, c: Ctx = Depends(ready_ctx)):
    return serial.email(email_svc.retry(c, email_id))


# ---- reports ----
def _csv(name: str, rows: list[dict]):
    buf = io.StringIO()
    if rows:
        flat = [{k: (v if not isinstance(v, (dict, list)) else "" if v is None else str(v)) for k, v in r.items()} for r in rows]
        w = csv.DictWriter(buf, fieldnames=list(flat[0].keys()))
        w.writeheader()
        for r in flat:
            # Neutralise spreadsheet formulas in exported text (CSV injection).
            w.writerow({k: ("'" + v if isinstance(v, str) and v[:1] in "=+-@" else v) for k, v in r.items()})
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": f'attachment; filename="{name}.csv"'})


@router.get("/reports/studio-wise")
def studio_wise(date_from: date | None = None, date_to: date | None = None, studio_id: uuid.UUID | None = None, format: str = "json",
                c: Ctx = Depends(ready_ctx)):
    rows = reports.studio_wise(c, date_from, date_to, studio_id)
    return _csv("studio-wise-visits", rows) if format == "csv" else rows


@router.get("/reports/customer-wise")
def customer_wise(date_from: date | None = None, date_to: date | None = None, studio_id: uuid.UUID | None = None, q: str = "",
                  format: str = "json", c: Ctx = Depends(ready_ctx)):
    rows = reports.customer_wise(c, date_from, date_to, studio_id, q)
    return _csv("customer-wise-visits", rows) if format == "csv" else rows


@router.get("/reports/pending-feedback")
def pending(date_from: date | None = None, date_to: date | None = None, studio_id: uuid.UUID | None = None, format: str = "json",
            c: Ctx = Depends(ready_ctx)):
    rows = reports.pending_feedback(c, date_from, date_to, studio_id)
    return _csv("pending-feedback", rows) if format == "csv" else rows


# ---- audit ----
def _audit_filters(entity: str = "", q: str = "", user_id: uuid.UUID | None = None, entity_id: str = "",
                   studio_id: uuid.UUID | None = None, date_from: date | None = None, date_to: date | None = None,
                   customer_id: str = "") -> reports.AuditFilters:
    return reports.AuditFilters(entity, q, user_id, entity_id, studio_id, date_from, date_to, customer_id)


@router.get("/audit", tags=["audit"])
def audit(f: reports.AuditFilters = Depends(_audit_filters), limit: int = 100, offset: int = 0, c: Ctx = Depends(ready_ctx)):
    rows, total = reports.audit_trail(c, f, limit, offset)
    return {"items": [serial.audit_row(a) for a in rows], "total": total}


@router.get("/audit/customers", tags=["audit"])
def audit_customers(f: reports.AuditFilters = Depends(_audit_filters), limit: int = 50, offset: int = 0, c: Ctx = Depends(ready_ctx)):
    items, total = reports.audit_customers(c, f, limit, offset)
    return {"items": items, "total": total}


@router.get("/audit/people", tags=["audit"])
def audit_people(c: Ctx = Depends(ready_ctx)):
    return reports.audit_actors(c)
