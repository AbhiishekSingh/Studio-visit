"""Studio visits: pending-feedback alert, draft cart, checkout and the locked issue (CR 3.1–3.4)."""
import uuid
from datetime import date, timedelta

from sqlalchemy import select

from app.core import clock
from app.core.errors import Conflict, Denied, Invalid, NotFound
from app.core.security import encrypt, new_opaque_token, token_hash
from app.models import Customer, FeedbackToken, Issue, IssueVersion, Sample, Studio, User, Visit, VisitLine
from app.models.visits import FEEDBACK_CHANNELS, INTERESTS, PURPOSES
from app.services import audit, numbering
from app.services import settings as settings_svc
from app.services.context import Ctx
from app.services.rules import clean, fmt_qty, qty_error, to_decimal, valid_email

CANCEL_REASONS = ("Customer left without samples", "Duplicate visit", "Entered by mistake", "Customer will return later", "Other")


# ---------------- helpers ----------------
def ref(v: Visit) -> str:
    return v.issue.no if v.issue else v.no


def link_state(issue: Issue | None) -> str:
    t = issue.token if issue else None
    if not t:
        return "none"
    if t.revoked_at:
        return "revoked"
    if clock.now() > t.expires_at:
        return "expired"
    return "open"


def fb_status(v: Visit) -> str:
    if v.status != "Issued":
        return ""
    got = sum(1 for l in v.lines if l.fb_status == "Received")
    if got == len(v.lines):
        return "Completed"
    st = link_state(v.issue)
    if st == "revoked":
        return "Link revoked"
    if st == "expired":
        return "Expired"
    return "Partially received" if got else "Awaiting feedback"


def studio_today(st: Studio | dict) -> date:
    tz = st.timezone if isinstance(st, Studio) else st.get("timezone", "Asia/Kolkata")
    return clock.local_date(tz)


def _snap_studio(st: Studio) -> dict:
    return {"name": st.name, "city": st.city, "code": st.code, "timezone": st.timezone}


def _snap_customer(c: Customer) -> dict:
    return {"name": c.name, "company": c.company, "email": c.email, "mobile": c.mobile, "code": c.code}


def _touch(ctx: Ctx, v: Visit) -> None:
    v.last_edited_by_id, v.last_edited_by_name, v.last_edited_at = ctx.user_id, ctx.name, clock.now()
    v.updated_by_id = ctx.user_id


def get_visit(ctx: Ctx, visit_id: uuid.UUID, lock: bool = False, view: bool = False) -> Visit:
    ctx.require("studio.view")
    q = select(Visit).where(Visit.id == visit_id)
    if lock:
        q = q.with_for_update(of=Visit)
    v = ctx.db.scalar(q)
    if not v:
        raise NotFound("This visit does not exist.")
    if not ctx.can_studio(v.studio_id):
        raise Denied("This visit belongs to a studio you are not assigned to.")
    if view:
        audit.log_view(ctx, "Visit", v.id, ref(v), studio_id=v.studio_id, customer_id=v.customer_id)
    return v


def list_visits(ctx: Ctx, status: str = "", studio_id: uuid.UUID | None = None, customer_id: uuid.UUID | None = None,
                date_from: date | None = None, date_to: date | None = None, q: str = "", feedback: str = "",
                limit: int = 50, offset: int = 0) -> tuple[list[Visit], int]:
    ctx.require("studio.view")
    ids = ctx.studio_ids()
    if studio_id:
        if studio_id not in ids:
            raise Denied("You are not assigned to this studio.")
        ids = [studio_id]
    stmt = select(Visit).where(Visit.studio_id.in_(ids))
    if status:
        stmt = stmt.where(Visit.status == status)
    if customer_id:
        stmt = stmt.where(Visit.customer_id == customer_id)
    if date_from:
        stmt = stmt.where(Visit.visit_date >= date_from)
    if date_to:
        stmt = stmt.where(Visit.visit_date <= date_to)
    if date_from and date_to and date_from > date_to:
        raise Invalid("The From date is after the To date.")
    if q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.outerjoin(Issue).join(Customer, Visit.customer_id == Customer.id).where(
            Visit.no.ilike(like) | Issue.no.ilike(like) | Customer.name.ilike(like) | Customer.company.ilike(like))
    stmt = stmt.order_by(Visit.visit_date.desc(), Visit.created_at.desc())
    limit = min(limit, 200)
    if not feedback:
        from sqlalchemy import func
        total = ctx.db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery()))
        return list(ctx.db.scalars(stmt.limit(limit).offset(offset))), total
    # Feedback status is derived from lines and the link, so it is filtered after loading issued visits.
    rows = [v for v in ctx.db.scalars(stmt.where(Visit.status == "Issued"))
            if (fb_status(v) in ("Awaiting feedback", "Partially received") if feedback == "Waiting" else fb_status(v) == feedback)]
    return rows[offset:offset + limit], len(rows)


