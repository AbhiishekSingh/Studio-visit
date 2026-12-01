"""D&D engagements (CR 4): samples, staff-recorded feedback, dispatch with courier tracking, delivery
follow-up, Next Action, order reference, contact log, blacklist A/B/C. Studio roles have no access."""
import re
import uuid
from datetime import date, timedelta

from sqlalchemy import func, select

from app.core import clock
from app.core.errors import Conflict, Invalid, NotFound
from app.models import Courier, Customer, DDContact, DDDispatch, DDEngagement, DDSample, Sample, User
from app.models.dd import DD_CONTACT_TYPES, DD_TYPES
from app.models.visits import FEEDBACK_CHANNELS, INTERESTS
from app.services import audit, numbering
from app.services import settings as settings_svc
from app.services.context import Ctx
from app.services.rules import clean, fmt_qty, qty_error, to_decimal

TZ = "Asia/Kolkata"  # D&D runs from India


def today() -> date:
    return clock.local_date(TZ)


def _log(ctx: Ctx, e: DDEngagement, action: str, detail: str = "", before=None, after=None):
    audit.log(ctx, "D&D", e.id, e.no, action, detail, before, after, scope="dd", customer_id=e.customer_id)


def _touch(ctx: Ctx, e: DDEngagement):
    e.updated_by_id = ctx.user_id
    e.updated_at = clock.now()


def list_engagements(ctx: Ctx, status: str = "", customer_id: uuid.UUID | None = None, q: str = "", limit: int = 50, offset: int = 0):
    ctx.require("dd.view")
    stmt = select(DDEngagement)
    if status:
        stmt = stmt.where(DDEngagement.status == status)
    if customer_id:
        stmt = stmt.where(DDEngagement.customer_id == customer_id)
    if q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.join(Customer).where(DDEngagement.no.ilike(like) | Customer.name.ilike(like) | Customer.company.ilike(like))
    total = ctx.db.scalar(select(func.count()).select_from(stmt.subquery()))
    return list(ctx.db.scalars(stmt.order_by(DDEngagement.date.desc(), DDEngagement.created_at.desc()).limit(min(limit, 200)).offset(offset))), total


def get(ctx: Ctx, eid: uuid.UUID, lock: bool = False, view: bool = False) -> DDEngagement:
    ctx.require("dd.view")
    q = select(DDEngagement).where(DDEngagement.id == eid)
    e = ctx.db.scalar(q.with_for_update(of=DDEngagement) if lock else q)
    if not e:
        raise NotFound("This D&D engagement does not exist.")
    if view:
        audit.log_view(ctx, "D&D", e.id, e.no, scope="dd", customer_id=e.customer_id)
    return e


def _open(ctx: Ctx, eid: uuid.UUID, expected_version: int | None = None) -> DDEngagement:
    ctx.require("dd.edit")
    e = get(ctx, eid, lock=True)
    if expected_version is not None and e.version != expected_version:
        raise Conflict(f"{e.no} was changed by someone else. Reload it and try again.")
    if e.status != "Open":
        raise Invalid("This engagement is closed. A Super Admin can reopen it.", "closed")
    return e


def _validate_header(ctx: Ctx, d: dict) -> list[str]:
    errs = []
    dt = _date(d.get("date"))
    back = settings_svc.get(ctx.db, "max_back_days")
    if not dt:
        errs.append("Enter a valid date.")
    else:
        ago = (today() - dt).days
        if ago < 0:
            errs.append("The date cannot be in the future.")
        elif ago > back:
            errs.append(f"The date cannot be more than {back} days ago.")
    if d.get("type") not in DD_TYPES:
        errs.append("Select the engagement type.")
    if len(clean(d.get("notes"))) > 1000:
        errs.append("Notes must be 1,000 characters or fewer.")
    if len(clean(d.get("purpose"))) > 200:
        errs.append("Purpose must be 200 characters or fewer.")
    return errs


