import uuid

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.errors import Denied, Unauthorized
from app.core.security import decode_access_token
from app.services import auth as auth_svc
from app.services.context import Ctx


def client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


def public_ctx(request: Request, db: Session = Depends(get_db)) -> Ctx:
    return Ctx(db, ip=client_ip(request), request_id=getattr(request.state, "request_id", None))


def ctx(request: Request, db: Session = Depends(get_db)) -> Ctx:
    """Authenticated context. Access token in the Authorization header (Bearer)."""
    h = request.headers.get("authorization", "")
    if not h.lower().startswith("bearer "):
        raise Unauthorized("Sign in to continue.", "no_token")
    token = h[7:].strip()
    c = Ctx(db, ip=client_ip(request), request_id=getattr(request.state, "request_id", None))
    c.user = auth_svc.user_from_access_token(c, token)
    try:
        c.session_id = uuid.UUID(decode_access_token(token)["sid"])
    except Exception:  # pragma: no cover - already validated above
        pass
    return c


def ready_ctx(c: Ctx = Depends(ctx)) -> Ctx:
    """Like ctx, but refuses work until a temporary password has been changed."""
    if c.user.must_change_password:
        raise Denied("Choose a new password before continuing.", "must_change_password")
    return c