# ---------------- drafts page ----------------
DRAFT_STATES = {"open": ("Draft",), "cancelled": ("Cancelled",), "all": ("Draft", "Cancelled")}
DRAFT_SORTS = ("recent", "oldest", "visit_date")


def _last_change():
    from sqlalchemy import func
    return func.coalesce(Visit.last_edited_at, Visit.saved_at, Visit.created_at)


def _draft_query(ctx: Ctx, state: str, studio_id: uuid.UUID | None, person_id: uuid.UUID | None,
                 date_from: date | None, date_to: date | None, q: str, idle_days: int | None):
    ctx.require("studio.view")
    if state not in DRAFT_STATES:
        raise Invalid("Unknown draft state.")
    if date_from and date_to and date_from > date_to:
        raise Invalid("The From date is after the To date.")
    ids = ctx.studio_ids()
    if studio_id:
        if studio_id not in ids:
            raise Denied("You are not assigned to this studio.")
        ids = [studio_id]
    stmt = (select(Visit).join(Customer, Visit.customer_id == Customer.id)
            .where(Visit.studio_id.in_(ids), Visit.status.in_(DRAFT_STATES[state])))
    if person_id:
        stmt = stmt.where((Visit.created_by_id == person_id) | (Visit.last_edited_by_id == person_id))
    if date_from:
        stmt = stmt.where(Visit.visit_date >= date_from)
    if date_to:
        stmt = stmt.where(Visit.visit_date <= date_to)
    if idle_days:
        stmt = stmt.where(_last_change() < clock.now() - timedelta(days=idle_days))
    if q.strip():
        like = f"%{q.strip()}%"
        digits = "".join(ch for ch in q if ch.isdigit())
        cond = (Visit.no.ilike(like) | Visit.purpose.ilike(like) | Visit.created_by_name.ilike(like) | Customer.name.ilike(like)
                | Customer.company.ilike(like) | Customer.email.ilike(like) | Customer.mobile.ilike(like) | Customer.code.ilike(like))
        if len(digits) >= 4:
            cond = cond | Customer.mobile_norm.like(f"%{digits}%")
        stmt = stmt.where(cond)
    return stmt


def list_drafts(ctx: Ctx, state: str = "open", studio_id: uuid.UUID | None = None, person_id: uuid.UUID | None = None,
                date_from: date | None = None, date_to: date | None = None, q: str = "", idle_days: int | None = None,
                sort: str = "recent", limit: int = 50, offset: int = 0) -> tuple[list[Visit], int]:
    """Drafts (and, on request, cancelled drafts) at the user's studios, with the Drafts page filters."""
    from sqlalchemy import func
    stmt = _draft_query(ctx, state, studio_id, person_id, date_from, date_to, q, idle_days)
    total = ctx.db.scalar(select(func.count()).select_from(stmt.subquery()))
    order = {"recent": (_last_change().desc(),), "oldest": (_last_change().asc(),),
             "visit_date": (Visit.visit_date.desc(), Visit.created_at.desc())}.get(sort if sort in DRAFT_SORTS else "recent")
    return list(ctx.db.scalars(stmt.order_by(*order).limit(max(1, min(limit, 200))).offset(offset))), total


def draft_people(ctx: Ctx) -> list[dict]:
    """Everyone who started or last changed a draft at the user's studios, for the person filter."""
    ctx.require("studio.view")
    from app.models import User
    ids = ctx.studio_ids()
    q = select(Visit.created_by_id, Visit.last_edited_by_id).where(Visit.studio_id.in_(ids), Visit.status.in_(("Draft", "Cancelled")))
    uids = {u for row in ctx.db.execute(q) for u in row if u}
    users = ctx.db.scalars(select(User).where(User.id.in_(uids))) if uids else []
    return sorted(({"id": str(u.id), "name": u.name} for u in users), key=lambda x: x["name"])


# ---------------- pending feedback alert ----------------
def pending_for(ctx: Ctx, customer_id: uuid.UUID) -> dict:
    """Feedback still pending for this customer across ALL studios. Lines at studios the user cannot see
    are counted and the studio named, without details (BR-10)."""
    res = {"total": 0, "expired": 0, "visible": [], "hidden_count": 0, "hidden_studios": {}, "any": False}
    for v in ctx.db.scalars(select(Visit).where(Visit.customer_id == customer_id, Visit.status == "Issued")):
        pend = [l for l in v.lines if l.fb_status != "Received"]
        if not pend:
            continue
        state = link_state(v.issue)
        if state == "open":
            res["total"] += len(pend)
        else:
            res["expired"] += len(pend)
        if ctx.can_studio(v.studio_id):
            res["visible"].append({"visit_id": str(v.id), "issue_no": v.issue.no, "studio": v.studio_snap["name"], "state": state,
                                   "issued_at": v.issue.issued_at.isoformat(), "received": len(v.lines) - len(pend), "lines": len(v.lines),
                                   "pending": [{"line_id": str(l.id), "code": l.code, "name": l.name} for l in pend]})
        else:
            res["hidden_count"] += len(pend)
            n = v.studio_snap["name"]
            res["hidden_studios"][n] = res["hidden_studios"].get(n, 0) + len(pend)
    res["any"] = res["total"] + res["expired"] > 0
    return res