def create(ctx: Ctx, d: dict, override_reason: str = "") -> DDEngagement:
    ctx.require("dd.edit")
    c = ctx.db.get(Customer, _uuid(d.get("customer_id")))
    errs = (["Select a customer."] if not c else (["This customer is inactive."] if not c.active else [])) + _validate_header(ctx, d)
    if errs:
        raise Invalid(errs)
    if c.dd_status == "Blacklisted":
        if not ctx.can("dd.override"):
            raise Invalid(f"{c.name} is blacklisted for D&D (Category {c.bl_category}: {c.bl_reason}). Only a Super Admin can record a new engagement.", "blacklisted")
        if len(clean(override_reason)) < 5:
            raise Invalid(f"{c.name} is blacklisted. Give a reason (at least 5 characters) for recording a new engagement.", "blacklist_reason")
    yr = today().year
    e = DDEngagement(no=f"DD-{yr}-{numbering.next_value(ctx.db, f'dd:{yr}'):04d}", customer_id=c.id,
                     customer_snap={"name": c.name, "company": c.company, "email": c.email, "mobile": c.mobile, "code": c.code},
                     date=_date(d["date"]), type=d["type"], contact=clean(d.get("contact"))[:80] or c.name, purpose=clean(d.get("purpose")),
                     notes=clean(d.get("notes")), created_by_id=ctx.user_id, created_by_name=ctx.name, updated_by_id=ctx.user_id,
                     blacklist_override=clean(override_reason) if c.dd_status == "Blacklisted" else None)
    ctx.db.add(e)
    ctx.db.flush()
    _log(ctx, e, "D&D engagement created", f"{e.type} with {c.name}")
    if c.dd_status == "Blacklisted":
        _log(ctx, e, "Created for blacklisted customer", f"Category {c.bl_category} – override by {ctx.name}: {clean(override_reason)}")
    ctx.db.commit()
    return e


def update_header(ctx: Ctx, eid: uuid.UUID, d: dict, expected_version: int | None = None) -> DDEngagement:
    e = _open(ctx, eid, expected_version)
    errs = _validate_header(ctx, d)
    if errs:
        raise Invalid(errs)
    keys = ("date", "type", "contact", "purpose", "notes")
    old = {k: getattr(e, k) for k in keys}
    new = {"date": _date(d["date"]), "type": d["type"], "contact": clean(d.get("contact"))[:80], "purpose": clean(d.get("purpose")), "notes": clean(d.get("notes"))}
    for k, v in new.items():
        setattr(e, k, v)
    _touch(ctx, e)
    before, after = audit.diff(old, new)
    _log(ctx, e, "Engagement details updated", "", before, after)
    return _done(ctx, e)


def _locked(e: DDEngagement) -> bool:
    return bool(e.dispatch and e.dispatch.dispatch_date)


def add_sample(ctx: Ctx, eid: uuid.UUID, sample_id, expected_version: int | None = None) -> DDEngagement:
    e = _open(ctx, eid, expected_version)
    if _locked(e):
        raise Invalid("Samples are locked once dispatched.")
    s = ctx.db.get(Sample, _uuid(sample_id))
    if not s or not s.active or not s.type.active:
        raise Invalid("This sample is not active.")
    t = s.type
    ex = next((x for x in e.samples if x.sample_id == s.id), None)
    if ex:
        nq = ex.qty + t.step
        if nq > t.max_qty:
            raise Invalid(f"{s.code} is already at the maximum of {fmt_qty(t.max_qty)} {t.unit}.")
        ex.qty = nq
        _log(ctx, e, "Sample quantity changed", f"{s.code}: {fmt_qty(nq)} {t.unit}")
    else:
        pos = (ctx.db.scalar(select(func.max(DDSample.position)).where(DDSample.engagement_id == e.id)) or 0) + 1
        ctx.db.add(DDSample(engagement_id=e.id, sample_id=s.id, position=pos, code=s.code, name=s.name, type_name=t.name, unit=t.unit,
                            qty=t.step, created_by_id=ctx.user_id, updated_by_id=ctx.user_id))
        _log(ctx, e, "Sample added", f"{s.code} {s.name}")
    _touch(ctx, e)
    return _done(ctx, e)


def set_qty(ctx: Ctx, eid: uuid.UUID, line_id: uuid.UUID, qty, expected_version: int | None = None) -> DDEngagement:
    e = _open(ctx, eid, expected_version)
    if _locked(e):
        raise Invalid("Samples are locked once dispatched.")
    l = _sample_line(e, line_id)
    err = qty_error(ctx.db.get(Sample, l.sample_id).type, qty)
    if err:
        raise Invalid(err)
    old, l.qty = l.qty, to_decimal(qty)
    if old != l.qty:
        _touch(ctx, e)
        _log(ctx, e, "Sample quantity changed", f"{l.code}: {fmt_qty(old)} → {fmt_qty(l.qty)} {l.unit}")
    return _done(ctx, e)


def remove_sample(ctx: Ctx, eid: uuid.UUID, line_id: uuid.UUID, expected_version: int | None = None) -> DDEngagement:
    e = _open(ctx, eid, expected_version)
    if _locked(e):
        raise Invalid("Samples are locked once dispatched.")
    l = _sample_line(e, line_id)
    l.removed_at = clock.now()
    _touch(ctx, e)
    _log(ctx, e, "Sample removed", l.code)
    return _done(ctx, e)


