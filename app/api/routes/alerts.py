"""Alerts management API routes."""

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.database.database import get_db
from app.database.models import Alert, MonitoredFile
from app.schemas import AlertArchiveRequest, AlertResponse
from app.services.alert_manager import (
    acknowledge_alert,
    acknowledge_all_alerts,
    archive_or_clear_alerts,
)

router = APIRouter(prefix="/api/alerts", tags=["Alerts"])


@router.get("", response_model=list[AlertResponse])
def list_alerts(
    severity: Optional[str] = Query(default=None),
    alert_type: Optional[str] = Query(default=None),
    acknowledged: Optional[bool] = Query(default=None),
    include_archived: bool = Query(default=False),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
) -> list[AlertResponse]:
    """List generated alerts with optional severity, type, and acknowledgment filters."""
    query = db.query(Alert, MonitoredFile.file_name).outerjoin(
        MonitoredFile, Alert.monitored_file_id == MonitoredFile.id
    )

    if not include_archived:
        query = query.filter(Alert.is_archived.is_(False))

    if severity and severity.strip().upper() != "ALL":
        query = query.filter(Alert.severity == severity.strip().upper())

    if alert_type and alert_type.strip().upper() != "ALL":
        query = query.filter(Alert.alert_type == alert_type.strip().upper())

    if acknowledged is not None:
        query = query.filter(Alert.is_acknowledged.is_(acknowledged))

    rows = query.order_by(Alert.created_at.desc(), Alert.id.desc()).limit(limit).all()
    return [
        AlertResponse(
            id=alert.id,
            alert_type=alert.alert_type,
            severity=alert.severity,
            description=alert.description,
            monitored_file_id=alert.monitored_file_id,
            file_name=file_name,
            anomaly_id=alert.anomaly_id,
            error_pattern_id=alert.error_pattern_id,
            created_at=alert.created_at,
            is_acknowledged=alert.is_acknowledged,
            acknowledged_at=alert.acknowledged_at,
            is_archived=alert.is_archived,
        )
        for alert, file_name in rows
    ]


@router.get("/{alert_id}", response_model=AlertResponse)
def get_alert(alert_id: int, db: Session = Depends(get_db)) -> AlertResponse:
    """Get detailed information for a specific alert."""
    row = (
        db.query(Alert, MonitoredFile.file_name)
        .outerjoin(MonitoredFile, Alert.monitored_file_id == MonitoredFile.id)
        .filter(Alert.id == alert_id)
        .first()
    )
    if row is None:
        raise HTTPException(status_code=404, detail=f"Alert {alert_id} not found.")
    alert, file_name = row
    return AlertResponse(
        id=alert.id,
        alert_type=alert.alert_type,
        severity=alert.severity,
        description=alert.description,
        monitored_file_id=alert.monitored_file_id,
        file_name=file_name,
        anomaly_id=alert.anomaly_id,
        error_pattern_id=alert.error_pattern_id,
        created_at=alert.created_at,
        is_acknowledged=alert.is_acknowledged,
        acknowledged_at=alert.acknowledged_at,
        is_archived=alert.is_archived,
    )


@router.post("/{alert_id}/acknowledge", response_model=AlertResponse)
def acknowledge_single_alert(alert_id: int, db: Session = Depends(get_db)) -> AlertResponse:
    """Mark a single alert as acknowledged."""
    alert = acknowledge_alert(db, alert_id)
    if alert is None:
        raise HTTPException(status_code=404, detail=f"Alert {alert_id} not found.")
    db.commit()
    db.refresh(alert)

    file_name = None
    if alert.monitored_file_id is not None:
        mf = db.query(MonitoredFile).filter(MonitoredFile.id == alert.monitored_file_id).first()
        file_name = mf.file_name if mf else None

    return AlertResponse(
        id=alert.id,
        alert_type=alert.alert_type,
        severity=alert.severity,
        description=alert.description,
        monitored_file_id=alert.monitored_file_id,
        file_name=file_name,
        anomaly_id=alert.anomaly_id,
        error_pattern_id=alert.error_pattern_id,
        created_at=alert.created_at,
        is_acknowledged=alert.is_acknowledged,
        acknowledged_at=alert.acknowledged_at,
        is_archived=alert.is_archived,
    )


@router.post("/acknowledge-all")
def acknowledge_all(db: Session = Depends(get_db)) -> dict[str, int]:
    """Acknowledge all unacknowledged active alerts."""
    updated = acknowledge_all_alerts(db)
    db.commit()
    return {"acknowledged_count": updated}


@router.post("/archive")
def archive_alerts(payload: AlertArchiveRequest, db: Session = Depends(get_db)) -> dict[str, int]:
    """Archive or permanently delete alerts matching retention filters."""
    affected = archive_or_clear_alerts(
        db=db,
        older_than_days=payload.older_than_days,
        acknowledged_only=payload.acknowledged_only,
        delete_permanently=payload.delete_permanently,
    )
    db.commit()
    return {"affected_count": affected}
