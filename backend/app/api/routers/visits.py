import uuid
from datetime import date
from decimal import Decimal

from fastapi import APIRouter, BackgroundTasks, Depends
from pydantic import BaseModel, ConfigDict, Field

from app.api import serial
from app.api.deps import ready_ctx
from app.core.errors import Invalid
from app.core.security import decrypt
from app.services import audit, reports
from app.services import emails as email_svc
from app.services import visits as svc
from app.services.context import Ctx

router = APIRouter(prefix="/visits", tags=["visits"])


class StartIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    customer_id: uuid.UUID
    studio_id: uuid.UUID
    visit_date: date
    purpose: str
    contact: str = Field("", max_length=80)
    remarks: str = Field("", max_length=500)
    alert_acknowledged: bool = False
    override_reason: str = Field("", max_length=500)
    open_draft_ack: bool = False


class LineIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sample_id: uuid.UUID
    qty: Decimal | None = None
    version: int | None = None


class QtyIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    qty: Decimal
    version: int | None = None


class VersionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: int | None = None


class CancelIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str
    remarks: str = Field("", max_length=500)


class FeedbackIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    rating: int
    interest: str
    channel: str
    comment: str = Field("", max_length=500)


class AddIn(BaseModel):
    sample_id: uuid.UUID
    qty: Decimal


class CorrectIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str = Field(max_length=500)
    qty: dict[uuid.UUID, Decimal] = {}
    remove: list[uuid.UUID] = []
    add: list[AddIn] = []
    customer_id: uuid.UUID | None = None
    email: str = Field("", max_length=120)
    resend: bool = False


class ReasonIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str = Field(max_length=500)


class ResendIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    resend: bool = True


def _v(c: Ctx, v):
    return serial.visit(v, c)


@router.get("")
def list_(status: str = "", studio_id: uuid.UUID | None = None, customer_id: uuid.UUID | None = None, date_from: date | None = None,
          date_to: date | None = None, q: str = "", feedback: str = "", limit: int = 50, offset: int = 0, c: Ctx = Depends(ready_ctx)):
    rows, total = svc.list_visits(c, status, studio_id, customer_id, date_from, date_to, q, feedback, limit, offset)
    return {"items": [serial.visit_row(v) for v in rows], "total": total}


@router.get("/pending/{customer_id}")
def pending(customer_id: uuid.UUID, c: Ctx = Depends(ready_ctx)):
    """Pending-feedback alert shown before a new visit is started (CR 3.1)."""
    c.require("visit.create")
    return svc.pending_for(c, customer_id)


@router.post("", status_code=201)
def start(body: StartIn, c: Ctx = Depends(ready_ctx)):
    d = body.model_dump()
    v = svc.start_visit(c, d, d.pop("alert_acknowledged"), d.pop("override_reason"), d.pop("open_draft_ack"))
    return _v(c, v)


@router.get("/drafts")
def drafts(state: str = "open", studio_id: uuid.UUID | None = None, person_id: uuid.UUID | None = None, date_from: date | None = None,
           date_to: date | None = None, q: str = "", idle_days: int | None = None, sort: str = "recent", limit: int = 50, offset: int = 0,
           c: Ctx = Depends(ready_ctx)):
    rows, total = svc.list_drafts(c, state, studio_id, person_id, date_from, date_to, q, idle_days, sort, limit, offset)
    return {"items": [serial.draft_row(v) for v in rows], "total": total}


@router.get("/drafts/people")
def draft_people(c: Ctx = Depends(ready_ctx)):
    return svc.draft_people(c)


@router.get("/{visit_id}")
def get(visit_id: uuid.UUID, c: Ctx = Depends(ready_ctx)):
    return _v(c, svc.get_visit(c, visit_id, view=True))


@router.get("/{visit_id}/activity")
def activity(visit_id: uuid.UUID, c: Ctx = Depends(ready_ctx)):
    v = svc.get_visit(c, visit_id)
    return [serial.audit_row(a) for a in reports.record_history(c, [str(v.id)], scope_dd=False)]


@router.get("/{visit_id}/emails")
def emails(visit_id: uuid.UUID, c: Ctx = Depends(ready_ctx)):
    svc.get_visit(c, visit_id)
    rows, _ = email_svc.list_emails(c, visit_id=visit_id, limit=200)
    return [serial.email(e) for e in rows]


# ---- cart ----
@router.post("/{visit_id}/lines")
def add_line(visit_id: uuid.UUID, body: LineIn, c: Ctx = Depends(ready_ctx)):
    return _v(c, svc.add_line(c, visit_id, body.sample_id, body.qty, body.version))


