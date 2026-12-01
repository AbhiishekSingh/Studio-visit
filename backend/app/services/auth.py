"""Sign-in, refresh-token rotation, idle timeout, lockout and password changes."""
import uuid
from datetime import timedelta

from sqlalchemy import select

from app.core import clock
from app.core.config import get_settings
from app.core.errors import Invalid, Unauthorized
from app.core.security import (create_access_token, decode_access_token, hash_password, new_opaque_token,
                               password_problems, token_hash, verify_password)
from app.models import AuthSession, User
from app.models.people import ROLE_NAMES
from app.services import audit
from app.services import settings as settings_svc
from app.services.context import Ctx
from app.services.rules import norm_email

GENERIC = "Email or password is incorrect."


def _issue(ctx: Ctx, user: User, ua: str | None) -> tuple[str, str, AuthSession]:
    s = get_settings()
    refresh = new_opaque_token()
    now = clock.now()
    sess = AuthSession(user_id=user.id, refresh_hash=token_hash(refresh), access_version=user.access_version,
                       last_used_at=now, expires_at=now + timedelta(hours=s.refresh_absolute_hours),
                       ip=ctx.ip, user_agent=(ua or "")[:300])
    ctx.db.add(sess)
    ctx.db.flush()
    access, _ = create_access_token(user.id, user.role, sess.id)
    return access, refresh, sess


def login(ctx: Ctx, email: str, password: str, ua: str | None = None) -> dict:
    s = get_settings()
    user = ctx.db.scalar(select(User).where(User.email_norm == norm_email(email)))
    now = clock.now()
    if user and user.locked_until and user.locked_until > now:
        verify_password(password, None)
        raise Unauthorized("Too many failed attempts. Try again later or ask an administrator to unlock the account.", "locked")
    ok = verify_password(password, user.password_hash if user else None)
    if not user or not ok or not user.active:
        if user:
            user.failed_logins += 1
            if user.failed_logins >= s.login_max_failures:
                user.locked_until = now + timedelta(minutes=s.login_lock_minutes)
                user.failed_logins = 0
            c2 = Ctx(ctx.db, user=None, actor_label=user.name, ip=ctx.ip, request_id=ctx.request_id)
            audit.log(c2, "User", user.id, user.name, "Sign-in failed",
                      "Account inactive" if ok and not user.active else ("Account locked" if user.locked_until and user.locked_until > now else "Wrong password"), scope="auth")
            ctx.db.commit()
        raise Unauthorized(GENERIC, "bad_credentials")
    user.failed_logins = 0
    user.locked_until = None
    user.last_login_at = now
    access, refresh, sess = _issue(ctx, user, ua)
    ctx.user = user
    audit.log(ctx, "User", user.id, user.name, "Signed in", ROLE_NAMES[user.role], scope="auth")
    ctx.db.commit()
    return {"access_token": access, "refresh_token": refresh, "must_change_password": user.must_change_password}


def refresh(ctx: Ctx, refresh_token: str | None, ua: str | None = None) -> dict:
    if not refresh_token:
        raise Unauthorized("Sign in again.", "no_session")
    h = token_hash(refresh_token)
    now = clock.now()
    sess = ctx.db.scalar(select(AuthSession).where(AuthSession.refresh_hash == h).with_for_update())
    if not sess:
        # A rotated-out token being reused means it was stolen or replayed: end that session.
        old = ctx.db.scalar(select(AuthSession).where(AuthSession.previous_hash == h))
        if old and not old.ended_at:
            old.ended_at, old.end_reason = now, "refresh_reuse"
            ctx.db.commit()
        raise Unauthorized("Sign in again.", "no_session")
    user = ctx.db.get(User, sess.user_id)
    idle = settings_svc.get(ctx.db, "session_minutes")
    reason = None
    if sess.ended_at:
        reason = "signed_out"
    elif now > sess.expires_at:
        reason = "expired"
    elif now - sess.last_used_at > timedelta(minutes=idle):
        reason = "idle"
    elif not user or not user.active:
        reason = "deactivated"
    elif user.access_version != sess.access_version:
        reason = "access_changed"
    if reason:
        if not sess.ended_at:
            sess.ended_at, sess.end_reason = now, reason
            ctx.db.commit()
        msg = {"idle": "Your session ended after a period of inactivity. Sign in again.",
               "deactivated": "Your account was deactivated by an administrator.",
               "access_changed": "Your access was changed by an administrator. Sign in again."}.get(reason, "Sign in again.")
        raise Unauthorized(msg, reason)
    new = new_opaque_token()
    sess.previous_hash, sess.refresh_hash, sess.last_used_at = h, token_hash(new), now
    access, _ = create_access_token(user.id, user.role, sess.id)
    ctx.db.commit()
    return {"access_token": access, "refresh_token": new, "must_change_password": user.must_change_password}


def logout(ctx: Ctx, refresh_token: str | None) -> None:
    if not refresh_token:
        return
    sess = ctx.db.scalar(select(AuthSession).where(AuthSession.refresh_hash == token_hash(refresh_token)))
    if sess and not sess.ended_at:
        sess.ended_at, sess.end_reason = clock.now(), "signed_out"
        user = ctx.db.get(User, sess.user_id)
        ctx.user = user
        audit.log(ctx, "User", user.id, user.name, "Signed out", "", scope="auth")
        ctx.db.commit()


def user_from_access_token(ctx: Ctx, token: str) -> User:
    try:
        claims = decode_access_token(token)
    except Exception:
        raise Unauthorized("Your session has expired. Sign in again.", "token_invalid")
    user = ctx.db.get(User, uuid.UUID(claims["sub"]))
    sess = ctx.db.get(AuthSession, uuid.UUID(claims["sid"]))
    # Checked on every request, so deactivation and access changes apply at once.
    if not user or not user.active or not sess or sess.ended_at or sess.access_version != user.access_version:
        raise Unauthorized("Sign in again.", "session_ended")
    return user


def change_password(ctx: Ctx, current: str, new: str) -> None:
    user = ctx.user
    if not verify_password(current, user.password_hash):
        raise Invalid("Your current password is incorrect.")
    errs = password_problems(new)
    if current == new:
        errs.append("Choose a password different from the current one.")
    if errs:
        raise Invalid(errs)
    user.password_hash = hash_password(new)
    user.must_change_password = False
    # Other sign-ins of this user end; the current one continues.
    for other in ctx.db.scalars(select(AuthSession).where(AuthSession.user_id == user.id, AuthSession.ended_at.is_(None),
                                                         AuthSession.id != ctx.session_id)):
        other.ended_at, other.end_reason = clock.now(), "password_changed"
    audit.log(ctx, "User", user.id, user.name, "Password changed", "Other sessions signed out", scope="auth")
    ctx.db.commit()
