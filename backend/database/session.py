"""Engine + session management. Works with PostgreSQL and SQLite."""
from __future__ import annotations

from collections.abc import Generator
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from backend.config import Settings, get_settings
from backend.database.models import Base

_engine: Engine | None = None
_SessionLocal: sessionmaker[Session] | None = None


def _connect_args(url: str) -> dict:
    if url.startswith("sqlite"):
        return {"check_same_thread": False}
    return {}


def init_engine(settings: Settings | None = None) -> Engine:
    """Create the global engine. SQLite parent dirs are created automatically."""
    global _engine, _SessionLocal
    settings = settings or get_settings()
    url = settings.database_url

    if url.startswith("sqlite"):
        # sqlite:///relative/path.db or sqlite:////abs/path.db
        raw = url.split("sqlite:///", 1)[-1]
        if raw and raw != ":memory:":
            db_path = Path(raw)
            if not db_path.is_absolute():
                db_path = settings.resolve(raw)
            db_path.parent.mkdir(parents=True, exist_ok=True)

    _engine = create_engine(url, connect_args=_connect_args(url), future=True, pool_pre_ping=True)
    _SessionLocal = sessionmaker(bind=_engine, autoflush=False, autocommit=False, expire_on_commit=False)
    return _engine


def get_engine() -> Engine:
    if _engine is None:
        init_engine()
    assert _engine is not None
    return _engine


def get_session_factory() -> sessionmaker[Session]:
    if _SessionLocal is None:
        init_engine()
    assert _SessionLocal is not None
    return _SessionLocal


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency."""
    db = get_session_factory()()
    try:
        yield db
    finally:
        db.close()


def make_session(settings: Settings | None = None) -> Session:
    """Standalone session (scripts / tests); caller closes it."""
    if _SessionLocal is None:
        init_engine(settings)
    return get_session_factory()()
