"""Real-time statistics and Chart.js time-series aggregations queried from MySQL."""

from datetime import timedelta
from typing import Any

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.database.models import (
    Alert,
    Anomaly,
    ErrorPattern,
    LogEntry,
    MonitoredFile,
    utc_now,
)


def get_dashboard_statistics(db: Session, hours: int = 24) -> dict[str, Any]:
    """Compute real overview metrics and chart series from stored MySQL records."""
    total_files = db.query(func.count(MonitoredFile.id)).scalar() or 0
    active_files = (
        db.query(func.count(MonitoredFile.id))
        .filter(MonitoredFile.is_active.is_(True))
        .scalar()
        or 0
    )

    total_entries = db.query(func.count(LogEntry.id)).scalar() or 0

    severity_rows = (
        db.query(LogEntry.severity, func.count(LogEntry.id))
        .group_by(LogEntry.severity)
        .all()
    )
    severity_counts = {
        "DEBUG": 0,
        "INFO": 0,
        "WARNING": 0,
        "ERROR": 0,
        "CRITICAL": 0,
        "UNKNOWN": 0,
    }
    for sev, count in severity_rows:
        severity_counts[sev] = int(count)

    total_anomalies = db.query(func.count(Anomaly.id)).scalar() or 0
    total_alerts = (
        db.query(func.count(Alert.id))
        .filter(Alert.is_archived.is_(False))
        .scalar()
        or 0
    )
    active_alerts = (
        db.query(func.count(Alert.id))
        .filter(Alert.is_archived.is_(False), Alert.is_acknowledged.is_(False))
        .scalar()
        or 0
    )

    # Top recurring error patterns
    top_patterns_rows = (
        db.query(ErrorPattern, MonitoredFile.file_name)
        .join(MonitoredFile, ErrorPattern.monitored_file_id == MonitoredFile.id)
        .order_by(ErrorPattern.occurrence_count.desc(), ErrorPattern.last_seen.desc())
        .limit(8)
        .all()
    )
    top_errors = [
        {
            "id": p.id,
            "signature": p.signature,
            "message": p.message,
            "file_name": fname,
            "occurrence_count": p.occurrence_count,
            "severity": p.severity,
            "status": p.status,
            "last_seen": p.last_seen.isoformat(),
        }
        for p, fname in top_patterns_rows
    ]

    # Time-series for Errors Over Time & Alerts Over Time
    # Anchor timeline to latest log/alert timestamp or current UTC time if empty,
    # so historical sample logs also produce informative charts alongside live events.
    latest_log_ts = db.query(func.max(LogEntry.timestamp)).scalar()
    latest_alert_ts = db.query(func.max(Alert.created_at)).scalar()
    now_utc = utc_now()
    anchor_ts = max(
        [ts for ts in (latest_log_ts, latest_alert_ts, now_utc) if ts is not None]
    )
    # If all data is older than `hours` from now, anchor around latest_log_ts so sample data renders cleanly
    if latest_log_ts and (now_utc - latest_log_ts) > timedelta(hours=hours):
        anchor_ts = latest_log_ts

    window_start = anchor_ts - timedelta(hours=hours)

    error_buckets_rows = (
        db.query(
            func.date_format(LogEntry.timestamp, "%Y-%m-%d %H:00").label("bucket"),
            func.count(LogEntry.id),
        )
        .filter(
            LogEntry.severity.in_(["ERROR", "CRITICAL"]),
            LogEntry.timestamp >= window_start,
        )
        .group_by("bucket")
        .order_by("bucket")
        .all()
    )

    alert_buckets_rows = (
        db.query(
            func.date_format(Alert.created_at, "%Y-%m-%d %H:00").label("bucket"),
            func.count(Alert.id),
        )
        .filter(
            Alert.is_archived.is_(False),
            Alert.created_at >= window_start,
        )
        .group_by("bucket")
        .order_by("bucket")
        .all()
    )

    error_map = {str(b): int(c) for b, c in error_buckets_rows}
    alert_map = {str(b): int(c) for b, c in alert_buckets_rows}
    all_buckets = sorted(set(error_map.keys()) | set(alert_map.keys()))

    errors_over_time = [{"label": b, "count": error_map.get(b, 0)} for b in all_buckets]
    alerts_over_time = [{"label": b, "count": alert_map.get(b, 0)} for b in all_buckets]

    return {
        "kpis": {
            "total_monitored_files": int(total_files),
            "active_monitored_files": int(active_files),
            "total_entries": int(total_entries),
            "debug_count": severity_counts["DEBUG"],
            "info_count": severity_counts["INFO"],
            "warning_count": severity_counts["WARNING"],
            "error_count": severity_counts["ERROR"],
            "critical_count": severity_counts["CRITICAL"],
            "unknown_count": severity_counts["UNKNOWN"],
            "combined_error_count": severity_counts["ERROR"] + severity_counts["CRITICAL"],
            "total_anomalies": int(total_anomalies),
            "total_alerts": int(total_alerts),
            "active_alerts": int(active_alerts),
        },
        "severity_distribution": severity_counts,
        "errors_over_time": errors_over_time,
        "alerts_over_time": alerts_over_time,
        "top_recurring_errors": top_errors,
    }
