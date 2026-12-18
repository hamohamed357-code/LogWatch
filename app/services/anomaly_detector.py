"""Rule-based statistical anomaly detection service."""

import json
from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.database.models import (
    Alert,
    Anomaly,
    AppSetting,
    ErrorPattern,
    LogEntry,
    MonitoredFile,
    MonitoringRule,
)
from app.services.alert_manager import create_alert
from app.services.log_parser import ParsedLogEntry

DEFAULT_COOLDOWN_SECONDS = 60


def _get_cooldown_seconds(db: Session) -> int:
    setting = (
        db.query(AppSetting)
        .filter(AppSetting.setting_key == "anomaly_cooldown_seconds")
        .first()
    )
    if setting:
        try:
            return max(1, int(float(setting.setting_value)))
        except ValueError:
            pass
    return DEFAULT_COOLDOWN_SECONDS


def _has_recent_anomaly(
    db: Session,
    monitored_file_id: int,
    anomaly_type: str,
    reference_time: datetime,
    cooldown_seconds: int,
    related_pattern_id: Optional[int] = None,
) -> bool:
    """Prevent duplicate spike anomalies within cooldown window relative to reference_time."""
    window_start = reference_time - timedelta(seconds=cooldown_seconds)
    query = db.query(Anomaly.id).filter(
        Anomaly.monitored_file_id == monitored_file_id,
        Anomaly.anomaly_type == anomaly_type,
        Anomaly.detected_at >= window_start,
        Anomaly.detected_at <= reference_time,
    )
    if related_pattern_id is not None:
        query = query.filter(Anomaly.related_pattern_id == related_pattern_id)
    return query.first() is not None


def _record_anomaly_and_alert(
    db: Session,
    monitored_file: MonitoredFile,
    anomaly_type: str,
    alert_type: str,
    severity: str,
    description: str,
    detected_at: datetime,
    event_count: int,
    related_pattern: Optional[ErrorPattern] = None,
    metadata: Optional[dict] = None,
) -> tuple[Anomaly, Alert]:
    anomaly = Anomaly(
        anomaly_type=anomaly_type,
        description=description,
        monitored_file_id=monitored_file.id,
        detected_at=detected_at,
        severity=severity,
        event_count=event_count,
        related_pattern_id=related_pattern.id if related_pattern else None,
        metadata_json=json.dumps(metadata) if metadata else None,
    )
    db.add(anomaly)
    db.flush()

    alert = create_alert(
        db=db,
        alert_type=alert_type,
        severity=severity,
        description=description,
        monitored_file_id=monitored_file.id,
        anomaly=anomaly,
        error_pattern=related_pattern,
        created_at=detected_at,
    )
    return anomaly, alert