@router.put("/{visit_id}/lines/{line_id}")
def set_qty(visit_id: uuid.UUID, line_id: uuid.UUID, body: QtyIn, c: Ctx = Depends(ready_ctx)):
    return _v(c, svc.set_qty(c, visit_id, line_id, body.qty, body.version))


@router.delete("/{visit_id}/lines/{line_id}")
def remove_line(visit_id: uuid.UUID, line_id: uuid.UUID, version: int | None = None, c: Ctx = Depends(ready_ctx)):
    """Marks the line removed (kept for history); undo with /restore."""
    return _v(c, svc.remove_line(c, visit_id, line_id, version))


@router.post("/{visit_id}/lines/{line_id}/restore")
def restore_line(visit_id: uuid.UUID, line_id: uuid.UUID, c: Ctx = Depends(ready_ctx)):
    return _v(c, svc.restore_line(c, visit_id, line_id))


@router.post("/{visit_id}/take-over")
def take_over(visit_id: uuid.UUID, c: Ctx = Depends(ready_ctx)):
    return _v(c, svc.take_over(c, visit_id))


@router.post("/{visit_id}/save")
def save(visit_id: uuid.UUID, body: VersionIn, c: Ctx = Depends(ready_ctx)):
    return _v(c, svc.save_draft(c, visit_id, body.version))


@router.post("/{visit_id}/cancel")
def cancel(visit_id: uuid.UUID, body: CancelIn, c: Ctx = Depends(ready_ctx)):
    return _v(c, svc.cancel_draft(c, visit_id, body.reason, body.remarks))


@router.get("/{visit_id}/review")
def review(visit_id: uuid.UUID, c: Ctx = Depends(ready_ctx)):
    return svc.review(c, visit_id)


@router.get("/{visit_id}/checkout-check")
def checkout_check(visit_id: uuid.UUID, c: Ctx = Depends(ready_ctx)):
    v = svc.get_visit(c, visit_id)
    return {"errors": svc.checkout_errors(c, v) if v.status == "Draft" else []}


@router.post("/{visit_id}/checkout")
def checkout(visit_id: uuid.UUID, body: VersionIn, bg: BackgroundTasks, c: Ctx = Depends(ready_ctx)):
    out = _v(c, svc.checkout(c, visit_id, body.version))
    bg.add_task(email_svc.send_due_now)
    return out


# ---- after issue ----
@router.post("/{visit_id}/lines/{line_id}/feedback")
def record_feedback(visit_id: uuid.UUID, line_id: uuid.UUID, body: FeedbackIn, c: Ctx = Depends(ready_ctx)):
    return _v(c, svc.record_feedback(c, visit_id, line_id, body.model_dump()))


@router.post("/{visit_id}/correct")
def correct(visit_id: uuid.UUID, body: CorrectIn, bg: BackgroundTasks, c: Ctx = Depends(ready_ctx)):
    d = body.model_dump()
    ch = {"qty": d["qty"], "remove": d["remove"], "add": d["add"], "customer_id": d["customer_id"], "email": d["email"]}
    out = _v(c, svc.correct(c, visit_id, ch, d["reason"], d["resend"]))
    if d["resend"]:
        bg.add_task(email_svc.send_due_now)
    return out


@router.post("/{visit_id}/void")
def void(visit_id: uuid.UUID, body: ReasonIn, c: Ctx = Depends(ready_ctx)):
    return _v(c, svc.void_issue(c, visit_id, body.reason))


@router.post("/{visit_id}/link/revoke")
def revoke(visit_id: uuid.UUID, c: Ctx = Depends(ready_ctx)):
    return _v(c, svc.revoke_link(c, visit_id))


@router.post("/{visit_id}/link/regenerate")
def regenerate(visit_id: uuid.UUID, body: ResendIn, bg: BackgroundTasks, c: Ctx = Depends(ready_ctx)):
    out = _v(c, svc.regenerate_link(c, visit_id, body.resend))
    if body.resend:
        bg.add_task(email_svc.send_due_now)
    return out


@router.get("/{visit_id}/link")
def customer_link(visit_id: uuid.UUID, c: Ctx = Depends(ready_ctx)):
    """The customer's feedback link, for staff to copy and send. Each request is audited."""
    c.require("feedback.record")
    v = svc.get_visit(c, visit_id)
    if svc.link_state(v.issue) != "open":
        raise Invalid("This visit has no working feedback link.")
    audit.log(c, "Feedback link", v.id, v.issue.no, "Customer link copied", "", studio_id=v.studio_id)
    c.db.commit()
    return {"url": email_svc.feedback_url(decrypt(v.issue.token.token_enc)), "expires_at": v.issue.token.expires_at.isoformat()}
