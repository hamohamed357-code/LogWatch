"""Unit tests for log line parsing, severity detection, normalization, and categorization."""

from datetime import datetime

from app.services.log_parser import (
    categorize_message,
    compute_signature,
    detect_severity,
    is_suspicious_message,
    normalize_message,
    parse_log_line,
)


def test_parse_standard_log_formats():
    entry = parse_log_line("2026-12-18 10:32:45 ERROR Database connection failed")
    assert entry is not None
    assert entry.timestamp == datetime(2026, 12, 18, 10, 32, 45)
    assert entry.severity == "ERROR"
    assert entry.category == "DATABASE"
    assert entry.message == "Database connection failed"


def test_severity_detection_variations():
    assert detect_severity("2026-12-18 10:00:00 ERROR Disk full") == "ERROR"
    assert detect_severity("2026-12-18 10:00:00 [ERROR] Timeout") == "ERROR"
    assert detect_severity("2026-12-18 10:00:00 Error: Invalid payload") == "ERROR"
    assert detect_severity("2026-12-18 10:00:00 error: lowercase error") == "ERROR"
    assert detect_severity("2026-12-18 10:00:00 CRITICAL Out of memory") == "CRITICAL"
    assert detect_severity("2026-12-18 10:00:00 FATAL Primary DB down") == "CRITICAL"
    assert detect_severity("2026-12-18 10:00:00 WARNING High CPU") == "WARNING"
    assert detect_severity("2026-12-18 10:00:00 warn: Slow response") == "WARNING"
    assert detect_severity("2026-12-18 10:00:00 INFO Application started") == "INFO"
    assert detect_severity("2026-12-18 10:00:00 DEBUG Cache lookup") == "DEBUG"
    assert detect_severity("Just an unstructured telemetry note") == "UNKNOWN"


def test_unstructured_and_blank_lines():
    assert parse_log_line("") is None
    assert parse_log_line("   \r\n") is None

    fallback = datetime(2026, 12, 18, 12, 0, 0)
    entry = parse_log_line("Unexpected system diagnostic event", fallback_timestamp=fallback)
    assert entry is not None
    assert entry.timestamp == fallback
    assert entry.severity == "UNKNOWN"
    assert entry.message == "Unexpected system diagnostic event"


def test_normalization_groups_similar_but_separates_unrelated():
    msg1 = normalize_message("ERROR Payment timeout for order 10421 from 10.0.1.5")
    msg2 = normalize_message("[ERROR] Payment timeout for order 99812 from 192.168.1.44")
    msg3 = normalize_message("ERROR Disk write failed on /dev/sda1")

    assert msg1 == msg2
    assert msg1 != msg3
    assert compute_signature(msg1, "NETWORK") == compute_signature(msg2, "NETWORK")
    assert compute_signature(msg1, "NETWORK") != compute_signature(msg3, "STORAGE")


def test_categorization_and_suspicious_detection():
    assert categorize_message("Failed login attempt for user admin") == "AUTHENTICATION"
    assert is_suspicious_message("Failed login attempt for user admin from 203.0.113.5") is True
    assert is_suspicious_message("User admin authenticated successfully") is False
    assert categorize_message("MySQL deadlock on table orders") == "DATABASE"
