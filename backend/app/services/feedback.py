"""Public, no-sign-in customer feedback through the emailed link (CR 3.4)."""
import re

from sqlalchemy import select

from app.core import clock
from app.core.errors import Invalid, NotFound
from app.core.security import token_hash
from app.models import FeedbackToken, Issue, Visit
from app.services import audit
from app.services.context import CUSTOMER_ACTOR, Ctx
from app.services.rules import clean
from app.services.visits import _validate_feedback, fb_status

TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{40,64}$")
MESSAGES = {"expired": "This feedback link has expired.", "revoked": "This feedback link has been withdrawn.",
            "voided": "This sample issue was cancelled.", "invalid": "This feedback link is not valid."}


def lookup(ctx: Ctx, value: str, lock: bool = False) -> tuple[str, Visit | None, FeedbackToken | None]:
    if not value or not TOKEN_RE.match(value):
        return "invalid", None, None
    q = select(FeedbackToken).where(FeedbackToken.token_hash == token_hash(value))
    t = ctx.db.scalar(q)
    if not t:
        return "invalid", None, None
    issue = ctx.db.get(Issue, t.issue_id)
    vq = select(Visit).where(Visit.id == issue.visit_id)
    v = ctx.db.scalar(vq.with_for_update(of=Visit) if lock else vq)
    if v.status == "Voided":
        return "voided", v, t
    if t.revoked_at or not t.current:
        return "revoked", v, t
    if clock.now() > t.expires_at:
        return "expired", v, t
    return "ok", v, t


def public_view(ctx: Ctx, value: str) -> dict:
    """Only what the customer needs: no prices, staff names, emails or internal ids beyond line ids."""
    code, v, t = lookup(ctx, value)
    if code != "ok":
        out = {"ok": False, "code": code, "message": MESSAGES[code]}
        if v and code in ("expired", "revoked"):
            out["studio"] = v.studio_snap["name"]
        return out
    cs = v.customer_snap or {}
    return {"ok": True, "studio": v.studio_snap["name"], "issue_no": v.issue.no, "first_name": (cs.get("name") or "").split(" ")[0],
            "issued_on": v.issue.issued_at.date().isoformat(), "expires_at": t.expires_at.isoformat(), "status": fb_status(v),
            "lines": [{"id": str(l.id), "code": l.code, "name": l.name, "type": l.type_name, "qty": str(l.qty), "unit": l.unit,
                       "answered": l.fb_status == "Received", "rating": l.fb_rating, "interest": l.fb_interest} for l in v.lines]}


def submit(ctx: Ctx, value: str, line_id: str, d: dict) -> dict:
    code, v, _ = lookup(ctx, value, lock=True)
    if code != "ok":
        raise Invalid(MESSAGES[code], code)
    l = next((x for x in v.lines if str(x.id) == str(line_id)), None)
    if not l:
        raise Invalid("This sample is no longer part of the issue.", "no_line")
    if l.fb_status == "Received":
        raise Invalid("Feedback for this sample was already submitted.", "already")
    _validate_feedback(d)
    c = Ctx(ctx.db, actor_label=CUSTOMER_ACTOR, ip=ctx.ip, request_id=ctx.request_id)
    l.fb_status, l.fb_rating, l.fb_interest, l.fb_comment = "Received", int(d["rating"]), d["interest"], clean(d.get("comment"))[:500]
    l.fb_at, l.fb_source, l.fb_customer_id = clock.now(), "customer", v.customer_id
    audit.log(c, "Feedback", v.id, v.no, "Feedback received", f"{l.code}: {d['rating']}/5, {d['interest']}", studio_id=v.studio_id, customer_id=v.customer_id)
    ctx.db.flush()
    ctx.db.refresh(v)
    if fb_status(v) == "Completed":
        audit.log(c, "Feedback", v.id, v.no, "All feedback received", "Reminders stopped for this visit", studio_id=v.studio_id)
    ctx.db.commit()
    return public_view(ctx, value)


def staff_preview(ctx: Ctx, visit) -> dict:
    """Read-only preview for staff; never exposes the token."""
    if not visit.issue:
        raise NotFound("This visit has no issue.")
    return {"studio": visit.studio_snap["name"], "issue_no": visit.issue.no, "lines": [{"code": l.code, "name": l.name, "answered": l.fb_status == "Received"} for l in visit.lines]}
