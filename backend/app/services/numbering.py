from sqlalchemy import text
from sqlalchemy.orm import Session


def next_value(db: Session, name: str) -> int:
    """Atomic, gap-free within a committed transaction: concurrent callers queue on the counter row."""
    return db.execute(text(
        "INSERT INTO counters (name, value) VALUES (:n, 1) "
        "ON CONFLICT (name) DO UPDATE SET value = counters.value + 1 RETURNING value"), {"n": name}).scalar_one()
