"""MySQL engine, connection pooling, and session lifecycle management."""

import logging
from contextlib import contextmanager
from typing import Generator, Optional

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import OperationalError, SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings, get_settings

logger = logging.getLogger(__name__)

_engine: Optional[Engine] = None
_SessionFactory: Optional[sessionmaker[Session]] = None


def create_mysql_engine(
    settings: Optional[Settings] = None,
    database_name: Optional[str] = None,
) -> Engine:
    """Create a pooled SQLAlchemy MySQL engine (never SQLite)."""
    cfg = settings or get_settings()
    url = cfg.get_database_url(database_name=database_name)
    if not url.drivername.startswith("mysql"):
        raise ValueError("LogWatch requires MySQL exclusively.")

    return create_engine(
        url,
        pool_pre_ping=True,
        pool_size=cfg.db_pool_size,
        max_overflow=cfg.db_max_overflow,
        pool_recycle=cfg.db_pool_recycle,
        echo=False,
        future=True,
    )


def configure_database(
    settings: Optional[Settings] = None,
    database_name: Optional[str] = None,
) -> Engine:
    """Initialize global engine and session factory."""
    global _engine, _SessionFactory
    if _engine is not None:
        _engine.dispose()

    _engine = create_mysql_engine(settings=settings, database_name=database_name)
    _SessionFactory = sessionmaker(
        bind=_engine,
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
    )
    return _engine


def get_engine() -> Engine:
    """Return the configured SQLAlchemy engine, initializing it if needed."""
    global _engine
    if _engine is None:
        return configure_database()
    return _engine


def get_session_factory() -> sessionmaker[Session]:
    """Return the configured SQLAlchemy session factory."""
    global _SessionFactory
    if _SessionFactory is None:
        configure_database()
    assert _SessionFactory is not None
    return _SessionFactory


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a scoped MySQL database session."""
    factory = get_session_factory()
    db = factory()
    try:
        yield db
    except SQLAlchemyError:
        db.rollback()
        raise
    finally:
        db.close()


@contextmanager
def db_session() -> Generator[Session, None, None]:
    """Context manager for transactional database work in background services."""
    factory = get_session_factory()
    db = factory()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def check_database_connection(engine: Optional[Engine] = None) -> bool:
    """Verify MySQL connectivity by executing a lightweight SELECT 1 query."""
    target_engine = engine or get_engine()
    try:
        with target_engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except OperationalError as exc:
        logger.error("MySQL connection check failed: %s", exc)
        return False
    except SQLAlchemyError as exc:
        logger.error("Database error during connection check: %s", exc)
        return False


def dispose_database() -> None:
    """Dispose the global engine connection pool cleanly on shutdown."""
    global _engine, _SessionFactory
    if _engine is not None:
        _engine.dispose()
        _engine = None
    _SessionFactory = None
