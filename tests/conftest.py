"""Pytest fixtures enforcing exclusive MySQL testing against logwatch_test_db."""

from typing import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.database.database import configure_database, dispose_database, get_session_factory
from app.database.init_db import (
    DatabaseInitializationError,
    initialize_database,
    seed_defaults,
)
from app.database.models import (
    Alert,
    Anomaly,
    AppSetting,
    ErrorPattern,
    LogEntry,
    MonitoredFile,
    MonitoringRule,
)
from app.main import create_app


@pytest.fixture(scope="session")
def mysql_test_engine():
    """Initialize logwatch_test_db in MySQL once per test session (never logwatch_db)."""
    settings = get_settings()
    test_db_name = settings.db_test_name

    if test_db_name == settings.db_name:
        pytest.fail(
            f"Safety abort: DB_TEST_NAME ('{test_db_name}') must not match DB_NAME ('{settings.db_name}')."
        )

    try:
        engine = initialize_database(settings=settings, database_name=test_db_name, seed=True)
    except DatabaseInitializationError as exc:
        pytest.skip(f"MySQL test database unavailable ({test_db_name}): {exc}")
        return

    assert engine.url.drivername.startswith("mysql"), "Tests must use MySQL exclusively."
    yield engine
    dispose_database()


@pytest.fixture()
def db_session_clean(mysql_test_engine) -> Generator[Session, None, None]:
    """Provide a clean MySQL session in logwatch_test_db with isolated test data."""
    settings = get_settings()
    engine = configure_database(settings=settings, database_name=settings.db_test_name)
    factory = get_session_factory()
    db = factory()

    def _clean_tables() -> None:
        db.query(Alert).delete()
        db.query(Anomaly).delete()
        db.query(ErrorPattern).delete()
        db.query(LogEntry).delete()
        db.query(MonitoredFile).delete()
        db.query(MonitoringRule).delete()
        db.query(AppSetting).delete()
        db.commit()

    _clean_tables()
    seed_defaults(engine)

    try:
        yield db
    finally:
        db.rollback()
        _clean_tables()
        db.close()


@pytest.fixture()
def api_client(db_session_clean) -> Generator[TestClient, None, None]:
    """Provide a FastAPI TestClient wired strictly to logwatch_test_db."""
    settings = get_settings()
    app = create_app(database_name=settings.db_test_name, start_monitor=False)
    with TestClient(app) as client:
        yield client
