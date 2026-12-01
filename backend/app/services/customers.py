"""Customer master: duplicate detection, studio scoping for managers, email corrections."""
import uuid

from sqlalchemy import func, or_, select

from app.core.errors import Conflict, Denied, Invalid, NotFound
from app.models import Customer, Issue, Studio, Visit
from app.services import audit, numbering
from app.services.context import Ctx
from app.services.rules import clean, norm_email, norm_mobile, norm_name, valid_email, valid_mobile


def _scoped(ctx: Ctx, q):
    f = ctx.customer_filter()
    return q.where(f) if f is not None else q


def list_customers(ctx: Ctx, q: str = "", status: str = "Active", limit: int = 50, offset: int = 0) -> tuple[list[Customer], int]:
    ctx.require("customers.view")
    stmt = _scoped(ctx, select(Customer))
    if status in ("Active", "Inactive"):
        stmt = stmt.where(Customer.active == (status == "Active"))
    if q.strip():
        like = f"%{q.strip()}%"
        m = norm_mobile(q)
        conds = [Customer.name.ilike(like), Customer.company.ilike(like), Customer.email.ilike(like), Customer.code.ilike(like)]
        if len(m) >= 4:
            conds.append(Customer.mobile_norm.contains(m))
        stmt = stmt.where(or_(*conds))
    total = ctx.db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = list(ctx.db.scalars(stmt.order_by(Customer.name).limit(min(limit, 200)).offset(offset)))
    return rows, total


def search_for_visit(ctx: Ctx, q: str) -> list[dict]:
    """Start-a-visit search covers the whole master so existing customers are reused, not re-entered.
    Contact details of customers not linked to the manager's studios are withheld."""
    ctx.require("visit.create")
    if len(norm_name(q)) < 2:
        return []
    like = f"%{q.strip()}%"
    m = norm_mobile(q)
    conds = [Customer.name.ilike(like), Customer.company.ilike(like), Customer.email.ilike(like)]
    if len(m) >= 4:
        conds.append(Customer.mobile_norm.contains(m))
    out = []
    for c in ctx.db.scalars(select(Customer).where(or_(*conds)).order_by(Customer.name).limit(8)):
        linked = ctx.can_customer(c)
        out.append({"id": str(c.id), "code": c.code, "name": c.name, "company": c.company, "city": c.city, "active": c.active,
                    "linked": linked, "email": c.email if linked else None, "mobile": c.mobile if linked else None,
                    "dd_status": c.dd_status, "bl_category": c.bl_category})
    return out


def get_customer(ctx: Ctx, customer_id: uuid.UUID, view: bool = False) -> Customer:
    ctx.require("customers.view")
    c = ctx.db.get(Customer, customer_id)
    if not c:
        raise NotFound("Customer not found.")
    if not ctx.can_customer(c):
        raise Denied("This customer is not linked to your studios. Start a visit with them to link the customer to your studio.")
    if view:
        audit.log_view(ctx, "Customer", c.id, c.code, scope="dd" if ctx.role == "DD" else "studio", customer_id=c.id)
    return c


def duplicates(ctx: Ctx, d: dict, exclude: uuid.UUID | None = None) -> dict:
    e, m, n = norm_email(d.get("email")), norm_mobile(d.get("mobile")), norm_name(d.get("name"))
    strong, weak = [], []
    conds = []
    if e:
        conds.append(Customer.email_norm == e)
    if len(m) >= 10:
        conds.append(Customer.mobile_norm == m)
    if conds:
        for c in ctx.db.scalars(select(Customer).where(or_(*conds), Customer.id != exclude)):
            reasons = (["same email"] if e and c.email_norm == e else []) + (["same mobile"] if len(m) >= 10 and c.mobile_norm == m else [])
            strong.append({"id": str(c.id), "code": c.code, "name": c.name, "company": c.company, "reasons": reasons})
    if len(n) >= 3:
        ids = {x["id"] for x in strong}
        for c in ctx.db.scalars(select(Customer).where(Customer.name.ilike(f"%{n.split()[0]}%"), Customer.id != exclude).limit(50)):
            cn = norm_name(c.name)
            if str(c.id) not in ids and (cn == n or (len(n) >= 5 and (n in cn or cn in n))):
                weak.append({"id": str(c.id), "code": c.code, "name": c.name, "company": c.company, "reasons": ["similar name"]})
    return {"strong": strong, "weak": weak[:5]}


def _validate(d: dict) -> list[str]:
    errs = []
    name = clean(d.get("name"))
    if len(name) < 2:
        errs.append("Enter the customer name (at least 2 characters).")
    elif len(name) > 80:
        errs.append("Name must be 80 characters or fewer.")
    if d.get("email") and not valid_email(d.get("email")):
        errs.append("Enter a valid email address, like name@company.com.")
    if not valid_mobile(d.get("mobile")):
        errs.append("Enter a mobile number with 10 to 13 digits.")
    if len(clean(d.get("company"))) > 100:
        errs.append("Company must be 100 characters or fewer.")
    if len(clean(d.get("city"))) > 60:
        errs.append("City must be 60 characters or fewer.")
    return errs


