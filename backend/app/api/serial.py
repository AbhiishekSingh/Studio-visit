"""Model → JSON shapes returned by the API. Kept in one place so the React app has one contract."""
from app.models import (AuditLog, Courier, Customer, DDEngagement, Email, Sample, SampleType, Studio, User, Visit)
from app.models.people import ROLE_NAMES
from app.services.catalogue import tracking_url
from app.services.context import Ctx
from app.services.rules import fmt_qty
from app.services.visits import fb_status, link_state, next_reminder, ref


def _dt(x):
    return x.isoformat() if x else None


def studio(s: Studio) -> dict:
    return {"id": str(s.id), "code": s.code, "name": s.name, "city": s.city, "timezone": s.timezone, "active": s.active}


def user(u: User) -> dict:
    return {"id": str(u.id), "name": u.name, "email": u.email, "role": u.role, "role_name": ROLE_NAMES[u.role], "active": u.active,
            "studios": [{"id": str(s.id), "code": s.code, "name": s.name} for s in u.studios],
            "must_change_password": u.must_change_password, "last_login_at": _dt(u.last_login_at),
            "locked": bool(u.locked_until)}


def me(ctx: Ctx) -> dict:
    from app.services.context import PERMS
    u = ctx.user
    return {**user(u), "permissions": sorted(p for p, roles in PERMS.items() if u.role in roles),
            "studio_ids": [str(x) for x in ctx.studio_ids()]}


def customer(c: Customer, ctx: Ctx | None = None) -> dict:
    out = {"id": str(c.id), "code": c.code, "name": c.name, "company": c.company, "email": c.email, "mobile": c.mobile, "city": c.city,
           "home_studio": {"id": str(c.home_studio.id), "name": c.home_studio.name} if c.home_studio else None,
           "active": c.active, "version": c.version, "created_at": _dt(c.created_at)}
    # D&D status is shown to everyone (Studio sees it as a warning, BR-15); the reason only to D&D and Super Admin.
    out["dd_status"] = c.dd_status
    out["bl_category"] = c.bl_category
    if ctx is not None and ctx.can("dd.view"):
        out["bl_reason"], out["bl_by"], out["bl_at"] = c.bl_reason, c.bl_by_name, _dt(c.bl_at)
    return out


def sample_type(t: SampleType) -> dict:
    return {"id": str(t.id), "name": t.name, "unit": t.unit, "step": str(t.step), "max_qty": str(t.max_qty), "active": t.active}


def sample(s: Sample) -> dict:
    return {"id": str(s.id), "code": s.code, "name": s.name, "type": sample_type(s.type), "collection": s.collection, "season": s.season,
            "composition": s.composition, "gsm": s.gsm, "colour": s.colour, "colour_name": s.colour_name, "weave": s.weave,
            "image_url": f"/media/{s.image_path}" if s.image_path else None, "active": s.active}


def courier(c: Courier) -> dict:
    return {"id": str(c.id), "name": c.name, "url": c.url, "active": c.active}


def line(l) -> dict:
    return {"id": str(l.id), "sample_id": str(l.sample_id), "code": l.code, "name": l.name, "type": l.type_name, "unit": l.unit,
            "qty": str(l.qty), "added_in_version": getattr(l, "added_in_version", None),
            "step": str(l.sample.type.step), "max_qty": str(l.sample.type.max_qty), "sample_active": l.sample.active and l.sample.type.active,
            "feedback": {"status": l.fb_status, "rating": l.fb_rating, "interest": l.fb_interest, "comment": l.fb_comment,
                         "at": _dt(l.fb_at), "source": getattr(l, "fb_source", "staff"), "channel": l.fb_channel, "by": l.fb_by_name}}


def visit_row(v: Visit) -> dict:
    got = sum(1 for l in v.lines if l.fb_status == "Received")
    return {"id": str(v.id), "no": v.no, "ref": ref(v), "status": v.status, "visit_date": v.visit_date.isoformat(),
            "studio": {"id": str(v.studio_id), "name": v.studio_snap["name"], "code": v.studio_snap["code"]},
            "customer": {"id": str(v.customer_id), "name": (v.customer_snap or {}).get("name") or v.customer.name,
                         "company": (v.customer_snap or {}).get("company", v.customer.company)},
            "purpose": v.purpose, "lines": len(v.lines), "received": got, "feedback_status": fb_status(v),
            "issue_no": v.issue.no if v.issue else None, "created_by": v.created_by_name, "last_edited_by": v.last_edited_by_name,
            "last_edited_at": _dt(v.last_edited_at), "saved_at": _dt(v.saved_at), "version": v.version}


def draft_row(v: Visit) -> dict:
    out = visit_row(v)
    c = v.customer
    last = v.last_edited_at or v.saved_at or v.created_at
    out.update({"customer": {"id": str(c.id), "code": c.code, "name": c.name, "company": c.company, "email": c.email, "mobile": c.mobile},
                "created_at": _dt(v.created_at), "last_change_at": _dt(last), "contact": v.contact,
                "cancel": {"reason": v.cancel_reason, "at": _dt(v.cancelled_at), "by": v.cancelled_by_name} if v.cancelled_at else None})
    return out


