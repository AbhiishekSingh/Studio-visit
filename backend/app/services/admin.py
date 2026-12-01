"""Studios, users and studio mapping (Super Admin)."""
import re
import uuid
from zoneinfo import available_timezones

from sqlalchemy import func, select

from app.core.errors import Invalid, NotFound
from app.core.security import hash_password, new_opaque_token
from app.models import Studio, User, Visit
from app.models.people import ROLE_NAMES, ROLES
from app.services import audit
from app.services.context import Ctx
from app.services.rules import clean, norm_email, valid_email

_TZ = available_timezones()


# ---------------- studios ----------------
def list_studios(ctx: Ctx, include_inactive: bool = True) -> list[Studio]:
    q = select(Studio).order_by(Studio.code)
    if not include_inactive:
        q = q.where(Studio.active)
    return list(ctx.db.scalars(q))


def save_studio(ctx: Ctx, d: dict, studio_id: uuid.UUID | None = None) -> Studio:
    ctx.require("studios.edit")
    errs = []
    code = clean(d.get("code")).upper()
    st = ctx.db.get(Studio, studio_id) if studio_id else None
    if studio_id and not st:
        raise NotFound("Studio not found.")
    if not st:
        if not re.fullmatch(r"[A-Z]{2,4}", code):
            errs.append("Code must be 2–4 letters.")
        elif ctx.db.scalar(select(Studio.id).where(Studio.code == code)):
            errs.append("Another studio uses this code.")
    name, city, tz = clean(d.get("name")), clean(d.get("city")), clean(d.get("timezone")) or "Asia/Kolkata"
    if len(name) < 3 or len(name) > 80:
        errs.append("Enter the studio name (3–80 characters).")
    if not city:
        errs.append("Enter the city.")
    if tz not in _TZ:
        errs.append("Choose a valid time zone, for example Asia/Kolkata or America/New_York.")
    if errs:
        raise Invalid(errs)
    new = {"name": name, "city": city, "timezone": tz}
    if st:
        before, after = audit.diff({"name": st.name, "city": st.city, "timezone": st.timezone}, new)
        for k, v in new.items():
            setattr(st, k, v)
        st.updated_by_id = ctx.user_id
        audit.log(ctx, "Studio", st.id, st.name, "Studio updated", "Past visits and issue notes keep the name they were issued under",
                  before, after, scope="admin")
    else:
        st = Studio(code=code, **new, created_by_id=ctx.user_id, updated_by_id=ctx.user_id)
        ctx.db.add(st)
        ctx.db.flush()
        audit.log(ctx, "Studio", st.id, st.name, "Studio created", f"{code}, {city}", scope="admin")
    ctx.db.commit()
    return st


def set_studio_active(ctx: Ctx, studio_id: uuid.UUID, active: bool) -> Studio:
    ctx.require("studios.edit")
    st = ctx.db.get(Studio, studio_id) or _nf("Studio")
    if not active:
        drafts = ctx.db.scalar(select(func.count()).where(Visit.studio_id == st.id, Visit.status == "Draft"))
        if drafts:
            raise Invalid(f"{st.name} has {drafts} open draft(s). Issue or cancel them before deactivating the studio.")
    st.active = active
    audit.log(ctx, "Studio", st.id, st.name, "Studio reactivated" if active else "Studio deactivated", "", scope="admin")
    ctx.db.commit()
    return st


# ---------------- users ----------------
def list_users(ctx: Ctx) -> list[User]:
    ctx.require("users.view")
    return list(ctx.db.scalars(select(User).order_by(User.name)))