def record_feedback(ctx: Ctx, eid: uuid.UUID, line_id: uuid.UUID, d: dict) -> DDEngagement:
    ctx.require("dd.edit")
    e = get(ctx, eid, lock=True)
    l = _sample_line(e, line_id)
    if l.fb_status == "Received":
        raise Invalid("Feedback for this sample was already recorded.")
    try:
        r = int(d.get("rating"))
    except (TypeError, ValueError):
        r = 0
    if not 1 <= r <= 5:
        raise Invalid("Choose a rating from 1 to 5.")
    if d.get("interest") not in INTERESTS:
        raise Invalid("Choose the customer’s interest.")
    if d.get("channel") not in FEEDBACK_CHANNELS:
        raise Invalid("Select how the customer gave this feedback.")
    if len(clean(d.get("comment"))) > 500:
        raise Invalid("Comments must be 500 characters or fewer.")
    l.fb_status, l.fb_rating, l.fb_interest, l.fb_comment, l.fb_channel = "Received", r, d["interest"], clean(d.get("comment")), d["channel"]
    l.fb_at, l.fb_by_name = clock.now(), ctx.name
    _touch(ctx, e)
    _log(ctx, e, "D&D feedback recorded", f"{l.code}: {r}/5, {d['interest']} (via {d['channel']})")
    return _done(ctx, e)


def save_dispatch(ctx: Ctx, eid: uuid.UUID, d: dict) -> DDEngagement:
    """Courier, tracking number, address and dates. No courier integration: the app links to the courier's page."""
    ctx.require("dd.edit")
    e = get(ctx, eid, lock=True)
    errs = []
    if not e.samples:
        errs.append("Add the samples being dispatched first.")
    c = ctx.db.get(Courier, _uuid(d.get("courier_id")))
    if not c or not c.active:
        errs.append("Select the courier company.")
    tn = clean(d.get("tracking_no")).upper()
    if not re.fullmatch(r"[A-Z0-9-]{4,30}", tn):
        errs.append("Tracking number must be 4–30 letters, digits or hyphens.")
    address = clean(d.get("address"))
    if len(address) < 10 or len(address) > 400:
        errs.append("Enter the full delivery address (10–400 characters).")
    dd_, dl = _date(d.get("dispatch_date")), _date(d.get("delivered_date")) if d.get("delivered_date") else None
    if not dd_:
        errs.append("Enter the dispatch date.")
    elif dd_ > today():
        errs.append("The dispatch date cannot be in the future.")
    if d.get("delivered_date"):
        if not dl:
            errs.append("Enter a valid delivery date.")
        elif dd_ and dl < dd_:
            errs.append("The delivery date cannot be before the dispatch date.")
        elif dl > today():
            errs.append("The delivery date cannot be in the future.")
    if c and tn:
        dup = ctx.db.scalar(select(DDDispatch).where(DDDispatch.courier_id == c.id, DDDispatch.tracking_no == tn, DDDispatch.engagement_id != e.id))
        if dup:
            other = ctx.db.get(DDEngagement, dup.engagement_id)
            errs.append(f"Tracking number {tn} is already recorded on {other.no}.")
    if errs:
        raise Invalid(errs)
    keys = ("courier_name", "tracking_no", "address", "dispatch_date", "delivered_date")
    x = e.dispatch
    before = {k: getattr(x, k) for k in keys} if x else None
    prev_delivered = x.delivered_date if x else None
    if not x:
        x = DDDispatch(engagement_id=e.id, created_by_id=ctx.user_id)
        ctx.db.add(x)
    x.courier_id, x.courier_name, x.tracking_no, x.address, x.dispatch_date, x.delivered_date = c.id, c.name, tn, address, dd_, dl
    x.updated_by_id = ctx.user_id
    extra = ""
    if dl and not x.fu_done_at:
        days = settings_svc.get(ctx.db, "dd_follow_up_days")
        x.fu_due, x.fu_days = dl + timedelta(days=days), days
        if dl != prev_delivered:
            extra = f"; delivered {dl.isoformat()}, follow-up due {x.fu_due.isoformat()}"
    if not dl and not x.fu_done_at:
        x.fu_due = x.fu_days = None
    _touch(ctx, e)
    _log(ctx, e, "Dispatch updated" if before else "Dispatch recorded", f"{c.name} {tn}{extra}", before, {k: getattr(x, k) for k in keys})
    return _done(ctx, e)


