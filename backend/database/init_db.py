"""Create all tables. Alternative to Alembic migrations for fresh databases."""
from __future__ import annotations

from backend.config import Settings, get_settings
from backend.database.models import Base
from backend.database.session import get_engine, init_engine


def init_db(settings: Settings | None = None) -> None:
    settings = settings or get_settings()
    engine = get_engine() if _engine_ready() else init_engine(settings)
    Base.metadata.create_all(bind=engine)


def _engine_ready() -> bool:
    from backend.database import session

    return session._engine is not None


if __name__ == "__main__":  # python -m backend.database.init_db
    init_db()
    print("Database tables created.")
