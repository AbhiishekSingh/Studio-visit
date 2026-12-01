"""Sample types, samples (with photos) and couriers."""
import os
import re
import uuid
from decimal import Decimal

from sqlalchemy import func, or_, select

from app.core.config import get_settings
from app.core.errors import Invalid, NotFound
from app.models import Courier, Sample, SampleType
from app.services import audit
from app.services.context import Ctx
from app.services.rules import clean, fmt_qty, to_decimal

UNITS = ("pcs", "m", "yd", "kg", "set")
SEASONS = ("", "SS26", "AW26", "SS27", "AW27", "Core")


# ---------------- sample types ----------------
def list_types(ctx: Ctx) -> list[SampleType]:
    ctx.require("catalogue.view")
    return list(ctx.db.scalars(select(SampleType).order_by(SampleType.name)))


def save_type(ctx: Ctx, d: dict, type_id: uuid.UUID | None = None) -> SampleType:
    ctx.require("samples.edit")
    errs = []
    name = clean(d.get("name"))
    if not 2 <= len(name) <= 40:
        errs.append("Name must be 2–40 characters.")
    elif ctx.db.scalar(select(SampleType.id).where(func.lower(SampleType.name) == name.lower(), SampleType.id != type_id)):
        errs.append("A sample type with this name exists.")
    unit = d.get("unit")
    if unit not in UNITS:
        errs.append(f"Unit must be one of {', '.join(UNITS)}.")
    step, mx = to_decimal(d.get("step")), to_decimal(d.get("max_qty"))
    if step is None or not (Decimal(0) < step <= 10):
        errs.append("Step must be more than 0 and at most 10.")
    if mx is None or step is None or not (step <= mx <= 1000):
        errs.append("Maximum per line must be at least the step and at most 1,000.")
    if errs:
        raise Invalid(errs)
    new = {"name": name, "unit": unit, "step": step, "max_qty": mx}
    t = ctx.db.get(SampleType, type_id) if type_id else None
    if type_id and not t:
        raise NotFound("Sample type not found.")
    if t:
        before, after = audit.diff({"name": t.name, "unit": t.unit, "step": t.step, "max_qty": t.max_qty}, new)
        for k, v in new.items():
            setattr(t, k, v)
        t.updated_by_id = ctx.user_id
        audit.log(ctx, "Sample type", t.id, t.name, "Sample type updated", "", before, after, scope="admin")
    else:
        t = SampleType(**new, created_by_id=ctx.user_id, updated_by_id=ctx.user_id)
        ctx.db.add(t)
        ctx.db.flush()
        audit.log(ctx, "Sample type", t.id, t.name, "Sample type created", f"{fmt_qty(step)}–{fmt_qty(mx)} {unit}", scope="admin")
    ctx.db.commit()
    return t


def set_type_active(ctx: Ctx, type_id: uuid.UUID, active: bool) -> SampleType:
    ctx.require("samples.edit")
    t = ctx.db.get(SampleType, type_id)
    if not t:
        raise NotFound("Sample type not found.")
    t.active = active
    audit.log(ctx, "Sample type", t.id, t.name, "Sample type reactivated" if active else "Sample type deactivated", "", scope="admin")
    ctx.db.commit()
    return t


# ---------------- samples ----------------
def list_samples(ctx: Ctx, q: str = "", type_id: uuid.UUID | None = None, season: str = "", active: bool | None = True,
                 limit: int = 50, offset: int = 0) -> tuple[list[Sample], int]:
    ctx.require("catalogue.view")
    cond = []
    if q:
        like = f"%{q.strip()}%"
        cond.append(or_(Sample.code.ilike(like), Sample.name.ilike(like), Sample.collection.ilike(like),
                        Sample.composition.ilike(like), Sample.colour_name.ilike(like)))
    if type_id:
        cond.append(Sample.type_id == type_id)
    if season:
        cond.append(Sample.season == season)
    if active is not None:
        cond.append(Sample.active == active)
        if active:
            cond.append(Sample.type.has(SampleType.active))
    total = ctx.db.scalar(select(func.count()).select_from(Sample).where(*cond))
    rows = list(ctx.db.scalars(select(Sample).where(*cond).order_by(Sample.code).limit(min(limit, 200)).offset(offset)))
    return rows, total


def get_sample(ctx: Ctx, sample_id: uuid.UUID) -> Sample:
    ctx.require("catalogue.view")
    s = ctx.db.get(Sample, sample_id)
    if not s:
        raise NotFound("Sample not found.")
    return s


SAMPLE_FIELDS = ("code", "name", "type_id", "collection", "season", "composition", "gsm", "colour", "colour_name", "weave")