def open_drafts(ctx: Ctx, customer_id: uuid.UUID, studio_id: uuid.UUID) -> list[Visit]:
    return list(ctx.db.scalars(select(Visit).where(Visit.status == "Draft", Visit.customer_id == customer_id, Visit.studio_id == studio_id)))


# ---------------- start a visit ----------------
def start_visit(ctx: Ctx, d: dict, alert_acknowledged: bool = False, override_reason: str = "", open_draft_ack: bool = False) -> Visit:
    ctx.require("visit.create")
    errs = []
    s = settings_svc.get_all(ctx.db)
    c = ctx.db.get(Customer, _uuid(d.get("customer_id")))
    st = ctx.db.get(Studio, _uuid(d.get("studio_id")))
    if not c:
        errs.append("Select a customer.")
    elif not c.active:
        errs.append("This customer is inactive.")
    if not st or not ctx.can_studio(st.id):
        errs.append("Select a studio you are assigned to.")
    elif not st.active:
        errs.append("This studio is inactive.")
    vd = _date(d.get("visit_date"))
    if not vd:
        errs.append("Enter a valid visit date.")
    elif st:
        ago = (studio_today(st) - vd).days
        if ago < 0:
            errs.append("Visit date cannot be in the future.")
        elif ago > s["max_back_days"]:
            errs.append(f"Visit date cannot be more than {s['max_back_days']} days ago.")
    if d.get("purpose") not in PURPOSES:
        errs.append("Select the purpose of the visit.")
    if len(clean(d.get("remarks"))) > 500:
        errs.append("Remarks must be 500 characters or fewer.")
    if errs:
        raise Invalid(errs)
    drafts = open_drafts(ctx, c.id, st.id)
    if drafts and not open_draft_ack:
        raise Invalid(f"{drafts[0].no} is already open for this customer at this studio. Resume it, or confirm a new visit.",
                      "open_draft", visit_id=str(drafts[0].id))
    alert = pending_for(ctx, c.id)
    reason = clean(override_reason)
    if alert["any"]:
        if not alert_acknowledged:
            raise Invalid("This customer has samples awaiting feedback. Review them and confirm to continue.", "pending_feedback", alert=alert)
        if s["require_override_reason"] and len(reason) < 5:
            raise Invalid("Give a reason (at least 5 characters) for continuing despite pending feedback.", "override_reason")
    now = clock.now()
    v = Visit(no=f"V-{st.code}-{numbering.next_value(ctx.db, 'visit:' + st.code):04d}", studio_id=st.id, customer_id=c.id,
              contact=clean(d.get("contact"))[:80] or c.name, purpose=d["purpose"], remarks=clean(d.get("remarks")), visit_date=vd,
              status="Draft", created_by_id=ctx.user_id, created_by_name=ctx.name, studio_snap=_snap_studio(st),
              last_edited_by_id=ctx.user_id, last_edited_by_name=ctx.name, last_edited_at=now, updated_by_id=ctx.user_id)
    ctx.db.add(v)
    ctx.db.flush()
    audit.log(ctx, "Visit", v.id, v.no, "Visit started", f"{v.purpose} at {st.name} for {c.name}", studio_id=st.id, customer_id=c.id)
    if drafts:
        audit.log(ctx, "Visit", v.id, v.no, "Started despite open draft", ", ".join(x.no for x in drafts), studio_id=st.id, customer_id=c.id)
    if alert["any"]:
        lines = [{"visit_id": x["visit_id"], "issue_no": x["issue_no"], "line_id": p["line_id"], "code": p["code"], "name": p["name"], "state": x["state"]}
                 for x in alert["visible"] for p in x["pending"]]
        v.override = {"at": now.isoformat(), "by": ctx.name, "pending": alert["total"], "expired": alert["expired"],
                      "hidden": alert["hidden_count"], "hidden_studios": alert["hidden_studios"], "reason": reason, "lines": lines}
        hid = f", {alert['hidden_count']} at other studios" if alert["hidden_count"] else ""
        audit.log(ctx, "Visit", v.id, v.no, "Pending-feedback alert shown",
                  f"{c.name}: {alert['total']} awaiting, {alert['expired']} expired without feedback{hid}", studio_id=st.id, customer_id=c.id)
        audit.log(ctx, "Visit", v.id, v.no, "Continued despite pending feedback",
                  f"{ctx.name}{' – ' + reason if reason else ''}. Lines: {', '.join(l['issue_no'] + ' ' + l['code'] for l in lines) or 'other studios only'}",
                  studio_id=st.id, customer_id=c.id)
    ctx.db.commit()
    return v