def visit(v: Visit, ctx: Ctx) -> dict:
    out = visit_row(v)
    out.update({"contact": v.contact, "remarks": v.remarks, "line_items": [line(l) for l in v.lines], "override": v.override,
                "customer_current": customer(v.customer, ctx),
                "cancel": {"reason": v.cancel_reason, "remarks": v.cancel_remarks, "at": _dt(v.cancelled_at), "by": v.cancelled_by_name} if v.cancelled_at else None,
                "void": {"reason": v.void_reason, "at": _dt(v.voided_at), "by": v.voided_by_name} if v.voided_at else None})
    if v.issue:
        i, t = v.issue, v.issue.token
        out["issue"] = {"no": i.no, "version": i.version, "issued_at": _dt(i.issued_at), "issued_by": i.issued_by_name, "email": i.email,
                        "corrected_at": _dt(i.corrected_at), "corrected_by": i.corrected_by_name,
                        "link": {"state": link_state(i), "expires_at": _dt(t.expires_at) if t else None, "created_at": _dt(t.created_at) if t else None},
                        "reminder_days": i.reminder_days, "reminders_sent": i.reminders_sent, "next_reminder": next_reminder(v),
                        "customer_snap": v.customer_snap,
                        "versions": [{"version": x.version, "at": _dt(x.at), "by": x.by_name, "reason": x.reason, "email": x.email,
                                      "customer": x.customer_snap, "studio": x.studio_snap, "lines": x.lines} for x in i.versions]}
    return out


def email(e: Email) -> dict:
    return {"id": str(e.id), "no": e.no, "kind": e.kind, "to": e.to_addr, "cc": e.cc_addr, "subject": e.subject, "status": e.status,
            "attempts": [{"at": _dt(a.at), "ok": a.ok, "error": a.error, "auto": a.auto, "by": a.by_name} for a in e.attempt_log],
            "issue_no": e.snap.get("issue_no"), "lines": e.snap.get("lines"), "next_attempt_at": _dt(e.next_attempt_at),
            "sent_at": _dt(e.sent_at), "created_at": _dt(e.created_at), "last_error": e.last_error}


def audit_row(a: AuditLog) -> dict:
    return {"id": a.id, "at": _dt(a.at), "actor": a.actor, "user_id": str(a.user_id) if a.user_id else None, "entity": a.entity,
            "entity_id": a.entity_id, "ref": a.ref, "action": a.action, "detail": a.detail, "before": a.before, "after": a.after}


def dd_row(e: DDEngagement) -> dict:
    x = e.dispatch
    return {"id": str(e.id), "no": e.no, "status": e.status, "date": e.date.isoformat(), "type": e.type,
            "customer": {"id": str(e.customer_id), "name": e.customer_snap["name"], "company": e.customer_snap.get("company", ""),
                         "dd_status": e.customer.dd_status, "bl_category": e.customer.bl_category},
            "samples": len(e.samples), "feedback": sum(1 for s in e.samples if s.fb_status == "Received"),
            "courier": x.courier_name if x else None, "tracking_no": x.tracking_no if x else None,
            "delivered": x.delivered_date.isoformat() if x and x.delivered_date else None,
            "follow_up_due": x.fu_due.isoformat() if x and x.fu_due and not x.fu_done_at else None,
            "next_action": {"text": e.na_text, "due": e.na_due.isoformat() if e.na_due else None, "owner": e.na_owner_name} if e.na_text and not e.na_done_at else None,
            "order_ref": e.order_ref, "created_by": e.created_by_name, "version": e.version}


def dd(e: DDEngagement, ctx: Ctx) -> dict:
    from app.models import Courier as C
    out = dd_row(e)
    x = e.dispatch
    out.update({"contact": e.contact, "purpose": e.purpose, "notes": e.notes, "order_details": e.order_details,
                "blacklist_override": e.blacklist_override, "customer_current": customer(e.customer, ctx),
                "sample_items": [line(s) for s in e.samples],
                "closed": {"at": _dt(e.closed_at), "by": e.closed_by_name, "outcome": e.close_outcome} if e.closed_at else None,
                "next_action_full": {"text": e.na_text, "due": e.na_due.isoformat() if e.na_due else None, "owner_id": str(e.na_owner_id) if e.na_owner_id else None,
                                     "owner": e.na_owner_name, "set_at": _dt(e.na_set_at), "set_by": e.na_set_by_name, "done_at": _dt(e.na_done_at),
                                     "done_by": e.na_done_by_name, "done_note": e.na_done_note} if e.na_text else None,
                "contacts": [{"at": _dt(c.at), "by": c.by_name, "type": c.type, "note": c.note} for c in e.contacts],
                "dispatch": None})
    if x:
        cour = ctx.db.get(C, x.courier_id)
        out["dispatch"] = {"courier_id": str(x.courier_id), "courier": x.courier_name, "tracking_no": x.tracking_no,
                           "tracking_url": tracking_url(cour, x.tracking_no), "address": x.address,
                           "dispatch_date": x.dispatch_date.isoformat(), "delivered_date": x.delivered_date.isoformat() if x.delivered_date else None,
                           "follow_up": {"due": x.fu_due.isoformat(), "days": x.fu_days, "done_at": _dt(x.fu_done_at), "by": x.fu_by_name,
                                         "outcome": x.fu_outcome} if x.fu_due else None,
                           "samples_locked": True}
    return out


def qty(d) -> str:
    return fmt_qty(d)
