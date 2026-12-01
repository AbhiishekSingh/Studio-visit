"""Audit trail: every view, add, edit and delete-equivalent is recorded with who and when (Q1SSL standard)."""
import ipaddress
import json
import uuid
from datetime import timedelta
from decimal import Decimal

from sqlalchemy import select

from app.core import clock
from app.models import AuditLog
from app.services.context import Ctx


def _plain(v):
    if v is None:
        return None
    return json.loads(json.dumps(v, default=lambda o: float(o) if isinstance(o, Decimal) else str(o)))


def _ip(v):
    try:
        return str(ipaddress.ip_address(v)) if v else None
    except ValueError:
        return None


def log(ctx: Ctx, entity: str, entity_id, ref: str, action: str, detail: str = "", before: dict | None = None,
        after: dict | None = None, scope: str = "studio", studio_id: uuid.UUID | None = None,
        customer_id: uuid.UUID | None = None) -> None:
    ctx.db.add(AuditLog(
        at=clock.now(), user_id=ctx.user_id, actor=ctx.name, entity=entity, entity_id=str(entity_id), ref=ref or "",
        action=action, detail=detail or "", before=_plain(before), after=_plain(after), scope=scope,
        studio_id=studio_id, customer_id=customer_id, ip=_ip(ctx.ip), request_id=ctx.request_id))


def log_view(ctx: Ctx, entity: str, entity_id, ref: str, scope: str = "studio", studio_id=None, customer_id=None) -> None:
    """Record a view, at most once per user and record per minute."""
    from app.services import settings as settings_svc
    if not ctx.user or not settings_svc.get(ctx.db, "log_views"):
        return
    recent = ctx.db.scalar(select(AuditLog.id).where(
        AuditLog.user_id == ctx.user_id, AuditLog.entity == entity, AuditLog.entity_id == str(entity_id),
        AuditLog.action == "Viewed", AuditLog.at > clock.now() - timedelta(minutes=1)).limit(1))
    if recent is None:
        log(ctx, entity, entity_id, ref, "Viewed", scope=scope, studio_id=studio_id, customer_id=customer_id)
        ctx.db.commit()


def diff(old: dict, new: dict) -> tuple[dict, dict]:
    """Only the fields that changed, for before/after columns."""
    keys = [k for k in new if old.get(k) != new.get(k)]
    return {k: old.get(k) for k in keys}, {k: new.get(k) for k in keys}