def _next_action_errors(ctx: Ctx, n: dict) -> list[str]:
    errs = []
    if len(clean(n.get("text"))) < 3:
        errs.append("Describe the next action (at least 3 characters).")
    due = _date(n.get("due"))
    if not due:
        errs.append("Enter the next action due date.")
    elif due < today():
        errs.append("The next action cannot be due in the past.")
    u = ctx.db.get(User, _uuid(n.get("owner_id")))
    if not u or not u.active or u.role not in ("SA", "DD"):
        errs.append("Select an active D&D owner.")
    return errs


def _apply_next_action(ctx: Ctx, e: DDEngagement, n: dict):
    u = ctx.db.get(User, _uuid(n["owner_id"]))
    before = {"action": e.na_text, "due": e.na_due, "owner": e.na_owner_name} if e.na_text and not e.na_done_at else None
    e.na_text, e.na_due, e.na_owner_id, e.na_owner_name = clean(n["text"])[:300], _date(n["due"]), u.id, u.name
    e.na_set_at, e.na_set_by_name, e.na_done_at, e.na_done_by_name, e.na_done_note = clock.now(), ctx.name, None, None, None
    _log(ctx, e, "Next action set", f"{e.na_text}, due {e.na_due.isoformat()}, owner {u.name}", before, {"action": e.na_text, "due": e.na_due, "owner": u.name})


def complete_follow_up(ctx: Ctx, eid: uuid.UUID, outcome: str, next_action: dict | None = None) -> DDEngagement:
    ctx.require("dd.edit")
    e = get(ctx, eid, lock=True)
    x = e.dispatch
    if not x or not x.fu_due:
        raise Invalid("There is no delivery follow-up on this engagement.")
    if x.fu_done_at:
        raise Invalid("This follow-up is already complete.")
    if len(clean(outcome)) < 5:
        raise Invalid("Describe the follow-up outcome (at least 5 characters).")
    if next_action and next_action.get("text"):
        errs = _next_action_errors(ctx, next_action)
        if errs:
            raise Invalid(errs)
    x.fu_done_at, x.fu_by_name, x.fu_outcome = clock.now(), ctx.name, clean(outcome)[:500]
    _log(ctx, e, "Delivery follow-up completed", clean(outcome))
    if next_action and next_action.get("text"):
        _apply_next_action(ctx, e, next_action)
    _touch(ctx, e)
    return _done(ctx, e)


def set_next_action(ctx: Ctx, eid: uuid.UUID, n: dict) -> DDEngagement:
    e = _open(ctx, eid)
    errs = _next_action_errors(ctx, n)
    if errs:
        raise Invalid(errs)
    _apply_next_action(ctx, e, n)
    _touch(ctx, e)
    return _done(ctx, e)


def complete_next_action(ctx: Ctx, eid: uuid.UUID, note: str) -> DDEngagement:
    ctx.require("dd.edit")
    e = get(ctx, eid, lock=True)
    if not e.na_text or e.na_done_at:
        raise Invalid("There is no open next action.")
    if len(clean(note)) < 3:
        raise Invalid("Say what was done (at least 3 characters).")
    e.na_done_at, e.na_done_by_name, e.na_done_note = clock.now(), ctx.name, clean(note)[:500]
    _touch(ctx, e)
    _log(ctx, e, "Next action completed", f"{e.na_text} – {clean(note)}")
    return _done(ctx, e)


def set_order(ctx: Ctx, eid: uuid.UUID, ref: str, details: str) -> DDEngagement:
    ctx.require("dd.edit")
    e = get(ctx, eid, lock=True)
    ref, details = clean(ref), clean(details)
    if len(ref) > 40:
        raise Invalid("Order reference must be 40 characters or fewer.")
    if len(details) > 500:
        raise Invalid("Order details must be 500 characters or fewer.")
    if not ref and details:
        raise Invalid("Enter the order reference for these details.")
    before = {"order_ref": e.order_ref, "order_details": e.order_details}
    e.order_ref, e.order_details = ref, details
    _touch(ctx, e)
    _log(ctx, e, "Order reference updated", "Reference only; orders are processed outside this system", before, {"order_ref": ref, "order_details": details})
    return _done(ctx, e)


def add_contact(ctx: Ctx, eid: uuid.UUID, type_: str, note: str) -> DDEngagement:
    ctx.require("dd.edit")
    e = get(ctx, eid, lock=True)
    if type_ not in DD_CONTACT_TYPES:
        raise Invalid("Select the type of contact.")
    if not 3 <= len(clean(note)) <= 1000:
        raise Invalid("Write a note of 3–1,000 characters.")
    ctx.db.add(DDContact(engagement_id=e.id, at=clock.now(), by_id=ctx.user_id, by_name=ctx.name, type=type_, note=clean(note)))
    _touch(ctx, e)
    _log(ctx, e, "Engagement logged", f"{type_}: {clean(note)[:80]}")
    return _done(ctx, e)