# ---------------- draft cart ----------------
def _editable(ctx: Ctx, visit_id: uuid.UUID) -> Visit:
    v = get_visit(ctx, visit_id, lock=True)
    if v.status != "Draft":
        raise Invalid({"Issued": "This visit is issued and locked. Only a Super Admin can correct it.",
                       "Voided": "This issue was voided.", "Cancelled": "This draft was cancelled and is read-only."}.get(v.status, "This visit cannot be edited."),
                      "locked")
    return v


def _check_version(v: Visit, expected: int | None):
    if expected is not None and v.version != expected:
        raise Conflict(f"{v.no} was changed by {v.last_edited_by_name or 'someone else'}. Reload it and try again.", current_version=v.version)


def _active_sample(ctx: Ctx, sample_id) -> Sample:
    s = ctx.db.get(Sample, _uuid(sample_id))
    if not s or not s.active or not s.type.active:
        raise Invalid("This sample is no longer active.")
    return s


def add_line(ctx: Ctx, visit_id: uuid.UUID, sample_id, qty=None, expected_version: int | None = None) -> Visit:
    v = _editable(ctx, visit_id)
    _check_version(v, expected_version)
    s = _active_sample(ctx, sample_id)
    t = s.type
    ex = next((l for l in v.lines if l.sample_id == s.id), None)
    if ex:
        nq = ex.qty + t.step if qty is None else to_decimal(qty)
        e = qty_error(t, nq)
        if e:
            raise Invalid(f"{s.code}: {e}" if qty is not None else f"{s.code} is already at the maximum of {fmt_qty(t.max_qty)} {t.unit}.")
        old, ex.qty = ex.qty, nq
        ex.updated_by_id = ctx.user_id
        audit.log(ctx, "Cart", v.id, v.no, "Quantity changed", f"{s.code}: {fmt_qty(old)} → {fmt_qty(nq)} {t.unit}", studio_id=v.studio_id)
    else:
        q = t.step if qty is None else to_decimal(qty)
        e = qty_error(t, q)
        if e:
            raise Invalid(f"{s.code}: {e}")
        pos = max([l.position for l in v.all_lines] + [0]) + 1
        ctx.db.add(VisitLine(visit_id=v.id, sample_id=s.id, position=pos, code=s.code, name=s.name, type_name=t.name, unit=t.unit,
                             qty=q, created_by_id=ctx.user_id, updated_by_id=ctx.user_id))
        audit.log(ctx, "Cart", v.id, v.no, "Sample added", f"{s.code} {s.name}", studio_id=v.studio_id)
    _touch(ctx, v)
    return _commit_refresh(ctx, v)


def set_qty(ctx: Ctx, visit_id: uuid.UUID, line_id: uuid.UUID, qty, expected_version: int | None = None) -> Visit:
    v = _editable(ctx, visit_id)
    _check_version(v, expected_version)
    l = _line(v, line_id)
    s = ctx.db.get(Sample, l.sample_id)
    e = qty_error(s.type, qty)
    if e:
        raise Invalid(e)
    nq = to_decimal(qty)
    if nq != l.qty:
        old, l.qty = l.qty, nq
        l.updated_by_id = ctx.user_id
        _touch(ctx, v)
        audit.log(ctx, "Cart", v.id, v.no, "Quantity changed", f"{l.code}: {fmt_qty(old)} → {fmt_qty(nq)} {l.unit}", studio_id=v.studio_id)
    return _commit_refresh(ctx, v)


def remove_line(ctx: Ctx, visit_id: uuid.UUID, line_id: uuid.UUID, expected_version: int | None = None) -> Visit:
    v = _editable(ctx, visit_id)
    _check_version(v, expected_version)
    l = _line(v, line_id)
    l.removed_at, l.removed_by_name = clock.now(), ctx.name
    _touch(ctx, v)
    audit.log(ctx, "Cart", v.id, v.no, "Sample removed", f"{l.code} {l.name}", studio_id=v.studio_id)
    return _commit_refresh(ctx, v)


def restore_line(ctx: Ctx, visit_id: uuid.UUID, line_id: uuid.UUID) -> Visit:
    v = _editable(ctx, visit_id)
    l = ctx.db.get(VisitLine, line_id)
    if not l or l.visit_id != v.id or l.removed_at is None:
        raise Invalid("There is nothing to undo for this sample.")
    if any(x.sample_id == l.sample_id for x in v.lines):
        raise Invalid(f"{l.code} is already back in the cart.")
    l.removed_at = l.removed_by_name = None
    _touch(ctx, v)
    audit.log(ctx, "Cart", v.id, v.no, "Sample removal undone", l.code, studio_id=v.studio_id)
    return _commit_refresh(ctx, v)


def take_over(ctx: Ctx, visit_id: uuid.UUID) -> Visit:
    v = _editable(ctx, visit_id)
    prev = v.last_edited_by_name
    _touch(ctx, v)
    audit.log(ctx, "Cart", v.id, v.no, "Draft taken over", f"{ctx.name} is now editing the draft last changed by {prev}", studio_id=v.studio_id)
    return _commit_refresh(ctx, v)


