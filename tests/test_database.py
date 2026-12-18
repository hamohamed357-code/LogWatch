"""Integration tests for MySQL connectivity, relationships, persistence, and error handling."""

import pytest

from app.core.config import Settings
from app.database.database import check_database_connection
from app.database.init_db import DatabaseInitializationError, initialize_database
from app.database.models import Alert, Anomaly, ErrorPattern, LogEntry, MonitoredFile
from app.services.log_processor import process_log_lines


@pytest.mark.mysql
def test_mysql_engine_and_relationships(db_session_clean, mysql_test_engine):
    assert mysql_test_engine.url.drivername.startswith("mysql")
    assert check_database_connection(mysql_test_engine) is True

    mf = MonitoredFile(
        file_path="D:/tmp/db_rel.log",
        file_name="db_rel.log",
        is_active=True,
        last_read_position=0,
    )
    db_session_clean.add(mf)
    db_session_clean.commit()

    process_log_lines(
        db_session_clean,
        mf,
        [(0, "2026-12-18 16:00:00 CRITICAL Kernel panic in module x\n")],
        new_position=52,
    )
    db_session_clean.commit()

    assert db_session_clean.query(LogEntry).filter(LogEntry.monitored_file_id == mf.id).count() == 1
    assert db_session_clean.query(ErrorPattern).filter(ErrorPattern.monitored_file_id == mf.id).count() == 1
    assert db_session_clean.query(Anomaly).filter(Anomaly.monitored_file_id == mf.id).count() == 1
    assert db_session_clean.query(Alert).filter(Alert.monitored_file_id == mf.id).count() == 1

    # Cascade delete on MonitoredFile cleans child rows cleanly
    db_session_clean.delete(mf)
    db_session_clean.commit()
    assert db_session_clean.query(LogEntry).count() == 0
    assert db_session_clean.query(ErrorPattern).count() == 0
    assert db_session_clean.query(Anomaly).count() == 0
    assert db_session_clean.query(Alert).count() == 0


def test_database_connection_error_handling():
    bad_settings = Settings(
        DB_HOST="127.0.0.1",
        DB_PORT=39999,  # unreachable port
        DB_NAME="logwatch_test_db",
        DB_USER="invalid_user",
        DB_PASSWORD="invalid_password",
    )
    with pytest.raises(DatabaseInitializationError) as exc_info:
        initialize_database(settings=bad_settings, database_name="logwatch_test_db", seed=False)
    assert "MySQL" in str(exc_info.value)
