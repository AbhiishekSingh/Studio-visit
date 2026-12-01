import uuid
from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field

from app.api import serial
from app.api.deps import ready_ctx
from app.services import dd as svc
from app.services import reports
from app.services.context import Ctx

router = APIRouter(prefix="/dd", tags=["dd"])


class CreateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    customer_id: uuid.UUID
    date: date
    type: str
    contact: str = Field("", max_length=80)
    purpose: str = Field("", max_length=200)
    notes: str = Field("", max_length=1000)
    override_reason: str = Field("", max_length=500)


class HeaderIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    date: date
    type: str
    contact: str = Field("", max_length=80)
    purpose: str = Field("", max_length=200)
    notes: str = Field("", max_length=1000)
    version: int | None = None


class SampleIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sample_id: uuid.UUID
    version: int | None = None


class QtyIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    qty: Decimal
    version: int | None = None


class FeedbackIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    rating: int
    interest: str
    channel: str
    comment: str = Field("", max_length=500)


class DispatchIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    courier_id: uuid.UUID
    tracking_no: str = Field(max_length=30)
    address: str = Field(max_length=400)
    dispatch_date: date
    delivered_date: date | None = None


class NextActionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(max_length=300)
    due: date
    owner_id: uuid.UUID


class FollowUpIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    outcome: str = Field(max_length=500)
    next_action: NextActionIn | None = None


class NoteIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    note: str = Field(max_length=500)


class OrderIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    order_ref: str = Field("", max_length=40)
    order_details: str = Field("", max_length=500)


class ContactIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: str
    note: str = Field(max_length=1000)


class OutcomeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    outcome: str = Field(max_length=500)


class ReasonIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str = Field(max_length=500)


class BlacklistIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: str
    category: str | None = None
    reason: str = Field(max_length=500)


def _e(c, e):
    return serial.dd(e, c)


@router.get("/dashboard")
def dashboard(c: Ctx = Depends(ready_ctx)):
    d = svc.dashboard(c)
    return {"today": d["today"], "follow_ups": [serial.dd_row(e) for e in d["follow_ups"]], "next_actions": [serial.dd_row(e) for e in d["next_actions"]],
            "in_transit": [serial.dd_row(e) for e in d["in_transit"]], "blacklisted": [serial.customer(x, c) for x in d["blacklisted"]]}


@router.get("/engagements")
def list_(status: str = "", customer_id: uuid.UUID | None = None, q: str = "", limit: int = 50, offset: int = 0, c: Ctx = Depends(ready_ctx)):
    rows, total = svc.list_engagements(c, status, customer_id, q, limit, offset)
    return {"items": [serial.dd_row(e) for e in rows], "total": total}


@router.post("/engagements", status_code=201)
def create(body: CreateIn, c: Ctx = Depends(ready_ctx)):
    d = body.model_dump()
    return _e(c, svc.create(c, d, d.pop("override_reason")))


@router.get("/engagements/{eid}")
def get(eid: uuid.UUID, c: Ctx = Depends(ready_ctx)):
    return _e(c, svc.get(c, eid, view=True))


@router.get("/engagements/{eid}/activity")
def activity(eid: uuid.UUID, c: Ctx = Depends(ready_ctx)):
    e = svc.get(c, eid)
    return [serial.audit_row(a) for a in reports.record_history(c, [str(e.id)], scope_dd=True)]


@router.put("/engagements/{eid}")
def update(eid: uuid.UUID, body: HeaderIn, c: Ctx = Depends(ready_ctx)):
    d = body.model_dump()
    return _e(c, svc.update_header(c, eid, d, d.pop("version")))


@router.post("/engagements/{eid}/samples")
def add_sample(eid: uuid.UUID, body: SampleIn, c: Ctx = Depends(ready_ctx)):
    return _e(c, svc.add_sample(c, eid, body.sample_id, body.version))


@router.put("/engagements/{eid}/samples/{line_id}")
def set_qty(eid: uuid.UUID, line_id: uuid.UUID, body: QtyIn, c: Ctx = Depends(ready_ctx)):
    return _e(c, svc.set_qty(c, eid, line_id, body.qty, body.version))


@router.delete("/engagements/{eid}/samples/{line_id}")
def remove_sample(eid: uuid.UUID, line_id: uuid.UUID, version: int | None = None, c: Ctx = Depends(ready_ctx)):
    return _e(c, svc.remove_sample(c, eid, line_id, version))


@router.post("/engagements/{eid}/samples/{line_id}/feedback")
def feedback(eid: uuid.UUID, line_id: uuid.UUID, body: FeedbackIn, c: Ctx = Depends(ready_ctx)):
    return _e(c, svc.record_feedback(c, eid, line_id, body.model_dump()))


@router.put("/engagements/{eid}/dispatch")
def dispatch(eid: uuid.UUID, body: DispatchIn, c: Ctx = Depends(ready_ctx)):
    return _e(c, svc.save_dispatch(c, eid, body.model_dump()))


@router.post("/engagements/{eid}/follow-up")
def follow_up(eid: uuid.UUID, body: FollowUpIn, c: Ctx = Depends(ready_ctx)):
    na = body.next_action.model_dump() if body.next_action else None
    return _e(c, svc.complete_follow_up(c, eid, body.outcome, na))


@router.put("/engagements/{eid}/next-action")
def next_action(eid: uuid.UUID, body: NextActionIn, c: Ctx = Depends(ready_ctx)):
    return _e(c, svc.set_next_action(c, eid, body.model_dump()))


@router.post("/engagements/{eid}/next-action/done")
def next_action_done(eid: uuid.UUID, body: NoteIn, c: Ctx = Depends(ready_ctx)):
    return _e(c, svc.complete_next_action(c, eid, body.note))


@router.put("/engagements/{eid}/order")
def order(eid: uuid.UUID, body: OrderIn, c: Ctx = Depends(ready_ctx)):
    return _e(c, svc.set_order(c, eid, body.order_ref, body.order_details))


@router.post("/engagements/{eid}/contacts")
def contact(eid: uuid.UUID, body: ContactIn, c: Ctx = Depends(ready_ctx)):
    return _e(c, svc.add_contact(c, eid, body.type, body.note))


@router.post("/engagements/{eid}/close")
def close(eid: uuid.UUID, body: OutcomeIn, c: Ctx = Depends(ready_ctx)):
    return _e(c, svc.close(c, eid, body.outcome))


@router.post("/engagements/{eid}/reopen")
def reopen(eid: uuid.UUID, body: ReasonIn, c: Ctx = Depends(ready_ctx)):
    return _e(c, svc.reopen(c, eid, body.reason))


@router.put("/customers/{customer_id}/blacklist")
def blacklist(customer_id: uuid.UUID, body: BlacklistIn, c: Ctx = Depends(ready_ctx)):
    return serial.customer(svc.set_blacklist(c, customer_id, body.status, body.category, body.reason), c)