def save_draft(ctx: Ctx, visit_id: uuid.UUID, expected_version: int | None = None) -> Visit:
    v = _editable(ctx, visit_id)
    _check_version(v, expected_version)
    if not v.lines:
        raise Invalid("Add at least one sample before saving the draft.")
    v.saved_at = clock.now()
    _touch(ctx, v)
    audit.log(ctx, "Cart", v.id, v.no, "Draft saved", f"{len(v.lines)} line(s)", studio_id=v.studio_id)
    return _commit_refresh(ctx, v)


def cancel_draft(ctx: Ctx, visit_id: uuid.UUID, reason: str, remarks: str = "") -> Visit:
    v = _editable(ctx, visit_id)
    if reason not in CANCEL_REASONS:
        raise Invalid("Select a reason for cancelling.")
    if reason == "Other" and len(clean(remarks)) < 5:
        raise Invalid("Describe the reason (at least 5 characters) when you choose Other.")
    v.status = "Cancelled"
    v.cancel_reason, v.cancel_remarks, v.cancelled_at, v.cancelled_by_name = reason, clean(remarks)[:500], clock.now(), ctx.name
    _touch(ctx, v)
    audit.log(ctx, "Cart", v.id, v.no, "Draft cancelled", reason + (f" – {clean(remarks)}" if clean(remarks) else ""), studio_id=v.studio_id)
    return _commit_refresh(ctx, v)


# ---------------- checkout ----------------
def checkout_errors(ctx: Ctx, v: Visit) -> list[dict]:
    errs = []
    c = v.customer
    if not c.active:
        errs.append({"field": "customer", "msg": f"{c.name} is inactive. Reactivate the customer or cancel this draft."})
    if not c.email:
        errs.append({"field": "email", "msg": f"{c.name} has no email address. Add one so the issue summary and feedback link can be sent."})
    elif not valid_email(c.email):
        errs.append({"field": "email", "msg": f"{c.email} is not a valid email address."})
    if not v.lines:
        errs.append({"field": "lines", "msg": "The cart is empty. Add at least one sample."})
    for l in v.lines:
        s = ctx.db.get(Sample, l.sample_id)
        if not s.active or not s.type.active:
            errs.append({"field": "line", "line_id": str(l.id), "msg": f"{l.code} is no longer active. Remove it from the cart."})
            continue
        e = qty_error(s.type, l.qty)
        if e:
            errs.append({"field": "line", "line_id": str(l.id), "msg": f"{l.code}: {e}"})
    if not v.studio.active:
        errs.append({"field": "studio", "msg": "This studio has been deactivated."})
    return errs


def review(ctx: Ctx, visit_id: uuid.UUID) -> dict:
    """Everything the Review and issue page shows before the samples are issued: the checks, the exact email
    the customer will get (with a placeholder number and link, both made at issue), the link validity and
    reminder schedule, feedback still pending from earlier issues and whether email is set up."""
    from app.services import emails
    v = get_visit(ctx, visit_id)
    if v.status != "Draft":
        return {"status": v.status, "issue_no": v.issue.no if v.issue else None}
    ctx.require("visit.create")
    s = settings_svc.get_all(ctx.db)
    st, c = v.studio, v.customer
    today = clock.local_date(st.timezone)
    expires = today + timedelta(days=s["link_days"])
    issue_no = f"SIN-{st.code}-{today.year}-____"
    lines, samples = [], {}
    for l in v.lines:
        smp = ctx.db.get(Sample, l.sample_id)
        lines.append({"code": smp.code, "name": smp.name, "qty": fmt_qty(l.qty), "unit": smp.type.unit})
        samples[str(l.id)] = {"colour": smp.colour, "colour_name": smp.colour_name, "weave": smp.weave, "collection": smp.collection,
                              "season": smp.season, "composition": smp.composition, "gsm": smp.gsm,
                              "image_url": f"/media/{smp.image_path}" if smp.image_path else None}
    snap = {"studio": st.name, "first_name": (c.name or "").split(" ")[0], "issue_no": issue_no, "version": 1,
            "expires_at": expires.isoformat(), "lines": lines}
    owner = ctx.db.get(User, v.created_by_id) if v.created_by_id else None
    errs = checkout_errors(ctx, v)
    pend = pending_for(ctx, c.id)
    mail = emails.status()
    checks = [
        {"key": "customer", "label": "Customer is active", "ok": c.active},
        {"key": "email", "label": "Customer has a valid email address", "ok": not any(e["field"] == "email" for e in errs)},
        {"key": "lines", "label": "Cart has at least one sample", "ok": bool(v.lines)},
        {"key": "qty", "label": "Every sample is active and within its quantity limit", "ok": not any(e["field"] == "line" for e in errs)},
        {"key": "studio", "label": "Studio is active", "ok": st.active},
    ]
    return {
        "status": v.status, "checks": checks, "errors": errs, "issue_no_pattern": issue_no,
        "link_days": s["link_days"], "expires_on": expires.isoformat(), "reminder_days": list(s["reminder_days"]),
        "reminder_dates": [(today + timedelta(days=d)).isoformat() for d in s["reminder_days"]],
        "email": {"to": c.email, "cc": owner.email if owner else "", "subject": f"Samples issued at {st.name} – {issue_no}",
                  "body": emails.compose("Issue summary", snap, "(a personal feedback link is created when you issue)"),
                  "mode": mail["mode"], "from": mail["from"], "from_name": mail["from_name"]},
        "pending": pend, "samples": samples,
    }


