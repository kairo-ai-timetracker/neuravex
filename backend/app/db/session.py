"""Database engine/session setup."""
from __future__ import annotations

import os
from contextlib import contextmanager
from pathlib import Path

import numpy as np
from dotenv import load_dotenv
from psycopg2.extensions import AsIs, register_adapter
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from backend.app.models.models import Base

# Load .env directly here too — this module is sometimes imported on its
# own (e.g. `python -c "from backend.app.db.session import init_db; init_db()"`)
# without going through backend/app/core/config.py first, so relying on
# that module's load_dotenv() call alone isn't enough. load_dotenv() is
# safe to call more than once per process.
load_dotenv(dotenv_path=Path(__file__).resolve().parents[3] / ".env")

# psycopg2 doesn't know numpy numbers and wrote them as text like
# "np.float64(3.67)", so the whole tick's commit failed. Numbers from the
# trading engine often come out of numpy; store them as plain numbers.
for _type in (np.float64, np.float32, np.int64, np.int32):
    register_adapter(_type, lambda value: AsIs(repr(value.item())))
register_adapter(np.bool_, lambda value: AsIs("TRUE" if value else "FALSE"))


def _database_url() -> str:
    user = os.getenv("POSTGRES_USER", "neuravex")
    password = os.getenv("POSTGRES_PASSWORD", "change-me")
    host = os.getenv("POSTGRES_HOST", "localhost")
    port = os.getenv("POSTGRES_PORT", "5432")
    db = os.getenv("POSTGRES_DB", "neuravex")
    return f"postgresql+psycopg2://{user}:{password}@{host}:{port}/{db}"


_engine = None
_SessionLocal = None


def _get_engine():
    global _engine
    if _engine is None:
        _engine = create_engine(_database_url(), pool_pre_ping=True)
    return _engine


def _get_session_factory():
    global _SessionLocal
    if _SessionLocal is None:
        _SessionLocal = sessionmaker(bind=_get_engine(), autoflush=False, autocommit=False)
    return _SessionLocal


def init_db() -> None:
    Base.metadata.create_all(bind=_get_engine())


_learning_tables_ready = False


def ensure_learning_tables() -> None:
    """Creates the nightly learning's tables if they don't exist yet (only
    those: init_db() isn't run against production)."""
    global _learning_tables_ready
    if not _learning_tables_ready:
        from backend.app.models.models import LearnedSettings, LearningEvent
        for model in (LearnedSettings, LearningEvent):
            model.__table__.create(bind=_get_engine(), checkfirst=True)
        _learning_tables_ready = True


def get_db():
    session = _get_session_factory()()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


@contextmanager
def get_session():
    session = _get_session_factory()()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