def _validate_user(ctx: Ctx, d: dict, user: User | None) -> tuple[dict, list[Studio]]:
    errs = []
    name, email, role = clean(d.get("name")), clean(d.get("email")), d.get("role")
    if len(name) < 2:
        errs.append("Enter the user name.")
    if not valid_email(email):
        errs.append("Enter a valid email address.")
    elif ctx.db.scalar(select(User.id).where(User.email_norm == norm_email(email), User.id != (user.id if user else None))):
        errs.append("Another user has this email.")
    if role not in ROLES:
        errs.append("Select a role.")
    studios: list[Studio] = []
    if role == "SM":
        ids = [uuid.UUID(str(x)) for x in (d.get("studio_ids") or [])]
        studios = list(ctx.db.scalars(select(Studio).where(Studio.id.in_(ids)))) if ids else []
        if not studios:
            errs.append("A Studio Manager must be assigned at least one studio.")
        elif len(studios) != len(set(ids)):
            errs.append("One of the selected studios does not exist.")
    if user and user.id == ctx.user_id and role != "SA":
        errs.append("You cannot remove your own Super Admin role.")
    if errs:
        raise Invalid(errs)
    return {"name": name, "email": email, "role": role}, studios


def _summary(u: User) -> dict:
    return {"name": u.name, "email": u.email, "role": ROLE_NAMES.get(u.role, u.role),
            "studios": ", ".join(s.code for s in u.studios) or ("All" if u.role in ("SA", "STA") else "None")}


def create_user(ctx: Ctx, d: dict) -> tuple[User, str]:
    """Returns the user and a one-time temporary password to hand over securely."""
    ctx.require("users.edit")
    vals, studios = _validate_user(ctx, d, None)
    temp = new_opaque_token()[:16] + "A1"
    u = User(**vals, email_norm=norm_email(vals["email"]), password_hash=hash_password(temp), must_change_password=True,
             created_by_id=ctx.user_id, updated_by_id=ctx.user_id)
    u.studios = studios
    ctx.db.add(u)
    ctx.db.flush()
    audit.log(ctx, "User", u.id, u.name, "User created", f"{ROLE_NAMES[u.role]}; {_summary(u)['studios']}", scope="admin")
    ctx.db.commit()
    return u, temp


def update_user(ctx: Ctx, user_id: uuid.UUID, d: dict) -> User:
    ctx.require("users.edit")
    u = ctx.db.get(User, user_id) or _nf("User")
    old = _summary(u)
    vals, studios = _validate_user(ctx, d, u)
    access_changed = vals["role"] != u.role or {s.id for s in studios} != set(u.studio_ids)
    u.name, u.email, u.email_norm, u.role = vals["name"], vals["email"], norm_email(vals["email"]), vals["role"]
    u.studios = studios
    u.updated_by_id = ctx.user_id
    if access_changed:
        u.access_version += 1  # signs the user out everywhere; they sign in again with the new access
    before, after = audit.diff(old, _summary(u))
    audit.log(ctx, "User", u.id, u.name, "User and studio mapping updated",
              "Access changes apply immediately" if access_changed else "", before, after, scope="admin")
    ctx.db.commit()
    return u


def set_user_active(ctx: Ctx, user_id: uuid.UUID, active: bool) -> User:
    ctx.require("users.edit")
    u = ctx.db.get(User, user_id) or _nf("User")
    if u.id == ctx.user_id and not active:
        raise Invalid("You cannot deactivate your own account.")
    u.active = active
    u.access_version += 1
    audit.log(ctx, "User", u.id, u.name, "User reactivated" if active else "User deactivated", "", scope="admin")
    ctx.db.commit()
    return u


def reset_password(ctx: Ctx, user_id: uuid.UUID) -> str:
    ctx.require("users.edit")
    u = ctx.db.get(User, user_id) or _nf("User")
    temp = new_opaque_token()[:16] + "A1"
    u.password_hash = hash_password(temp)
    u.must_change_password = True
    u.failed_logins, u.locked_until = 0, None
    u.access_version += 1
    audit.log(ctx, "User", u.id, u.name, "Password reset by administrator", "User must choose a new password", scope="admin")
    ctx.db.commit()
    return temp


def _nf(what: str):
    raise NotFound(f"{what} not found.")
