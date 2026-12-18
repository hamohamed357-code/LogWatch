"""Anomalies inspection API routes."""

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.database.database import get_db
from app.database.models import Anomaly, MonitoredFile
from app.schemas import AnomalyResponse

router = APIRouter(prefix="/api/anomalies", tags=["Anomalies"])


@router.get("", response_model=list[AnomalyResponse])
def list_anomalies(
    anomaly_type: Optional[str] = Query(default=None),
    severity: Optional[str] = Query(default=None),
    file_id: Optional[int] = Query(default=None, ge=1),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
) -> list[AnomalyResponse]:
    """List detected rule-based anomalies ordered by detection time descending."""
    query = db.query(Anomaly, MonitoredFile.file_name).join(
        MonitoredFile, Anomaly.monitored_file_id == MonitoredFile.id
    )

    if anomaly_type and anomaly_type.strip().upper() != "ALL":
        query = query.filter(Anomaly.anomaly_type == anomaly_type.strip().upper())

    if severity and severity.strip().upper() != "ALL":
        query = query.filter(Anomaly.severity == severity.strip().upper())

    if file_id is not None:
        query = query.filter(Anomaly.monitored_file_id == file_id)

    rows = query.order_by(Anomaly.detected_at.desc(), Anomaly.id.desc()).limit(limit).all()
    return [
        AnomalyResponse(
            id=anomaly.id,
            anomaly_type=anomaly.anomaly_type,
            description=anomaly.description,
            monitored_file_id=anomaly.monitored_file_id,
            file_name=file_name,
            detected_at=anomaly.detected_at,
            severity=anomaly.severity,
            event_count=anomaly.event_count,
            related_pattern_id=anomaly.related_pattern_id,
            metadata_json=anomaly.metadata_json,
        )
        for anomaly, file_name in rows
    ]


@router.get("/{anomaly_id}", response_model=AnomalyResponse)
def get_anomaly(anomaly_id: int, db: Session = Depends(get_db)) -> AnomalyResponse:
    """Get a single anomaly record."""
    row = (
        db.query(Anomaly, MonitoredFile.file_name)
        .join(MonitoredFile, Anomaly.monitored_file_id == MonitoredFile.id)
        .filter(Anomaly.id == anomaly_id)
        .first()
    )
    if row is None:
        raise HTTPException(status_code=404, detail=f"Anomaly {anomaly_id} not found.")
    anomaly, file_name = row
    return AnomalyResponse(
        id=anomaly.id,
        anomaly_type=anomaly.anomaly_type,
        description=anomaly.description,
        monitored_file_id=anomaly.monitored_file_id,
        file_name=file_name,
        detected_at=anomaly.detected_at,
        severity=anomaly.severity,
        event_count=anomaly.event_count,
        related_pattern_id=anomaly.related_pattern_id,
        metadata_json=anomaly.metadata_json,
    )