def checkout(ctx: Ctx, visit_id: uuid.UUID, expected_version: int | None = None) -> Visit:
    """Issue the samples. The visit row is locked for the whole transaction, so a double click or two
    users issuing the same draft results in exactly one issue, one number and one email."""
    from app.services import emails
    v = get_visit(ctx, visit_id, lock=True)
    if v.status != "Draft":
        raise Invalid(f"This visit was already {v.status.lower()}{' as ' + v.issue.no if v.issue else ''}.", "already_" + v.status.lower())
    _check_version(v, expected_version)
    errs = checkout_errors(ctx, v)
    if errs:
        audit.log(ctx, "Visit", v.id, v.no, "Checkout blocked by validation", " ".join(e["msg"] for e in errs), studio_id=v.studio_id)
        ctx.db.commit()
        raise Invalid([e["msg"] for e in errs], "checkout_invalid", errors=errs)
    s = settings_svc.get_all(ctx.db)
    st, c, now = v.studio, v.customer, clock.now()
    yr = clock.local_date(st.timezone).year
    no = f"SIN-{st.code}-{yr}-{numbering.next_value(ctx.db, f'issue:{st.code}:{yr}'):04d}"
    v.status = "Issued"
    v.studio_snap = _snap_studio(st)
    v.customer_snap = _snap_customer(c)
    for l in v.lines:  # final snapshot of the sample details
        smp = ctx.db.get(Sample, l.sample_id)
        l.code, l.name, l.type_name, l.unit = smp.code, smp.name, smp.type.name, smp.type.unit
    issue = Issue(visit_id=v.id, no=no, version=1, issued_at=now, issued_by_id=ctx.user_id, issued_by_name=ctx.name, email=c.email,
                  link_days=s["link_days"], reminder_days=list(s["reminder_days"]), reminders_sent=[])
    ctx.db.add(issue)
    ctx.db.flush()
    new_token(ctx, issue)
    _add_version(ctx, v, issue, "Issued")
    _touch(ctx, v)
    audit.log(ctx, "Visit", v.id, v.no, "Checked out and issued", f"{no}, {len(v.lines)} sample line(s); transaction locked", studio_id=v.studio_id, customer_id=c.id)
    audit.log(ctx, "Issue note", v.id, no, "Sample Issue Note generated", "Version 1", studio_id=v.studio_id, customer_id=c.id)
    ctx.db.flush()
    ctx.db.refresh(v)
    emails.queue(ctx, v, "Issue summary")
    return _commit_refresh(ctx, v)


def new_token(ctx: Ctx, issue: Issue, reason_old: str = "replaced", link_days: int | None = None) -> tuple[FeedbackToken, str]:
    now = clock.now()
    for t in issue.tokens:
        if t.current:
            t.current = False
            if not t.revoked_at:
                t.revoked_at, t.revoke_reason = now, reason_old
    ctx.db.flush()
    value = new_opaque_token()
    t = FeedbackToken(issue_id=issue.id, token_hash=token_hash(value), token_enc=encrypt(value), current=True, created_at=now,
                      expires_at=now + timedelta(days=link_days or issue.link_days))
    ctx.db.add(t)
    ctx.db.flush()
    ctx.db.refresh(issue)
    return t, value


def _add_version(ctx: Ctx, v: Visit, issue: Issue, reason: str) -> None:
    ctx.db.add(IssueVersion(issue_id=issue.id, version=issue.version, at=clock.now(), by_id=ctx.user_id, by_name=ctx.name, reason=reason,
                            email=issue.email, customer_snap=dict(v.customer_snap or {}), studio_snap=dict(v.studio_snap),
                            lines=[{"code": l.code, "name": l.name, "type": l.type_name, "unit": l.unit, "qty": str(l.qty)} for l in v.lines]))


# ---------------- after issue ----------------
def _issued(ctx: Ctx, visit_id: uuid.UUID, msg: str) -> Visit:
    v = get_visit(ctx, visit_id, lock=True)
    if v.status != "Issued":
        raise Invalid(msg)
    return v


def summary(v: Visit) -> dict:
    cs = v.customer_snap or {}
    return {"customer": f"{cs.get('name')}{' (' + cs['company'] + ')' if cs.get('company') else ''}", "email": v.issue.email,
            "lines": ", ".join(f"{l.code} × {fmt_qty(l.qty)}" for l in v.lines)}


