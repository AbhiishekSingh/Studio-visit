"""Reports (CR 3.6) and the audit trail view. Everything is limited to the user's studios."""
import uuid
from collections import defaultdict
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import String, and_, cast, func, or_, select
from sqlalchemy.orm import aliased

from app.core.errors import Denied, Invalid
from app.models import AuditLog, Customer, Email, Issue, Visit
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


VISIT_ENTITIES = ("Visit", "Cart", "Issue note", "Feedback", "Feedback link")
AUDIT_TZ = ZoneInfo("Asia/Kolkata")


class AuditFilters:
    """Filters shared by the audit list, the customer groups and the person list."""

    def __init__(self, entity: str = "", q: str = "", user_id: uuid.UUID | None = None, entity_id: str = "",
                 studio_id: uuid.UUID | None = None, date_from: date | None = None, date_to: date | None = None,
                 customer_id: str = ""):
        if date_from and date_to and date_from > date_to:
            raise Invalid("The From date is after the To date.")
        self.entity, self.q, self.user_id, self.entity_id = entity, q.strip(), user_id, entity_id
        self.studio_id, self.date_from, self.date_to, self.customer_id = studio_id, date_from, date_to, customer_id


def _audit_query(ctx: Ctx, f: AuditFilters, *cols):
    """Audit rows with the customer and studio they concern.

    Older rows (cart changes, emails and so on) were written without a customer or studio link, so the link is
    worked out when reading, from the visit, email or customer record the row points at. Rows themselves are
    never changed: the audit log is append-only.
    """
    ctx.require("audit.view")
    ve, em, iss, vm, ce = aliased(Visit), aliased(Email), aliased(Issue), aliased(Visit), aliased(Customer)
    cust_id = func.coalesce(AuditLog.customer_id, ve.customer_id, vm.customer_id, ce.id).label("cust_id")
    studio = func.coalesce(AuditLog.studio_id, ve.studio_id, vm.studio_id)
    sub = (select(AuditLog.id.label("aid"), cust_id, studio.label("eff_studio"))
           .outerjoin(ve, and_(AuditLog.entity.in_(VISIT_ENTITIES), AuditLog.entity_id == cast(ve.id, String)))
           .outerjoin(em, and_(AuditLog.entity == "Email", AuditLog.entity_id == cast(em.id, String)))
           .outerjoin(iss, iss.id == em.issue_id)
           .outerjoin(vm, vm.id == iss.visit_id)
           .outerjoin(ce, and_(AuditLog.entity == "Customer", AuditLog.entity_id == cast(ce.id, String)))
           .subquery())
    stmt = select(*cols).select_from(AuditLog).join(sub, sub.c.aid == AuditLog.id).outerjoin(Customer, Customer.id == sub.c.cust_id)
    if ctx.role == "SM":
        stmt = stmt.where(AuditLog.scope != "dd", or_(sub.c.eff_studio.in_(ctx.studio_ids()), AuditLog.user_id == ctx.user.id))
    elif ctx.role != "SA":
        stmt = stmt.where(AuditLog.scope.in_(("studio", "admin", "auth")),
                          or_(sub.c.eff_studio.is_(None), sub.c.eff_studio.in_(ctx.studio_ids())))
    if f.entity:
        stmt = stmt.where(AuditLog.entity == f.entity)
    if f.entity_id:
        stmt = stmt.where(AuditLog.entity_id == f.entity_id)
    if f.user_id:
        stmt = stmt.where(AuditLog.user_id == f.user_id)
    if f.studio_id:
        if f.studio_id not in ctx.studio_ids() and ctx.role != "SA":
            raise Denied("You are not assigned to this studio.")
        stmt = stmt.where(sub.c.eff_studio == f.studio_id)
    if f.date_from:
        stmt = stmt.where(AuditLog.at >= datetime.combine(f.date_from, time.min, AUDIT_TZ))
    if f.date_to:
        stmt = stmt.where(AuditLog.at < datetime.combine(f.date_to + timedelta(days=1), time.min, AUDIT_TZ))
    if f.customer_id == "none":
        stmt = stmt.where(sub.c.cust_id.is_(None))
    elif f.customer_id:
        try:
            stmt = stmt.where(sub.c.cust_id == uuid.UUID(f.customer_id))
        except ValueError:
            raise Invalid("Unknown customer.")
    if f.q:
        like = f"%{f.q}%"
        digits = "".join(ch for ch in f.q if ch.isdigit())
        conds = [AuditLog.action.ilike(like), AuditLog.detail.ilike(like), AuditLog.ref.ilike(like), AuditLog.actor.ilike(like),
                 Customer.name.ilike(like), Customer.company.ilike(like), Customer.email.ilike(like), Customer.code.ilike(like),
                 Customer.mobile.ilike(like)]
        if len(digits) >= 4:
            conds.append(Customer.mobile_norm.like(f"%{digits}%"))
        stmt = stmt.where(or_(*conds))
    return stmt, sub


