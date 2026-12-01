"""Small validation and normalisation rules shared by services (ported from the prototype)."""
import re
from decimal import Decimal, InvalidOperation

EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]{2,}$")


def norm_email(s: str | None) -> str:
    return (s or "").strip().lower()


def norm_mobile(s: str | None) -> str:
    d = re.sub(r"\D", "", s or "")
    if len(d) == 12 and d.startswith("91"):
        d = d[2:]
    if len(d) == 11 and d.startswith("0"):
        d = d[1:]
    if len(d) == 11 and d.startswith("1"):
        d = d[1:]
    return d


def norm_name(s: str | None) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


def valid_email(s: str | None) -> bool:
    return bool(EMAIL_RE.match((s or "").strip()))


def valid_mobile(s: str | None) -> bool:
    n = len(re.sub(r"\D", "", s or ""))
    return 10 <= n <= 13


def to_decimal(q) -> Decimal | None:
    if q is None or q == "" or isinstance(q, bool):
        return None
    try:
        return Decimal(str(q))
    except (InvalidOperation, ValueError):
        return None


def qty_error(t, q) -> str:
    """t has name, unit, step, max_qty."""
    d = to_decimal(q)
    if d is None or not d.is_finite():
        return "Enter a quantity."
    if d < t.step:
        return f"Minimum is {fmt_qty(t.step)} {t.unit}."
    if d > t.max_qty:
        return f"Maximum is {fmt_qty(t.max_qty)} {t.unit} per line for {t.name.lower()}s."
    if (d / t.step) % 1 != 0:
        return f"Use steps of {fmt_qty(t.step)} {t.unit}."
    return ""


def fmt_qty(d) -> str:
    d = Decimal(str(d))
    return str(d.quantize(Decimal(1))) if d == d.to_integral() else str(d.normalize())


def clean(s: str | None) -> str:
    return (s or "").strip()
