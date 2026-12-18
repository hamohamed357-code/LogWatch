"""Integration tests for alert generation, acknowledgment, and archiving."""

import pytest

from app.database.models import Alert, MonitoredFile
from app.services.alert_manager import (
    acknowledge_alert,
    acknowledge_all_alerts,
    archive_or_clear_alerts,
    create_alert,
)


@pytest.mark.mysql
def test_alert_lifecycle_acknowledge_and_archive(db_session_clean):
    mf = MonitoredFile(
        file_path="D:/tmp/alert_test.log",
        file_name="alert_test.log",
        is_active=True,
    )
    db_session_clean.add(mf)
    db_session_clean.commit()

    a1 = create_alert(
        db_session_clean,
        alert_type="CRITICAL_ERROR_DETECTED",
        severity="CRITICAL",
        description="Critical outage",
        monitored_file_id=mf.id,
    )
    a2 = create_alert(
        db_session_clean,
        alert_type="ERROR_SPIKE_DETECTED",
        severity="ERROR",
        description="Error burst",
        monitored_file_id=mf.id,
    )
    db_session_clean.commit()

    assert a1.is_acknowledged is False
    ack = acknowledge_alert(db_session_clean, a1.id)
    db_session_clean.commit()
    assert ack is not None
    assert ack.is_acknowledged is True
    assert ack.acknowledged_at is not None

    # Archive acknowledged only -> a1 archived, a2 remains active
    archived = archive_or_clear_alerts(db_session_clean, acknowledged_only=True)
    db_session_clean.commit()
    assert archived == 1

    db_session_clean.refresh(a1)
    db_session_clean.refresh(a2)
    assert a1.is_archived is True
    assert a2.is_archived is False

    # Acknowledge remaining
    updated_all = acknowledge_all_alerts(db_session_clean)
    db_session_clean.commit()
    assert updated_all == 1
    assert db_session_clean.query(Alert).filter(Alert.is_acknowledged.is_(False)).count() == 0