def correct(ctx: Ctx, visit_id: uuid.UUID, ch: dict, reason: str, resend: bool = False) -> Visit:
    """Super Admin correction. Every change creates a new note version; nothing is overwritten (BR-04, BR-05)."""
    from app.services import emails
    ctx.require("issue.correct")
    v = _issued(ctx, visit_id, "Only issued visits can be corrected.")
    reason = clean(reason)
    if len(reason) < 5:
        raise Invalid("Give a reason for the correction (at least 5 characters).")
    qty = {str(k): q for k, q in (ch.get("qty") or {}).items()}
    remove = {str(x) for x in (ch.get("remove") or [])}
    add = ch.get("add") or []
    keep = [l for l in v.lines if str(l.id) not in remove]
    if not keep and not add:
        raise Invalid("A correction must leave at least one sample. To cancel the whole issue, use Void issue.")
    for l in keep:
        if str(l.id) in qty:
            s = ctx.db.get(Sample, l.sample_id)
            e = qty_error(s.type, qty[str(l.id)])
            if e:
                raise Invalid(f"{l.code}: {e}")
    adds = []
    for a in add:
        s = _active_sample(ctx, a.get("sample_id"))
        if any(l.sample_id == s.id for l in keep) or sum(1 for x in add if str(x.get("sample_id")) == str(s.id)) > 1:
            raise Invalid(f"{s.code} is already on this issue. Change its quantity instead.")
        e = qty_error(s.type, a.get("qty"))
        if e:
            raise Invalid(f"{s.code}: {e}")
        adds.append((s, to_decimal(a.get("qty"))))
    nc = None
    email = clean(ch.get("email"))
    if ch.get("customer_id") and _uuid(ch["customer_id"]) != v.customer_id:
        nc = ctx.db.get(Customer, _uuid(ch["customer_id"]))
        if not nc or not nc.active:
            raise Invalid("Select an active customer.")
        if not email and not valid_email(nc.email):
            raise Invalid(f"{nc.name} has no valid email. Enter the email for this issue.")
    if email and not valid_email(email):
        raise Invalid("Enter a valid email address for the customer.")
    if not (qty or remove or adds or nc or email):
        raise Invalid("Nothing has changed.")
    before, issue, now = summary(v), v.issue, clock.now()
    for l in v.lines:
        if str(l.id) in remove:
            l.removed_at, l.removed_by_name, l.removed_in_version = now, ctx.name, issue.version + 1
        elif str(l.id) in qty:
            l.qty = to_decimal(qty[str(l.id)])
    pos = max([l.position for l in v.all_lines] + [0])
    for s, q in adds:
        pos += 1
        ctx.db.add(VisitLine(visit_id=v.id, sample_id=s.id, position=pos, code=s.code, name=s.name, type_name=s.type.name, unit=s.type.unit,
                             qty=q, added_in_version=issue.version + 1, created_by_id=ctx.user_id, updated_by_id=ctx.user_id))
    link_replaced = False
    if nc:
        v.customer_id = nc.id
        v.customer_snap = _snap_customer(nc)
        issue.email = email or nc.email
        new_token(ctx, issue, "customer_changed", link_days=settings_svc.get(ctx.db, "link_days"))
        issue.reminders_sent, issue.last_reminder_at = [], None
        link_replaced = True
    elif email:
        issue.email = email
    issue.version += 1
    issue.corrected_at, issue.corrected_by_name = now, ctx.name
    ctx.db.flush()
    ctx.db.refresh(v)
    _add_version(ctx, v, issue, reason)
    _touch(ctx, v)
    audit.log(ctx, "Visit", v.id, v.no, "Administrative correction",
              reason + (" (customer changed; previous feedback link withdrawn)" if link_replaced else ""), before, summary(v),
              studio_id=v.studio_id, customer_id=v.customer_id)
    audit.log(ctx, "Issue note", v.id, issue.no, "Sample Issue Note re-generated", f"Version {issue.version}", studio_id=v.studio_id)
    if resend or link_replaced:
        emails.queue(ctx, v, "Corrected issue summary")
    return _commit_refresh(ctx, v)


def void_issue(ctx: Ctx, visit_id: uuid.UUID, reason: str) -> Visit:
    ctx.require("issue.void")
    v = _issued(ctx, visit_id, "Only issued visits can be voided.")
    if len(clean(reason)) < 5:
        raise Invalid("Give a reason for voiding (at least 5 characters).")
    v.status = "Voided"
    v.void_reason, v.voided_at, v.voided_by_name = clean(reason)[:500], clock.now(), ctx.name
    t = v.issue.token
    if t and not t.revoked_at:
        t.revoked_at, t.revoke_reason = clock.now(), "voided"
    _touch(ctx, v)
    audit.log(ctx, "Visit", v.id, ref(v), "Issue voided", clean(reason) + ". Feedback link withdrawn; reminders stopped.", studio_id=v.studio_id, customer_id=v.customer_id)
    return _commit_refresh(ctx, v)