def audit_trail(ctx: Ctx, f: AuditFilters, limit: int = 100, offset: int = 0) -> tuple[list[AuditLog], int]:
    """Super Admin sees everything. Studio Admins see Studio, admin and sign-in activity (no D&D).
    Studio Managers see Studio activity for their assigned studios only, plus their own actions."""
    stmt, _ = _audit_query(ctx, f, AuditLog)
    limit = max(1, min(limit, 500))
    rows = list(ctx.db.scalars(stmt.order_by(AuditLog.id.desc()).limit(limit).offset(offset)))
    return rows, len(rows) + offset + (1 if len(rows) == limit else 0)


def audit_customers(ctx: Ctx, f: AuditFilters, limit: int = 50, offset: int = 0) -> tuple[list[dict], int]:
    """One row per customer the matching audit entries concern, newest activity first.
    Entries with no customer (sign-ins, settings, master data, jobs) come back as one row with customer None."""
    base, sub = _audit_query(ctx, f, AuditLog.id)
    inner = base.add_columns(sub.c.cust_id.label("g_cust"), AuditLog.at.label("g_at")).subquery()
    grouped = (select(inner.c.g_cust, func.count().label("n"), func.max(inner.c.g_at).label("last"))
               .group_by(inner.c.g_cust).order_by(inner.c.g_cust.is_(None), func.max(inner.c.g_at).desc()))
    total = ctx.db.scalar(select(func.count()).select_from(grouped.subquery()))
    rows = ctx.db.execute(grouped.limit(max(1, min(limit, 200))).offset(offset)).all()
    custs = {c.id: c for c in ctx.db.scalars(select(Customer).where(Customer.id.in_([r.g_cust for r in rows if r.g_cust])))}
    out = []
    for r in rows:
        c = custs.get(r.g_cust)
        out.append({"customer": {"id": str(c.id), "code": c.code, "name": c.name, "company": c.company, "mobile": c.mobile,
                                 "email": c.email} if c else None, "count": r.n, "last_at": r.last.isoformat()})
    return out, total


def audit_actors(ctx: Ctx) -> list[dict]:
    """People who appear in the audit entries this user may see, for the Done by filter."""
    stmt, _ = _audit_query(ctx, AuditFilters(), AuditLog.user_id, AuditLog.actor)
    rows = ctx.db.execute(stmt.where(AuditLog.user_id.is_not(None)).distinct()).all()
    seen = {}
    for uid, actor in rows:
        seen.setdefault(str(uid), actor)
    return sorted(({"id": k, "name": v} for k, v in seen.items()), key=lambda x: x["name"])


def record_history(ctx: Ctx, entity_ids: list[str], scope_dd: bool) -> list[AuditLog]:
    """Activity tab for one record (visit, customer, engagement), without view entries."""
    stmt = select(AuditLog).where(AuditLog.entity_id.in_(entity_ids), AuditLog.action != "Viewed")
    if not scope_dd:
        stmt = stmt.where(AuditLog.scope != "dd")
    return list(ctx.db.scalars(stmt.order_by(AuditLog.id.desc()).limit(300)))
