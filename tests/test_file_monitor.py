"""Integration tests for FileMonitorService (tailing, rotation, missing/empty files, dedup)."""

import pytest

from app.database.models import LogEntry, MonitoredFile
from app.services.file_monitor import FileMonitorService


@pytest.mark.mysql
def test_file_monitor_new_entries_and_duplicate_prevention(db_session_clean, tmp_path):
    log_file = tmp_path / "app.log"
    log_file.write_text(
        "2026-12-18 10:00:00 INFO Startup\n"
        "2026-12-18 10:00:05 ERROR Connection refused\n",
        encoding="utf-8",
    )

    mf = MonitoredFile(
        file_path=str(log_file.resolve()),
        file_name=log_file.name,
        is_active=True,
        last_read_position=0,
    )
    db_session_clean.add(mf)
    db_session_clean.commit()

    monitor = FileMonitorService()
    inserted_first = monitor.process_single_file(db_session_clean, mf)
    db_session_clean.commit()
    assert inserted_first == 2
    assert mf.last_read_position == log_file.stat().st_size

    # Re-scanning with no changes must not duplicate entries
    inserted_second = monitor.process_single_file(db_session_clean, mf)
    db_session_clean.commit()
    assert inserted_second == 0
    assert db_session_clean.query(LogEntry).count() == 2

    # Appending new line detects only the newly added line
    with log_file.open("a", encoding="utf-8") as fh:
        fh.write("2026-12-18 10:00:10 WARNING Latency high\n")

    inserted_third = monitor.process_single_file(db_session_clean, mf)
    db_session_clean.commit()
    assert inserted_third == 1
    assert db_session_clean.query(LogEntry).count() == 3


@pytest.mark.mysql
def test_file_monitor_handles_rotation_and_truncation(db_session_clean, tmp_path):
    log_file = tmp_path / "rotating.log"
    initial_content = (
        "2026-12-18 08:00:00 INFO Initial rotated batch line 1 with padding text\n"
        "2026-12-18 08:00:01 INFO Initial rotated batch line 2 with padding text\n"
        "2026-12-18 08:00:02 INFO Initial rotated batch line 3 with padding text\n"
    )
    log_file.write_text(initial_content, encoding="utf-8")

    mf = MonitoredFile(
        file_path=str(log_file.resolve()),
        file_name=log_file.name,
        is_active=True,
        last_read_position=0,
    )
    db_session_clean.add(mf)
    db_session_clean.commit()

    monitor = FileMonitorService()
    assert monitor.process_single_file(db_session_clean, mf) == 3
    db_session_clean.commit()

    # Simulate rotation with smaller file and different content
    log_file.write_text("2026-12-18 09:00:00 ERROR Post-rotation failure\n", encoding="utf-8")
    inserted_after_rotation = monitor.process_single_file(db_session_clean, mf)
    db_session_clean.commit()
    assert inserted_after_rotation == 1
    assert db_session_clean.query(LogEntry).count() == 4


@pytest.mark.mysql
def test_file_monitor_handles_missing_and_empty_files(db_session_clean, tmp_path):
    missing_path = tmp_path / "does_not_exist.log"
    empty_path = tmp_path / "empty.log"
    empty_path.write_text("", encoding="utf-8")

    mf_missing = MonitoredFile(
        file_path=str(missing_path.resolve()),
        file_name=missing_path.name,
        is_active=True,
        last_read_position=0,
    )
    mf_empty = MonitoredFile(
        file_path=str(empty_path.resolve()),
        file_name=empty_path.name,
        is_active=True,
        last_read_position=0,
    )
    db_session_clean.add_all([mf_missing, mf_empty])
    db_session_clean.commit()

    monitor = FileMonitorService()
    assert monitor.process_single_file(db_session_clean, mf_missing) == 0
    assert mf_missing.last_status == "MISSING"

    assert monitor.process_single_file(db_session_clean, mf_empty) == 0
    assert mf_empty.last_status == "OK"
    assert mf_empty.last_read_position == 0


@pytest.mark.mysql
def test_file_monitor_handles_permission_denied(db_session_clean, tmp_path, monkeypatch):
    restricted_path = tmp_path / "restricted.log"
    restricted_path.write_text("2026-12-18 10:00:00 INFO Secret\n", encoding="utf-8")

    resolved_target = restricted_path.resolve()

    mf = MonitoredFile(
        file_path=str(resolved_target),
        file_name=restricted_path.name,
        is_active=True,
        last_read_position=0,
    )
    db_session_clean.add(mf)
    db_session_clean.commit()

    from pathlib import Path as PathCls

    orig_stat = PathCls.stat

    def mock_stat(self, *args, **kwargs):
        if self == resolved_target:
            raise PermissionError("WinError 5: Access is denied")
        return orig_stat(self, *args, **kwargs)

    monkeypatch.setattr(PathCls, "stat", mock_stat)

    monitor = FileMonitorService()
    assert monitor.process_single_file(db_session_clean, mf) == 0
    assert mf.last_status == "PERMISSION_DENIED"

