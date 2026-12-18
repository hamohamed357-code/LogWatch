"""Deterministic integration tests for rule-based anomaly detection."""

import pytest

from app.database.models import Alert, Anomaly, MonitoredFile, MonitoringRule
from app.services.log_processor import process_log_lines


@pytest.mark.mysql
def test_error_spike_repeated_error_and_critical_detection(db_session_clean):
    mf = MonitoredFile(
        file_path="D:/tmp/anom_err.log",
        file_name="anom_err.log",
        is_active=True,
        last_read_position=0,
    )
    db_session_clean.add(mf)
    db_session_clean.commit()

    # Controlled timestamps inside a 60s window triggering REPEATED_ERROR (threshold=3),
    # ERROR_SPIKE (threshold=5), and CRITICAL_EVENT (threshold=1)
    lines = [
        (0, "2026-12-18 14:00:00 ERROR Database connection failed\n"),
        (100, "2026-12-18 14:00:10 ERROR Database connection failed\n"),
        (200, "2026-12-18 14:00:20 ERROR Database connection failed\n"),
        (300, "2026-12-18 14:00:30 ERROR Cache write failed\n"),
        (400, "2026-12-18 14:00:40 CRITICAL Database cluster unreachable\n"),
    ]
    process_log_lines(db_session_clean, mf, lines, new_position=500)
    db_session_clean.commit()

    anomaly_types = {a.anomaly_type for a in db_session_clean.query(Anomaly).all()}
    assert "REPEATED_ERROR" in anomaly_types
    assert "ERROR_SPIKE" in anomaly_types
    assert "CRITICAL_EVENT" in anomaly_types

    alert_types = {a.alert_type for a in db_session_clean.query(Alert).all()}
    assert "REPEATED_ERROR_DETECTED" in alert_types
    assert "ERROR_SPIKE_DETECTED" in alert_types
    assert "CRITICAL_ERROR_DETECTED" in alert_types


@pytest.mark.mysql
def test_warning_spike_and_suspicious_activity_detection(db_session_clean):
    mf = MonitoredFile(
        file_path="D:/tmp/anom_sec.log",
        file_name="anom_sec.log",
        is_active=True,
        last_read_position=0,
    )
    db_session_clean.add(mf)

    # Lower warning spike threshold deterministically to verify rule configurability
    warn_rule = (
        db_session_clean.query(MonitoringRule)
        .filter(MonitoringRule.rule_type == "WARNING_SPIKE")
        .first()
    )
    warn_rule.threshold = 4
    warn_rule.time_window = 120
    db_session_clean.commit()

    lines = [
        (0, "2026-12-18 15:00:00 WARNING Failed login attempt for user admin from 203.0.113.9\n"),
        (100, "2026-12-18 15:00:15 WARNING Failed login attempt for user admin from 203.0.113.9\n"),
        (200, "2026-12-18 15:00:30 WARNING Failed login attempt for user root from 203.0.113.9\n"),
        (300, "2026-12-18 15:00:45 WARNING Failed login attempt for user root from 203.0.113.9\n"),
    ]
    process_log_lines(db_session_clean, mf, lines, new_position=400)
    db_session_clean.commit()

    anomaly_types = {a.anomaly_type for a in db_session_clean.query(Anomaly).all()}
    assert "WARNING_SPIKE" in anomaly_types
    assert "SUSPICIOUS_ACTIVITY" in anomaly_types
