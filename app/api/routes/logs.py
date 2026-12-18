"""Log entries search, filtering, and pagination API routes."""

import math
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.database.database import get_db
from app.database.models import LogEntry, MonitoredFile
from app.schemas import LogEntryResponse, PaginatedLogEntriesResponse

router = APIRouter(prefix="/api/logs", tags=["Logs"])


@router.get("", response_model=PaginatedLogEntriesResponse)
def list_logs(
    keyword: Optional[str] = Query(default=None, max_length=200),
    severity: Optional[str] = Query(default=None, max_length=16),
    file_id: Optional[int] = Query(default=None, ge=1),
    category: Optional[str] = Query(default=None, max_length=64),
    start_date: Optional[datetime] = Query(default=None),
    end_date: Optional[datetime] = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=200),
    db: Session = Depends(get_db),
) -> PaginatedLogEntriesResponse:
    """List log entries with case-insensitive keyword search, multi-filters, and pagination."""
    query = db.query(LogEntry, MonitoredFile.file_name).join(
        MonitoredFile, LogEntry.monitored_file_id == MonitoredFile.id
    )

    if keyword and keyword.strip():
        kw = f"%{keyword.strip()}%"
        query = query.filter(LogEntry.message.ilike(kw))

    if severity and severity.strip().upper() != "ALL":
        query = query.filter(LogEntry.severity == severity.strip().upper())

    if file_id is not None:
        query = query.filter(LogEntry.monitored_file_id == file_id)

    if category and category.strip().upper() != "ALL":
        query = query.filter(LogEntry.category == category.strip().upper())

    if start_date is not None:
        query = query.filter(LogEntry.timestamp >= start_date)

    if end_date is not None:
        query = query.filter(LogEntry.timestamp <= end_date)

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


@router.get("/{log_id}", response_model=LogEntryResponse)
def get_log_entry(log_id: int, db: Session = Depends(get_db)) -> LogEntryResponse:
    """Fetch a single log entry by ID."""
    row = (
        db.query(LogEntry, MonitoredFile.file_name)
        .join(MonitoredFile, LogEntry.monitored_file_id == MonitoredFile.id)
        .filter(LogEntry.id == log_id)
        .first()
    )
    if row is None:
        raise HTTPException(status_code=404, detail=f"Log entry {log_id} not found.")
    entry, file_name = row
    return LogEntryResponse(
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