def evaluate_anomalies_for_entry(
    db: Session,
    monitored_file: MonitoredFile,
    log_entry: LogEntry,
    parsed_entry: ParsedLogEntry,
    error_pattern: Optional[ErrorPattern] = None,
) -> list[Anomaly]:
    """Evaluate all enabled statistical & rule-based anomaly rules for a new LogEntry."""
    rules = {
        r.rule_type: r
        for r in db.query(MonitoringRule).filter(MonitoringRule.is_enabled.is_(True)).all()
    }
    if not rules:
        return []

    detected_anomalies: list[Anomaly] = []
    cooldown_seconds = _get_cooldown_seconds(db)
    ref_ts = log_entry.timestamp

    # 1. Critical Event Detection (immediate on CRITICAL)
    if parsed_entry.severity == "CRITICAL" and "CRITICAL_EVENT" in rules:
        rule = rules["CRITICAL_EVENT"]
        desc = f"CRITICAL event detected in {monitored_file.file_name}: {parsed_entry.message[:220]}"
        anomaly, _ = _record_anomaly_and_alert(
            db=db,
            monitored_file=monitored_file,
            anomaly_type="CRITICAL_EVENT",
            alert_type="CRITICAL_ERROR_DETECTED",
            severity="CRITICAL",
            description=desc,
            detected_at=ref_ts,
            event_count=1,
            related_pattern=error_pattern,
            metadata={"log_entry_id": log_entry.id, "rule_id": rule.id},
        )
        detected_anomalies.append(anomaly)

    # 2. Error Spike Detection
    if parsed_entry.severity in {"ERROR", "CRITICAL"} and "ERROR_SPIKE" in rules:
        rule = rules["ERROR_SPIKE"]
        window_start = ref_ts - timedelta(seconds=rule.time_window)
        error_count = (
            db.query(func.count(LogEntry.id))
            .filter(
                LogEntry.monitored_file_id == monitored_file.id,
                LogEntry.severity.in_(["ERROR", "CRITICAL"]),
                LogEntry.timestamp >= window_start,
                LogEntry.timestamp <= ref_ts,
            )
            .scalar()
            or 0
        )
        if error_count >= rule.threshold and not _has_recent_anomaly(
            db, monitored_file.id, "ERROR_SPIKE", ref_ts, cooldown_seconds
        ):
            desc = (
                f"Error spike in {monitored_file.file_name}: {error_count} errors within "
                f"{rule.time_window}s (threshold: {rule.threshold})."
            )
            anomaly, _ = _record_anomaly_and_alert(
                db=db,
                monitored_file=monitored_file,
                anomaly_type="ERROR_SPIKE",
                alert_type="ERROR_SPIKE_DETECTED",
                severity="CRITICAL" if error_count >= rule.threshold * 2 else "ERROR",
                description=desc,
                detected_at=ref_ts,
                event_count=int(error_count),
                metadata={"threshold": rule.threshold, "time_window": rule.time_window},
            )
            detected_anomalies.append(anomaly)

    # 3. Warning Spike Detection
    if parsed_entry.severity == "WARNING" and "WARNING_SPIKE" in rules:
        rule = rules["WARNING_SPIKE"]
        window_start = ref_ts - timedelta(seconds=rule.time_window)
        warn_count = (
            db.query(func.count(LogEntry.id))
            .filter(
                LogEntry.monitored_file_id == monitored_file.id,
                LogEntry.severity == "WARNING",
                LogEntry.timestamp >= window_start,
                LogEntry.timestamp <= ref_ts,
            )
            .scalar()
            or 0
        )
        if warn_count >= rule.threshold and not _has_recent_anomaly(
            db, monitored_file.id, "WARNING_SPIKE", ref_ts, cooldown_seconds
        ):
            desc = (
                f"Warning spike in {monitored_file.file_name}: {warn_count} warnings within "
                f"{rule.time_window}s (threshold: {rule.threshold})."
            )
            anomaly, _ = _record_anomaly_and_alert(
                db=db,
                monitored_file=monitored_file,
                anomaly_type="WARNING_SPIKE",
                alert_type="WARNING_SPIKE_DETECTED",
                severity="WARNING",
                description=desc,
                detected_at=ref_ts,
                event_count=int(warn_count),
                metadata={"threshold": rule.threshold, "time_window": rule.time_window},
            )
            detected_anomalies.append(anomaly)

    # 4. Repeated Error Detection
    if error_pattern is not None and "REPEATED_ERROR" in rules:
        rule = rules["REPEATED_ERROR"]
        window_start = ref_ts - timedelta(seconds=rule.time_window)
        repeat_count = (
            db.query(func.count(LogEntry.id))
            .filter(
                LogEntry.monitored_file_id == monitored_file.id,
                LogEntry.severity.in_(["ERROR", "CRITICAL"]),
                LogEntry.normalized_message == parsed_entry.normalized_message,
                LogEntry.timestamp >= window_start,
                LogEntry.timestamp <= ref_ts,
            )
            .scalar()
            or 0
        )
        if repeat_count >= rule.threshold and not _has_recent_anomaly(
            db,
            monitored_file.id,
            "REPEATED_ERROR",
            ref_ts,
            cooldown_seconds,
            related_pattern_id=error_pattern.id,
        ):
            desc = (
                f"Repeated failure in {monitored_file.file_name}: '{parsed_entry.normalized_message[:140]}' "
                f"occurred {repeat_count} times within {rule.time_window}s."
            )
            anomaly, _ = _record_anomaly_and_alert(
                db=db,
                monitored_file=monitored_file,
                anomaly_type="REPEATED_ERROR",
                alert_type="REPEATED_ERROR_DETECTED",
                severity=parsed_entry.severity,
                description=desc,
                detected_at=ref_ts,
                event_count=int(repeat_count),
                related_pattern=error_pattern,
                metadata={"signature": error_pattern.signature, "threshold": rule.threshold},
            )
            detected_anomalies.append(anomaly)

    # 5. Suspicious Security Activity Detection
    if (
        parsed_entry.is_suspicious or parsed_entry.category == "AUTHENTICATION"
    ) and "SUSPICIOUS_ACTIVITY" in rules:
        rule = rules["SUSPICIOUS_ACTIVITY"]
        window_start = ref_ts - timedelta(seconds=rule.time_window)
        suspicious_count = (
            db.query(func.count(LogEntry.id))
            .filter(
                LogEntry.monitored_file_id == monitored_file.id,
                LogEntry.category == "AUTHENTICATION",
                LogEntry.severity.in_(["WARNING", "ERROR", "CRITICAL"]),
                LogEntry.timestamp >= window_start,
                LogEntry.timestamp <= ref_ts,
            )
            .scalar()
            or 0
        )
        if suspicious_count >= rule.threshold and not _has_recent_anomaly(
            db, monitored_file.id, "SUSPICIOUS_ACTIVITY", ref_ts, cooldown_seconds
        ):
            desc = (
                f"Suspicious security activity in {monitored_file.file_name}: "
                f"{suspicious_count} authentication/security events within {rule.time_window}s."
            )
            anomaly, _ = _record_anomaly_and_alert(
                db=db,
                monitored_file=monitored_file,
                anomaly_type="SUSPICIOUS_ACTIVITY",
                alert_type="SUSPICIOUS_ACTIVITY_DETECTED",
                severity="CRITICAL" if suspicious_count >= rule.threshold * 2 else "ERROR",
                description=desc,
                detected_at=ref_ts,
                event_count=int(suspicious_count),
                metadata={"threshold": rule.threshold, "time_window": rule.time_window},
            )
            detected_anomalies.append(anomaly)

    # 6. Total Error Threshold Detection
    if parsed_entry.severity in {"ERROR", "CRITICAL"} and "ERROR_THRESHOLD" in rules:
        rule = rules["ERROR_THRESHOLD"]
        window_start = ref_ts - timedelta(seconds=rule.time_window)
        total_window_errors = (
            db.query(func.count(LogEntry.id))
            .filter(
                LogEntry.monitored_file_id == monitored_file.id,
                LogEntry.severity.in_(["ERROR", "CRITICAL"]),
                LogEntry.timestamp >= window_start,
                LogEntry.timestamp <= ref_ts,
            )
            .scalar()
            or 0
        )
        if total_window_errors >= rule.threshold and not _has_recent_anomaly(
            db, monitored_file.id, "ERROR_THRESHOLD", ref_ts, rule.time_window
        ):
            desc = (
                f"Error threshold exceeded in {monitored_file.file_name}: "
                f"{total_window_errors} errors within {rule.time_window}s (threshold: {rule.threshold})."
            )
            anomaly, _ = _record_anomaly_and_alert(
                db=db,
                monitored_file=monitored_file,
                anomaly_type="ERROR_THRESHOLD",
                alert_type="ERROR_THRESHOLD_EXCEEDED",
                severity="ERROR",
                description=desc,
                detected_at=ref_ts,
                event_count=int(total_window_errors),
                metadata={"threshold": rule.threshold, "time_window": rule.time_window},
            )
            detected_anomalies.append(anomaly)

    return detected_anomalies
