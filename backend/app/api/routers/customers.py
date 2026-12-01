import uuid

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.api import serial
from app.api.deps import ready_ctx
from app.models import DDEngagement, Email, Issue, Visit
from app.services import customers as svc
from app.services import reports
from app.services import visits as vsvc
from app.services.context import Ctx

router = APIRouter(prefix="/customers", tags=["customers"])


class CustomerIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(max_length=80)
    company: str = Field("", max_length=100)
    email: str = Field("", max_length=120)
    mobile: str = Field(max_length=20)
    city: str = Field("", max_length=60)
    home_studio_id: uuid.UUID | None = None
    duplicate_reason: str = Field("", max_length=300)
    version: int | None = None


class ActiveIn(BaseModel):
    active: bool


class EmailUpdateIn(BaseModel):
    visit_ids: list[uuid.UUID]


@router.get("")
def list_(q: str = "", status: str = "Active", limit: int = 50, offset: int = 0, c: Ctx = Depends(ready_ctx)):
    rows, total = svc.list_customers(c, q, status, limit, offset)
    ids = c.studio_ids()
    out = []
    for x in rows:
        r = serial.customer(x, c)
        if c.can("studio.view"):  # visit counts only within the user's studios
            vs = list(c.db.scalars(select(Visit).where(Visit.customer_id == x.id, Visit.studio_id.in_(ids))))
            r["visits"] = len(vs)
            r["no_feedback"] = sum(1 for v in vs if v.status == "Issued" for l in v.lines if l.fb_status != "Received")
        out.append(r)
    return {"items": out, "total": total}


@router.get("/search")
def search(q: str, c: Ctx = Depends(ready_ctx)):
    """Start-a-visit search across the whole master (contact details only for linked customers)."""
    return svc.search_for_visit(c, q)


@router.post("/duplicates")
def duplicates(body: CustomerIn, c: Ctx = Depends(ready_ctx)):
    c.require("customers.edit")
    return svc.duplicates(c, body.model_dump())


@router.post("", status_code=201)
def create(body: CustomerIn, c: Ctx = Depends(ready_ctx)):
    d = body.model_dump()
    return serial.customer(svc.save_customer(c, d, None, d.pop("duplicate_reason")), c)


@router.get("/{customer_id}")
def get(customer_id: uuid.UUID, c: Ctx = Depends(ready_ctx)):
    """Customer profile. Studio users get Studio history; D&D users get D&D history; each only its own side."""
    x = svc.get_customer(c, customer_id, view=True)
    out = serial.customer(x, c)
    ids = []
    if c.can("studio.view"):
        vs = list(c.db.scalars(select(Visit).where(Visit.customer_id == x.id, Visit.studio_id.in_(c.studio_ids()))
                               .order_by(Visit.visit_date.desc())))
        out["visits"] = [serial.visit_row(v) for v in vs]
        out["samples_issued"] = [{"visit_id": str(v.id), "issue_no": v.issue.no, "studio": v.studio_snap["name"], "issued_at": v.issue.issued_at.isoformat(),
                                  **serial.line(l)} for v in vs if v.status == "Issued" for l in v.lines]
        out["pending"] = vsvc.pending_for(c, x.id)
        out["emails"] = [serial.email(e) for e in c.db.scalars(select(Email).join(Issue).where(Issue.visit_id.in_([v.id for v in vs]))
                                                                .order_by(Email.created_at.desc()))] if c.can("comms.view") else None
        ids += [str(v.id) for v in vs]
    if c.can("dd.view"):
        es = list(c.db.scalars(select(DDEngagement).where(DDEngagement.customer_id == x.id).order_by(DDEngagement.date.desc())))
        out["dd_engagements"] = [serial.dd_row(e) for e in es]
        ids += [str(e.id) for e in es]
    out["activity"] = [serial.audit_row(a) for a in reports.record_history(c, [str(x.id)] + ids, scope_dd=c.can("dd.view"))]
    return out


@router.put("/{customer_id}")
def update(customer_id: uuid.UUID, body: CustomerIn, c: Ctx = Depends(ready_ctx)):
    d = body.model_dump()
    reason, ver = d.pop("duplicate_reason"), d.pop("version")
    x = svc.save_customer(c, d, customer_id, reason, ver)
    out = serial.customer(x, c)
    out["issues_with_old_email"] = [{"visit_id": str(v.id), "issue_no": v.issue.no, "studio": v.studio_snap["name"], "email": v.issue.email}
                                    for v in svc.issues_with_old_email(c, customer_id)] if c.can("studio.view") else []
    return out


@router.post("/{customer_id}/active")
def active(customer_id: uuid.UUID, body: ActiveIn, c: Ctx = Depends(ready_ctx)):
    return serial.customer(svc.set_active(c, customer_id, body.active), c)


@router.post("/{customer_id}/issue-emails")
def issue_emails(customer_id: uuid.UUID, body: EmailUpdateIn, c: Ctx = Depends(ready_ctx)):
    return {"updated": svc.update_issue_emails(c, customer_id, body.visit_ids)}
