"""Integration tests for error detection and recurring error pattern grouping."""

import pytest

from app.database.models import ErrorPattern, MonitoredFile
from app.services.log_processor import process_log_lines


@pytest.mark.mysql
def test_recurring_error_grouping_and_separation(db_session_clean):
    mf = MonitoredFile(
        file_path="D:/tmp/err_test.log",
        file_name="err_test.log",
        is_active=True,
        last_read_position=0,
    )
    db_session_clean.add(mf)
    db_session_clean.commit()

    lines = [
        (0, "2026-12-18 11:00:00 ERROR Database connection failed: timeout on node 1\n"),
        (100, "2026-12-18 11:00:10 [ERROR] Database connection failed: timeout on node 2\n"),
        (200, "2026-12-18 11:00:20 ERROR Database connection failed: timeout on node 3\n"),
        (300, "2026-12-18 11:00:30 CRITICAL Out of memory exception in worker 4\n"),
        (400, "2026-12-18 11:00:40 INFO Health check passed\n"),
    ]
    res = process_log_lines(db_session_clean, mf, lines, new_position=500)
    db_session_clean.commit()

    assert res["inserted"] == 5
    patterns = (
        db_session_clean.query(ErrorPattern)
        .order_by(ErrorPattern.occurrence_count.desc())
        .all()
    )
    assert len(patterns) == 2

    db_pattern = patterns[0]
    assert db_pattern.occurrence_count == 3
    assert db_pattern.severity == "ERROR"
    assert db_pattern.first_seen.strftime("%H:%M:%S") == "11:00:00"
    assert db_pattern.last_seen.strftime("%H:%M:%S") == "11:00:20"

    oom_pattern = patterns[1]
    assert oom_pattern.occurrence_count == 1
    assert oom_pattern.severity == "CRITICAL"