def record_feedback(ctx: Ctx, visit_id: uuid.UUID, line_id: uuid.UUID, d: dict) -> Visit:
    """Feedback the customer gave by phone, in person and so on, marked with who recorded it (BR-08)."""
    ctx.require("feedback.record")
    v = _issued(ctx, visit_id, "Feedback can only be recorded on issued visits.")
    l = _line(v, line_id)
    if l.fb_status == "Received":
        raise Invalid("Feedback for this sample was already received.")
    _validate_feedback(d, staff=True)
    l.fb_status, l.fb_rating, l.fb_interest, l.fb_comment = "Received", int(d["rating"]), d["interest"], clean(d.get("comment"))[:500]
    l.fb_at, l.fb_source, l.fb_channel, l.fb_by_name, l.fb_customer_id = clock.now(), "staff", d["channel"], ctx.name, v.customer_id
    audit.log(ctx, "Feedback", v.id, ref(v), "Feedback recorded by staff", f"{l.code}: {d['rating']}/5, {d['interest']} (via {d['channel']})",
              studio_id=v.studio_id, customer_id=v.customer_id)
    ctx.db.flush()
    ctx.db.refresh(v)
    if fb_status(v) == "Completed":
        audit.log(ctx, "Feedback", v.id, ref(v), "All feedback received", "Reminders stopped for this visit", studio_id=v.studio_id)
    return _commit_refresh(ctx, v)


def _validate_feedback(d: dict, staff: bool = False) -> None:
    try:
        r = int(d.get("rating"))
    except (TypeError, ValueError):
        r = 0
    if not 1 <= r <= 5:
        raise Invalid("Choose a rating from 1 to 5.")
    if d.get("interest") not in INTERESTS:
        raise Invalid("Choose the customer’s interest." if staff else "Tell us whether you are interested.")
    if staff and d.get("channel") not in FEEDBACK_CHANNELS:
        raise Invalid("Select how the customer gave this feedback.")
    if len(clean(d.get("comment"))) > 500:
        raise Invalid("Comments must be 500 characters or fewer.")


def revoke_link(ctx: Ctx, visit_id: uuid.UUID) -> Visit:
    ctx.require("link.control")
    v = _issued(ctx, visit_id, "Only issued visits have a feedback link.")
    t = v.issue.token
    if not t or t.revoked_at:
        raise Invalid("This link is already withdrawn.")
    t.revoked_at, t.revoke_reason = clock.now(), "revoked"
    audit.log(ctx, "Feedback link", v.id, ref(v), "Feedback link withdrawn", "Reminders stopped", studio_id=v.studio_id)
    return _commit_refresh(ctx, v)


def regenerate_link(ctx: Ctx, visit_id: uuid.UUID, resend: bool) -> Visit:
    from app.services import emails
    ctx.require("link.control")
    v = _issued(ctx, visit_id, "Only issued visits have a feedback link.")
    s = settings_svc.get_all(ctx.db)
    issue = v.issue
    issue.link_days, issue.reminder_days = s["link_days"], list(s["reminder_days"])
    t, _ = new_token(ctx, issue, "replaced")
    issue.reminders_sent, issue.last_reminder_at = [], None
    audit.log(ctx, "Feedback link", v.id, ref(v), "Feedback link regenerated",
              f"Valid until {t.expires_at.date().isoformat()}; reminders on day {', '.join(map(str, issue.reminder_days))}", studio_id=v.studio_id)
    if resend:
        ctx.db.flush()
        ctx.db.refresh(v)
        emails.queue(ctx, v, "New feedback link")
    return _commit_refresh(ctx, v)


def next_reminder(v: Visit) -> dict | None:
    if v.status != "Issued" or link_state(v.issue) != "open" or all(l.fb_status == "Received" for l in v.lines):
        return None
    issue, tz = v.issue, v.studio_snap.get("timezone", "Asia/Kolkata")
    start = clock.local_date(tz, issue.token.created_at)
    today = clock.local_date(tz)
    elapsed = (today - start).days
    pending = [d for d in issue.reminder_days if d not in (issue.reminders_sent or [])]
    if not pending:
        return None
    d = next((x for x in pending if x > elapsed), pending[-1])
    return {"day": d, "date": (today if d <= elapsed else start + timedelta(days=d)).isoformat(), "overdue": d <= elapsed}


# ---------------- small utilities ----------------
def _line(v: Visit, line_id) -> VisitLine:
    l = next((x for x in v.lines if x.id == _uuid(line_id)), None)
    if not l:
        raise Invalid("This sample is no longer part of the visit.")
    return l


def _commit_refresh(ctx: Ctx, v: Visit) -> Visit:
    ctx.db.commit()
    ctx.db.refresh(v)
    return v


def _uuid(x) -> uuid.UUID | None:
    try:
        return x if isinstance(x, uuid.UUID) else uuid.UUID(str(x))
    except (ValueError, TypeError):
        return None


def _date(x) -> date | None:
    if isinstance(x, date):
        return x
    try:
        return date.fromisoformat(str(x))
    except (ValueError, TypeError):
        return None
