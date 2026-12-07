"""Reports (CR 3.6) and the audit trail view. Everything is limited to the user's studios."""
import uuid
from collections import defaultdict
from datetime import date

from sqlalchemy import or_, select

from app.core.errors import Denied, Invalid
from app.models import AuditLog, Customer, Visit
from app.services.context import Ctx
from app.services.visits import fb_status, link_state, next_reminder


def _visits(ctx: Ctx, date_from: date | None, date_to: date | None, studio_id: uuid.UUID | None) -> list[Visit]:
    ctx.require("reports.view")
    ids = ctx.studio_ids()
    if studio_id:
        if studio_id not in ids:
            raise Denied("You are not assigned to this studio.")
        ids = [studio_id]
    if date_from and date_to and date_from > date_to:
        raise Invalid("The From date is after the To date.")
    q = select(Visit).where(Visit.studio_id.in_(ids))
    if date_from:
        q = q.where(Visit.visit_date >= date_from)
    if date_to:
        q = q.where(Visit.visit_date <= date_to)
    return list(ctx.db.scalars(q))


def _row():
    return {"visits": 0, "issued": 0, "drafts": 0, "cancelled": 0, "voided": 0, "lines": 0, "received": 0, "pending": 0, "customers": set()}


def _acc(r, v: Visit):
    r["visits"] += 1
    r["customers"].add(v.customer_id)
    key = {"Issued": "issued", "Draft": "drafts", "Cancelled": "cancelled", "Voided": "voided"}[v.status]
    r[key] += 1
    if v.status == "Issued":
        r["lines"] += len(v.lines)
        got = sum(1 for l in v.lines if l.fb_status == "Received")
        r["received"] += got
        r["pending"] += len(v.lines) - got


def _out(r):
    r = dict(r)
    r["customers"] = len(r["customers"])
    r["feedback_rate"] = round(r["received"] / r["lines"] * 100) if r["lines"] else None
    return r


def studio_wise(ctx: Ctx, date_from=None, date_to=None, studio_id=None) -> list[dict]:
    rows = defaultdict(_row)
    names = {}
    for v in _visits(ctx, date_from, date_to, studio_id):
        _acc(rows[v.studio_id], v)
        names[v.studio_id] = v.studio.name
    return sorted([{"studio_id": str(k), "studio": names[k], **_out(r)} for k, r in rows.items()], key=lambda x: x["studio"])


def customer_wise(ctx: Ctx, date_from=None, date_to=None, studio_id=None, q: str = "") -> list[dict]:
    rows = defaultdict(_row)
    last = {}
    for v in _visits(ctx, date_from, date_to, studio_id):
        _acc(rows[v.customer_id], v)
        last[v.customer_id] = max(last.get(v.customer_id, v.visit_date), v.visit_date)
    out = []
    for cid, r in rows.items():
        c = ctx.db.get(Customer, cid)
        if q and q.lower() not in f"{c.name} {c.company}".lower():
            continue
        o = _out(r)
        o.pop("customers")
        out.append({"customer_id": str(cid), "customer": c.name, "company": c.company, "last_visit": last[cid].isoformat(), **o})
    return sorted(out, key=lambda x: x["customer"])


def pending_feedback(ctx: Ctx, date_from=None, date_to=None, studio_id=None) -> list[dict]:
    out = []
    for v in _visits(ctx, date_from, date_to, studio_id):
        if v.status != "Issued":
            continue
        pend = [l for l in v.lines if l.fb_status != "Received"]
        if not pend:
            continue
        n = next_reminder(v)
        out.append({"visit_id": str(v.id), "issue_no": v.issue.no, "studio": v.studio_snap["name"], "customer": (v.customer_snap or {}).get("name"),
                    "issued_at": v.issue.issued_at.isoformat(), "pending": len(pend), "lines": len(v.lines), "link": link_state(v.issue),
                    "status": fb_status(v), "reminders_sent": v.issue.reminders_sent, "next_reminder": n})
    return sorted(out, key=lambda x: x["issued_at"])


def audit_trail(ctx: Ctx, entity: str = "", q: str = "", user_id: uuid.UUID | None = None, entity_id: str = "",
                limit: int = 100, offset: int = 0) -> tuple[list[AuditLog], int]:
    """Super Admin sees everything. Studio Admins see Studio, admin and sign-in activity (no D&D).
    Studio Managers see Studio activity for their assigned studios only, plus their own actions."""
    ctx.require("audit.view")
    stmt = select(AuditLog)
    if ctx.role == "SM":
        stmt = stmt.where(AuditLog.scope != "dd",
                          or_(AuditLog.studio_id.in_(ctx.studio_ids()), AuditLog.user_id == ctx.user.id))
    elif ctx.role != "SA":
        stmt = stmt.where(AuditLog.scope.in_(("studio", "admin", "auth")),
                          or_(AuditLog.studio_id.is_(None), AuditLog.studio_id.in_(ctx.studio_ids())))
    if entity:
        stmt = stmt.where(AuditLog.entity == entity)
    if entity_id:
        stmt = stmt.where(AuditLog.entity_id == entity_id)
    if user_id:
        stmt = stmt.where(AuditLog.user_id == user_id)
    if q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(AuditLog.action.ilike(like), AuditLog.detail.ilike(like), AuditLog.ref.ilike(like), AuditLog.actor.ilike(like)))
    rows = list(ctx.db.scalars(stmt.order_by(AuditLog.id.desc()).limit(min(limit, 500)).offset(offset)))
    return rows, len(rows) + offset + (1 if len(rows) == limit else 0)


def record_history(ctx: Ctx, entity_ids: list[str], scope_dd: bool) -> list[AuditLog]:
    """Activity tab for one record (visit, customer, engagement), without view entries."""
    stmt = select(AuditLog).where(AuditLog.entity_id.in_(entity_ids), AuditLog.action != "Viewed")
    if not scope_dd:
        stmt = stmt.where(AuditLog.scope != "dd")
    return list(ctx.db.scalars(stmt.order_by(AuditLog.id.desc()).limit(300)))