def save_sample(ctx: Ctx, d: dict, sample_id: uuid.UUID | None = None) -> Sample:
    ctx.require("samples.edit")
    errs = []
    code = clean(d.get("code")).upper()
    if not re.fullmatch(r"[A-Z0-9-]{3,20}", code):
        errs.append("Code must be 3–20 letters, digits or hyphens.")
    elif ctx.db.scalar(select(Sample.id).where(func.upper(Sample.code) == code, Sample.id != sample_id)):
        errs.append("Another sample already uses this code.")
    name = clean(d.get("name"))
    if not 3 <= len(name) <= 90:
        errs.append("Name must be 3–90 characters.")
    try:
        type_id = uuid.UUID(str(d.get("type_id")))
        if not ctx.db.get(SampleType, type_id):
            raise ValueError
    except (ValueError, TypeError):
        type_id = None
        errs.append("Select a sample type.")
    gsm = d.get("gsm")
    if gsm in ("", None):
        gsm = None
    else:
        try:
            gsm = int(gsm)
            if not 30 <= gsm <= 600:
                raise ValueError
        except (ValueError, TypeError):
            errs.append("GSM must be a whole number from 30 to 600.")
    colour = clean(d.get("colour")) or "#cccccc"
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", colour):
        errs.append("Pick a colour as #rrggbb.")
    season = d.get("season") or ""
    if season not in SEASONS:
        errs.append("Choose a valid season.")
    if errs:
        raise Invalid(errs)
    new = {"code": code, "name": name, "type_id": type_id, "collection": clean(d.get("collection"))[:60], "season": season,
           "composition": clean(d.get("composition"))[:120], "gsm": gsm, "colour": colour.lower(),
           "colour_name": clean(d.get("colour_name"))[:40], "weave": clean(d.get("weave"))[:30]}
    s = ctx.db.get(Sample, sample_id) if sample_id else None
    if sample_id and not s:
        raise NotFound("Sample not found.")
    if s:
        before, after = audit.diff({k: getattr(s, k) for k in SAMPLE_FIELDS}, new)
        for k, v in new.items():
            setattr(s, k, v)
        s.updated_by_id = ctx.user_id
        audit.log(ctx, "Sample", s.id, s.code, "Sample updated", "Issued lines keep their snapshot", before, after, scope="admin")
    else:
        s = Sample(**new, created_by_id=ctx.user_id, updated_by_id=ctx.user_id)
        ctx.db.add(s)
        ctx.db.flush()
        audit.log(ctx, "Sample", s.id, s.code, "Sample created", name, scope="admin")
    ctx.db.commit()
    ctx.db.refresh(s)
    return s


def set_sample_active(ctx: Ctx, sample_id: uuid.UUID, active: bool) -> Sample:
    ctx.require("samples.edit")
    s = get_sample(ctx, sample_id)
    s.active = active
    audit.log(ctx, "Sample", s.id, s.code, "Sample reactivated" if active else "Sample deactivated", "", scope="admin")
    ctx.db.commit()
    return s


_MAGIC = {b"\x89PNG\r\n\x1a\n": "png", b"\xff\xd8\xff": "jpg", b"RIFF": "webp"}


def save_photo(ctx: Ctx, sample_id: uuid.UUID, data: bytes) -> Sample:
    """Accepts PNG, JPEG or WebP, checked by content (not by file name)."""
    ctx.require("samples.edit")
    s = get_sample(ctx, sample_id)
    cfg = get_settings()
    if len(data) > cfg.max_photo_bytes:
        raise Invalid(f"The photo must be under {cfg.max_photo_bytes // 1_000_000} MB.")
    ext = next((e for m, e in _MAGIC.items() if data.startswith(m)), None)
    if ext == "webp" and data[8:12] != b"WEBP":
        ext = None
    if not ext:
        raise Invalid("The photo must be a PNG, JPEG or WebP image.")
    os.makedirs(os.path.join(cfg.media_dir, "samples"), exist_ok=True)
    rel = f"samples/{s.id}-{uuid.uuid4().hex[:8]}.{ext}"
    with open(os.path.join(cfg.media_dir, rel), "wb") as f:
        f.write(data)
    before = {"photo": s.image_path or "none"}
    s.image_path = rel  # old files are kept, never deleted
    s.updated_by_id = ctx.user_id
    audit.log(ctx, "Sample", s.id, s.code, "Sample photo changed", "", before, {"photo": rel}, scope="admin")
    ctx.db.commit()
    return s


# ---------------- couriers ----------------
def list_couriers(ctx: Ctx) -> list[Courier]:
    return list(ctx.db.scalars(select(Courier).order_by(Courier.name)))


def save_courier(ctx: Ctx, d: dict, courier_id: uuid.UUID | None = None) -> Courier:
    ctx.require("couriers.edit")
    name, url, errs = clean(d.get("name")), clean(d.get("url")), []
    if not 2 <= len(name) <= 40:
        errs.append("Courier name must be 2–40 characters.")
    elif ctx.db.scalar(select(Courier.id).where(func.lower(Courier.name) == name.lower(), Courier.id != courier_id)):
        errs.append("A courier with this name exists.")
    if url and not re.fullmatch(r"https://[^\s]+", url):
        errs.append("The tracking page must be an https:// address.")
    if errs:
        raise Invalid(errs)
    c = ctx.db.get(Courier, courier_id) if courier_id else None
    if courier_id and not c:
        raise NotFound("Courier not found.")
    if c:
        before, after = audit.diff({"name": c.name, "url": c.url}, {"name": name, "url": url})
        c.name, c.url, c.updated_by_id = name, url, ctx.user_id
        audit.log(ctx, "Courier", c.id, c.name, "Courier updated", "", before, after, scope="dd")
    else:
        c = Courier(name=name, url=url, created_by_id=ctx.user_id, updated_by_id=ctx.user_id)
        ctx.db.add(c)
        ctx.db.flush()
        audit.log(ctx, "Courier", c.id, c.name, "Courier created", url, scope="dd")
    ctx.db.commit()
    return c


def set_courier_active(ctx: Ctx, courier_id: uuid.UUID, active: bool) -> Courier:
    ctx.require("couriers.edit")
    c = ctx.db.get(Courier, courier_id)
    if not c:
        raise NotFound("Courier not found.")
    c.active = active
    audit.log(ctx, "Courier", c.id, c.name, "Courier reactivated" if active else "Courier deactivated", "", scope="dd")
    ctx.db.commit()
    return c


def tracking_url(c: Courier | None, tracking_no: str) -> str:
    from urllib.parse import quote
    if not c or not c.url:
        return ""
    return c.url.replace("{tracking}", quote(tracking_no or "", safe="")) if "{tracking}" in c.url else c.url
