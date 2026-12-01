"""Database engine and session handling."""
from collections.abc import Iterator

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings

_engine = None
_SessionLocal: sessionmaker | None = None


def engine():
    global _engine, _SessionLocal
    if _engine is None:
        _engine = create_engine(get_settings().database_url, pool_pre_ping=True, future=True)
        _SessionLocal = sessionmaker(bind=_engine, autoflush=False, expire_on_commit=True)
    return _engine


def set_engine(url: str):
    """Point the app at another database (used by tests)."""
    global _engine, _SessionLocal
    if _engine is not None:
        _engine.dispose()
    _engine = create_engine(url, pool_pre_ping=True, future=True)
    _SessionLocal = sessionmaker(bind=_engine, autoflush=False, expire_on_commit=True)
    return _engine


def session() -> Session:
    engine()
    return _SessionLocal()


def get_db() -> Iterator[Session]:
    """One session per request; the request commits explicitly through the service layer."""
    db = session()
    try:
        yield db
    finally:
        db.close()
