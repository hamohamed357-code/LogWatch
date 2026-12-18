"""Error events and recurring error pattern API routes."""

import math
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.database.database import get_db
from app.database.models import ErrorPattern, LogEntry, MonitoredFile
from app.schemas import (
    ErrorPatternResponse,
    ErrorPatternStatusUpdate,
    LogEntryResponse,
    PaginatedLogEntriesResponse,
)

router = APIRouter(prefix="/api/errors", tags=["Errors"])


@router.get("", response_model=PaginatedLogEntriesResponse)
def list_error_events(
    keyword: Optional[str] = Query(default=None, max_length=200),
    severity: Optional[str] = Query(default=None),
    file_id: Optional[int] = Query(default=None, ge=1),
    category: Optional[str] = Query(default=None, max_length=64),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=200),
    db: Session = Depends(get_db),
) -> PaginatedLogEntriesResponse:
    """List raw ERROR and CRITICAL log entries ordered newest first."""
    query = (
        db.query(LogEntry, MonitoredFile.file_name)
        .join(MonitoredFile, LogEntry.monitored_file_id == MonitoredFile.id)
        .filter(LogEntry.severity.in_(["ERROR", "CRITICAL"]))
    )

    if keyword and keyword.strip():
        query = query.filter(LogEntry.message.ilike(f"%{keyword.strip()}%"))

    if severity and severity.strip().upper() in {"ERROR", "CRITICAL"}:
        query = query.filter(LogEntry.severity == severity.strip().upper())

    if file_id is not None:
        query = query.filter(LogEntry.monitored_file_id == file_id)

    if category and category.strip().upper() != "ALL":
        query = query.filter(LogEntry.category == category.strip().upper())

    total = query.count()
    total_pages = max(1, math.ceil(total / page_size)) if total > 0 else 1

    rows = (
        query.order_by(LogEntry.timestamp.desc(), LogEntry.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )

    items = [
        LogEntryResponse(
            id=entry.id,
            monitored_file_id=entry.monitored_file_id,
            file_name=file_name,
            timestamp=entry.timestamp,
            severity=entry.severity,
            category=entry.category,
            message=entry.message,
            normalized_message=entry.normalized_message,
            file_offset=entry.file_offset,
            created_at=entry.created_at,
        )
        for entry, file_name in rows
    ]
    return PaginatedLogEntriesResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


@router.get("/patterns", response_model=list[ErrorPatternResponse])
def list_error_patterns(
    severity: Optional[str] = Query(default=None),
    status: Optional[str] = Query(default=None),
    file_id: Optional[int] = Query(default=None, ge=1),
    category: Optional[str] = Query(default=None),
    keyword: Optional[str] = Query(default=None, max_length=200),
    sort_by: str = Query(default="occurrence_count", pattern="^(occurrence_count|last_seen)$"),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
) -> list[ErrorPatternResponse]:
    """List recurring error patterns ordered by frequency or recency."""
    query = db.query(ErrorPattern, MonitoredFile.file_name).join(
        MonitoredFile, ErrorPattern.monitored_file_id == MonitoredFile.id
    )

    if severity and severity.strip().upper() in {"ERROR", "CRITICAL"}:
        query = query.filter(ErrorPattern.severity == severity.strip().upper())

    if status and status.strip().upper() != "ALL":
        query = query.filter(ErrorPattern.status == status.strip().upper())

    if file_id is not None:
        query = query.filter(ErrorPattern.monitored_file_id == file_id)

    if category and category.strip().upper() != "ALL":
        query = query.filter(ErrorPattern.category == category.strip().upper())

    if keyword and keyword.strip():
        query = query.filter(ErrorPattern.message.ilike(f"%{keyword.strip()}%"))

    if sort_by == "last_seen":
        query = query.order_by(ErrorPattern.last_seen.desc(), ErrorPattern.occurrence_count.desc())
    else:
        query = query.order_by(ErrorPattern.occurrence_count.desc(), ErrorPattern.last_seen.desc())

    rows = query.limit(limit).all()
    return [
        ErrorPatternResponse(
            id=pattern.id,
            signature=pattern.signature,
            message=pattern.message,
            monitored_file_id=pattern.monitored_file_id,
            file_name=file_name,
            occurrence_count=pattern.occurrence_count,
            first_seen=pattern.first_seen,
            last_seen=pattern.last_seen,
            severity=pattern.severity,
            category=pattern.category,
            status=pattern.status,
        )
        for pattern, file_name in rows
    ]


@router.get("/patterns/{pattern_id}")
def get_error_pattern_detail(pattern_id: int, db: Session = Depends(get_db)) -> dict[str, object]:
    """Inspect a specific recurring error pattern and its recent matching log entries."""
    row = (
        db.query(ErrorPattern, MonitoredFile.file_name)
        .join(MonitoredFile, ErrorPattern.monitored_file_id == MonitoredFile.id)
        .filter(ErrorPattern.id == pattern_id)
        .first()
    )
    if row is None:
        raise HTTPException(status_code=404, detail=f"ErrorPattern {pattern_id} not found.")

    pattern, file_name = row

    recent_occurrences = (
        db.query(LogEntry)
        .filter(
            LogEntry.monitored_file_id == pattern.monitored_file_id,
            LogEntry.severity.in_(["ERROR", "CRITICAL"]),
        )
        .order_by(LogEntry.timestamp.desc(), LogEntry.id.desc())
        .limit(100)
        .all()
    )

    from app.services.log_parser import compute_signature

    matching_entries = [
        {
            "id": e.id,
            "timestamp": e.timestamp.isoformat(),
            "severity": e.severity,
            "message": e.message,
        }
        for e in recent_occurrences
        if compute_signature(e.normalized_message, e.category or "GENERAL") == pattern.signature
    ][:20]

    return {
        "pattern": ErrorPatternResponse(
            id=pattern.id,
            signature=pattern.signature,
            message=pattern.message,
            monitored_file_id=pattern.monitored_file_id,
            file_name=file_name,
            occurrence_count=pattern.occurrence_count,
            first_seen=pattern.first_seen,
            last_seen=pattern.last_seen,
            severity=pattern.severity,
            category=pattern.category,
            status=pattern.status,
        ),
        "recent_occurrences": matching_entries,
    }


@router.patch("/patterns/{pattern_id}/status", response_model=ErrorPatternResponse)
def update_error_pattern_status(
    pattern_id: int,
    payload: ErrorPatternStatusUpdate,
    db: Session = Depends(get_db),
) -> ErrorPatternResponse:
    """Update the lifecycle status of a recurring error pattern."""
    row = (
        db.query(ErrorPattern, MonitoredFile.file_name)
        .join(MonitoredFile, ErrorPattern.monitored_file_id == MonitoredFile.id)
        .filter(ErrorPattern.id == pattern_id)
        .first()
    )
    if row is None:
        raise HTTPException(status_code=404, detail=f"ErrorPattern {pattern_id} not found.")

    pattern, file_name = row
    pattern.status = payload.status
    db.commit()
    db.refresh(pattern)
    return ErrorPatternResponse(
        id=pattern.id,
        signature=pattern.signature,
        message=pattern.message,
        monitored_file_id=pattern.monitored_file_id,
        file_name=file_name,
        occurrence_count=pattern.occurrence_count,
        first_seen=pattern.first_seen,
        last_seen=pattern.last_seen,
        severity=pattern.severity,
        category=pattern.category,
        status=pattern.status,
    )
