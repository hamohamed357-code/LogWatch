"""Alert generation, acknowledgment, cleanup, and optional SMTP notification."""

import logging
import smtplib
from datetime import timedelta
from email.message import EmailMessage
from typing import Optional

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.database.models import Alert, Anomaly, ErrorPattern, utc_now

logger = logging.getLogger(__name__)


def create_alert(
    db: Session,
    alert_type: str,
    severity: str,
    description: str,
    monitored_file_id: Optional[int] = None,
    anomaly: Optional[Anomaly] = None,
    error_pattern: Optional[ErrorPattern] = None,
    created_at=None,
) -> Alert:
    """Persist a new Alert record in MySQL and optionally send email notification."""
    alert = Alert(
        alert_type=alert_type,
        severity=severity,
        description=description,
        monitored_file_id=monitored_file_id,
        anomaly_id=anomaly.id if anomaly else None,
        error_pattern_id=error_pattern.id if error_pattern else None,
        created_at=created_at or utc_now(),
        is_acknowledged=False,
        is_archived=False,
    )
    db.add(alert)
    db.flush()

    send_optional_smtp_notification(alert)
    return alert


def acknowledge_alert(db: Session, alert_id: int) -> Optional[Alert]:
    """Mark an alert as acknowledged with timestamp."""
    alert = db.query(Alert).filter(Alert.id == alert_id).first()
    if alert is None:
        return None
    if not alert.is_acknowledged:
        alert.is_acknowledged = True
        alert.acknowledged_at = utc_now()
        db.flush()
    return alert


def acknowledge_all_alerts(db: Session) -> int:
    """Acknowledge all unacknowledged active alerts and return count updated."""
    now = utc_now()
    count = (
        db.query(Alert)
        .filter(Alert.is_acknowledged.is_(False), Alert.is_archived.is_(False))
        .update(
            {
                Alert.is_acknowledged: True,
                Alert.acknowledged_at: now,
            },
            synchronize_session=False,
        )
    )
    db.flush()
    return int(count)


def archive_or_clear_alerts(
    db: Session,
    older_than_days: Optional[int] = None,
    acknowledged_only: bool = True,
    delete_permanently: bool = False,
) -> int:
    """Archive or delete alerts matching retention criteria."""
    query = db.query(Alert)

    if acknowledged_only:
        query = query.filter(Alert.is_acknowledged.is_(True))

    if older_than_days is not None and older_than_days > 0:
        cutoff = utc_now() - timedelta(days=older_than_days)
        query = query.filter(Alert.created_at <= cutoff)

    if delete_permanently:
        count = query.delete(synchronize_session=False)
    else:
        count = query.filter(Alert.is_archived.is_(False)).update(
            {Alert.is_archived: True}, synchronize_session=False
        )
    db.flush()
    return int(count)


def send_optional_smtp_notification(alert: Alert) -> bool:
    """Send an email notification if SMTP is enabled and properly configured."""
    settings = get_settings()
    if not settings.smtp_enabled:
        return False
    if not settings.smtp_host or not settings.smtp_to or not settings.smtp_from:
        logger.debug("SMTP enabled but host/from/to incomplete; skipping email delivery.")
        return False

    try:
        msg = EmailMessage()
        msg["Subject"] = f"[LogWatch {alert.severity}] {alert.alert_type}"
        msg["From"] = settings.smtp_from
        msg["To"] = settings.smtp_to
        msg.set_content(
            f"LogWatch Alert #{alert.id}\n"
            f"Type: {alert.alert_type}\n"
            f"Severity: {alert.severity}\n"
            f"Created: {alert.created_at}\n\n"
            f"Description:\n{alert.description}\n"
        )

        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=5) as server:
            if settings.smtp_use_tls:
                server.starttls()
            if settings.smtp_user and settings.smtp_password:
                server.login(settings.smtp_user, settings.smtp_password)
            server.send_message(msg)
        return True
    except Exception as exc:
        logger.warning("Optional SMTP alert delivery failed (non-fatal): %s", exc)
        return False
