"""Single source of 'now'. Tests can shift the clock; production code never calls datetime.now() directly."""
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

_offset = timedelta(0)


def now() -> datetime:
    return datetime.now(timezone.utc) + _offset


def shift(days: float = 0, reset: bool = False) -> None:
    global _offset
    _offset = timedelta(0) if reset else _offset + timedelta(days=days)


def local_date(tz: str, at: datetime | None = None) -> date:
    """Calendar date in a studio's time zone (New York and India differ by up to 10.5 hours)."""
    return (at or now()).astimezone(ZoneInfo(tz)).date()