def close(ctx: Ctx, eid: uuid.UUID, outcome: str) -> DDEngagement:
    e = _open(ctx, eid)
    if len(clean(outcome)) < 5:
        raise Invalid("Give the closing outcome (at least 5 characters).")
    e.status, e.closed_at, e.closed_by_name, e.close_outcome = "Closed", clock.now(), ctx.name, clean(outcome)[:500]
    _touch(ctx, e)
    _log(ctx, e, "Engagement closed", clean(outcome))
    return _done(ctx, e)


def reopen(ctx: Ctx, eid: uuid.UUID, reason: str) -> DDEngagement:
    ctx.require("dd.override")  # BR-17: Super Admin only
    e = get(ctx, eid, lock=True)
    if e.status != "Closed":
        raise Invalid("Only closed engagements can be reopened.")
    if len(clean(reason)) < 5:
        raise Invalid("Give a reason for reopening (at least 5 characters).")
    e.status = "Open"
    _touch(ctx, e)
    _log(ctx, e, "Engagement reopened", clean(reason))
    return _done(ctx, e)


def set_blacklist(ctx: Ctx, customer_id: uuid.UUID, status: str, category: str | None, reason: str) -> Customer:
    ctx.require("dd.blacklist")
    c = ctx.db.scalar(select(Customer).where(Customer.id == customer_id).with_for_update(of=Customer))
    if not c:
        raise NotFound("Customer not found.")
    reason = clean(reason)
    if status not in ("Active", "Blacklisted"):
        raise Invalid("Choose Active or Blacklisted.")
    if status == "Blacklisted" and category not in ("A", "B", "C"):
        raise Invalid("Select the blacklist category (A, B or C).")
    if len(reason) < 5:
        raise Invalid("Give a reason (at least 5 characters).")
    if status == c.dd_status and (status == "Active" or c.bl_category == category):
        raise Invalid("Nothing has changed.")
    before = {"status": c.dd_status, "category": c.bl_category or ""}
    c.dd_status = status
    if status == "Blacklisted":
        c.bl_category, c.bl_reason, c.bl_at, c.bl_by_id, c.bl_by_name = category, reason, clock.now(), ctx.user_id, ctx.name
    else:
        c.bl_category = c.bl_reason = c.bl_at = c.bl_by_id = c.bl_by_name = None
    c.updated_by_id = ctx.user_id
    audit.log(ctx, "Customer", c.id, c.code, "D&D blacklist set" if status == "Blacklisted" else "D&D blacklist removed", reason,
              before, {"status": status, "category": category if status == "Blacklisted" else ""}, scope="dd", customer_id=c.id)
    ctx.db.commit()
    return c


def dashboard(ctx: Ctx) -> dict:
    ctx.require("dd.view")
    t = today()
    fu = list(ctx.db.scalars(select(DDEngagement).join(DDDispatch).where(DDDispatch.fu_due.is_not(None), DDDispatch.fu_done_at.is_(None)).order_by(DDDispatch.fu_due)))
    na = list(ctx.db.scalars(select(DDEngagement).where(DDEngagement.na_text.is_not(None), DDEngagement.na_done_at.is_(None)).order_by(DDEngagement.na_due)))
    transit = list(ctx.db.scalars(select(DDEngagement).join(DDDispatch).where(DDDispatch.delivered_date.is_(None))))
    return {"today": t.isoformat(), "follow_ups": fu, "next_actions": na, "in_transit": transit,
            "blacklisted": list(ctx.db.scalars(select(Customer).where(Customer.dd_status == "Blacklisted").order_by(Customer.name)))}


# ---------------- utilities ----------------
def _sample_line(e: DDEngagement, line_id) -> DDSample:
    l = next((x for x in e.samples if x.id == _uuid(line_id)), None)
    if not l:
        raise Invalid("Sample not found on this engagement.")
    return l


def _done(ctx: Ctx, e: DDEngagement) -> DDEngagement:
    ctx.db.commit()
    ctx.db.refresh(e)
    return e


def _uuid(x):
    try:
        return x if isinstance(x, uuid.UUID) else uuid.UUID(str(x))
    except (ValueError, TypeError):
        return None


def _date(x):
    if isinstance(x, date):
        return x
    try:
        return date.fromisoformat(str(x))
    except (ValueError, TypeError):
        return None
