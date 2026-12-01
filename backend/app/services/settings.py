"""Business settings an Admin can change (CR section 9 asks for these to be confirmed and frozen)."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import Invalid
from app.models import Setting
from app.services import audit
from app.services.context import Ctx

DEFAULTS = {
    "link_days": 30,                # feedback link validity (BR-02)
    "reminder_days": [3, 7, 14],    # days after issue (BR-03)
    "session_minutes": 30,          # idle sign-out (BR-12)
    "max_back_days": 30,            # visit back-dating limit (BR-12)
    "require_override_reason": False,  # BR-01
    "auto_retry_max": 3,            # email attempts (BR-12)
    "log_views": True,
    "dd_follow_up_days": 7,         # BR-14
}


def get_all(db: Session) -> dict:
    vals = dict(DEFAULTS)
    for s in db.scalars(select(Setting)):
        vals[s.key] = s.value
    return vals


def get(db: Session, key: str):
    s = db.get(Setting, key)
    return s.value if s else DEFAULTS[key]


def validate(d: dict) -> tuple[dict, list[str]]:
    errs: list[str] = []
    out = {}

    def as_int(k, lo, hi, msg):
        raw = d.get(k)
        try:
            if isinstance(raw, bool) or raw is None:
                raise ValueError
            v = int(str(raw).strip())
            if str(v) != str(raw).strip() or not lo <= v <= hi:
                raise ValueError
            out[k] = v
        except (ValueError, TypeError):
            errs.append(msg)

    as_int("link_days", 1, 90, "Link validity must be 1–90 days.")
    as_int("session_minutes", 1, 240, "Session timeout must be 1–240 minutes.")
    as_int("max_back_days", 0, 365, "Back-dating limit must be 0–365 days.")
    as_int("auto_retry_max", 1, 5, "Automatic attempts must be 1–5.")
    as_int("dd_follow_up_days", 1, 60, "D&D follow-up must be 1–60 days after delivery.")
    rem = d.get("reminder_days")
    if isinstance(rem, str):
        rem = [x.strip() for x in rem.split(",") if x.strip()]
    try:
        rem = [int(x) for x in (rem or [])]
    except (ValueError, TypeError):
        rem = None
    if not rem or any(n < 1 for n in rem):
        errs.append("Reminder days must be whole numbers of 1 or more.")
    elif any(b <= a for a, b in zip(rem, rem[1:])):
        errs.append("List reminder days in increasing order without repeats.")
    elif "link_days" in out and rem[-1] >= out["link_days"]:
        errs.append("The last reminder must fall before the link expires.")
    else:
        out["reminder_days"] = rem
    out["require_override_reason"] = bool(d.get("require_override_reason"))
    out["log_views"] = bool(d.get("log_views", True))
    return out, errs


def save(ctx: Ctx, d: dict) -> dict:
    ctx.require("settings.edit")
    new, errs = validate(d)
    if errs:
        raise Invalid(errs)
    old = get_all(ctx.db)
    for k, v in new.items():
        row = ctx.db.get(Setting, k)
        if row:
            row.value = v
            row.updated_by_id = ctx.user_id
        else:
            ctx.db.add(Setting(key=k, value=v, updated_by_id=ctx.user_id))
    before, after = audit.diff(old, {**old, **new})
    audit.log(ctx, "Settings", "settings", "", "Settings changed",
              "Link validity and reminder days apply to issues and links created from now on", before, after, scope="admin")
    ctx.db.commit()
    return get_all(ctx.db)