FIELDS = ("name", "company", "email", "mobile", "city", "home_studio_id")


def save_customer(ctx: Ctx, d: dict, customer_id: uuid.UUID | None = None, duplicate_reason: str = "",
                  expected_version: int | None = None) -> Customer:
    ctx.require("customers.edit")
    errs = _validate(d)
    if errs:
        raise Invalid(errs)
    old = ctx.db.get(Customer, customer_id) if customer_id else None
    if customer_id and not old:
        raise NotFound("Customer not found.")
    if old and not ctx.can_customer(old):
        raise Denied("This customer is not linked to your studios.")
    if old and expected_version is not None and old.version != expected_version:
        raise Conflict("This customer was changed by someone else. Reload and try again.")
    home = d.get("home_studio_id", old.home_studio_id if old else None)
    if home in ("", None):
        home = None if ctx.role != "SM" or old else (ctx.studio_ids()[0] if ctx.studio_ids() else None)
    else:
        home = uuid.UUID(str(home))
        if not ctx.db.get(Studio, home):
            raise Invalid("Choose a valid home studio.")
        if ctx.role == "SM" and not ctx.can_studio(home) and (not old or old.home_studio_id != home):
            raise Invalid("Choose one of your studios as the home studio.")
    contact_changed = not old or norm_email(old.email) != norm_email(d.get("email")) or norm_mobile(old.mobile) != norm_mobile(d.get("mobile"))
    dup = duplicates(ctx, d, customer_id) if contact_changed else {"strong": []}
    if dup["strong"] and len(clean(duplicate_reason)) < 5:
        raise Invalid(f"This email or mobile already belongs to {', '.join(x['name'] for x in dup['strong'])}. "
                      "Use that customer, or give a reason (at least 5 characters) why this is a different customer.",
                      "duplicate", matches=dup["strong"])
    new = {"name": clean(d["name"]), "company": clean(d.get("company")), "email": clean(d.get("email")),
           "mobile": clean(d["mobile"]), "city": clean(d.get("city")), "home_studio_id": home}
    why = f"Possible duplicate of {', '.join(x['code'] for x in dup['strong'])} – {clean(duplicate_reason)}" if dup["strong"] else ""
    if old:
        before, after = audit.diff({k: getattr(old, k) for k in FIELDS}, new)
        for k, v in new.items():
            setattr(old, k, v)
        old.email_norm, old.mobile_norm = norm_email(new["email"]), norm_mobile(new["mobile"])
        old.updated_by_id = ctx.user_id
        if why:
            old.duplicate_reason = why
        audit.log(ctx, "Customer", old.id, old.code, "Customer updated", why, before, after,
                  scope="dd" if ctx.role == "DD" else "studio", customer_id=old.id)
        c = old
    else:
        code = f"C-{numbering.next_value(ctx.db, 'customer'):04d}"
        c = Customer(code=code, **new, email_norm=norm_email(new["email"]), mobile_norm=norm_mobile(new["mobile"]),
                     duplicate_reason=why, created_by_id=ctx.user_id, updated_by_id=ctx.user_id)
        ctx.db.add(c)
        ctx.db.flush()
        audit.log(ctx, "Customer", c.id, c.code, "Customer created", why, scope="dd" if ctx.role == "DD" else "studio", customer_id=c.id)
    ctx.db.commit()
    return c


def set_active(ctx: Ctx, customer_id: uuid.UUID, active: bool) -> Customer:
    ctx.require("customers.deactivate")
    c = get_customer(ctx, customer_id)
    c.active = active
    c.updated_by_id = ctx.user_id
    audit.log(ctx, "Customer", c.id, c.code, "Customer reactivated" if active else "Customer deactivated", "", customer_id=c.id)
    ctx.db.commit()
    return c


def issues_with_old_email(ctx: Ctx, customer_id: uuid.UUID) -> list[Visit]:
    """Open issues whose reminders still go to an address different from the customer's current email."""
    from app.services.visits import link_state
    c = get_customer(ctx, customer_id)
    if not c.email:
        return []
    vs = ctx.db.scalars(select(Visit).join(Issue).where(Visit.customer_id == c.id, Visit.status == "Issued",
                                                         Visit.studio_id.in_(ctx.studio_ids())))
    return [v for v in vs if link_state(v.issue) == "open" and any(l.fb_status != "Received" for l in v.lines)
            and norm_email(v.issue.email) != c.email_norm]


def update_issue_emails(ctx: Ctx, customer_id: uuid.UUID, visit_ids: list[uuid.UUID]) -> int:
    ctx.require("customers.edit")
    c = get_customer(ctx, customer_id)
    allowed = {v.id: v for v in issues_with_old_email(ctx, customer_id)}
    n = 0
    for vid in visit_ids:
        v = allowed.get(vid)
        if not v:
            continue
        before = {"email": v.issue.email}
        v.issue.email = c.email
        n += 1
        audit.log(ctx, "Visit", v.id, v.issue.no, "Issue email updated", "Customer email corrected on the customer record",
                  before, {"email": c.email}, studio_id=v.studio_id, customer_id=c.id)
    ctx.db.commit()
    return n
