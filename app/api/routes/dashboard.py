"""Dashboard statistics, health check, and Server-Sent Events (SSE) live stream."""

import asyncio
import json
import queue
from typing import AsyncGenerator

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.database.database import check_database_connection, get_db
from app.database.models import Anomaly, LogEntry, MonitoredFile
from app.services.log_processor import broadcaster
from app.services.statistics import get_dashboard_statistics

router = APIRouter(tags=["Dashboard"])


@router.get("/api/health")
def health_check() -> dict[str, object]:
    """Check application and MySQL connectivity health."""
    db_ok = check_database_connection()
    return {
        "status": "healthy" if db_ok else "degraded",
        "database": "connected" if db_ok else "disconnected",
    }


@router.get("/api/dashboard/summary")
def dashboard_summary(
    hours: int = Query(default=24, ge=1, le=720),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    """Return overview KPIs, charts, recent anomalies, and recent logs."""
    stats = get_dashboard_statistics(db, hours=hours)

    recent_anomalies_rows = (
        db.query(Anomaly, MonitoredFile.file_name)
        .join(MonitoredFile, Anomaly.monitored_file_id == MonitoredFile.id)
        .order_by(Anomaly.detected_at.desc(), Anomaly.id.desc())
        .limit(6)
        .all()
    )
    recent_anomalies = [
        {
            "id": a.id,
            "anomaly_type": a.anomaly_type,
            "description": a.description,
            "file_name": fname,
            "detected_at": a.detected_at.isoformat(),
            "severity": a.severity,
            "event_count": a.event_count,
        }
        for a, fname in recent_anomalies_rows
    ]

    recent_logs_rows = (
        db.query(LogEntry, MonitoredFile.file_name)
        .join(MonitoredFile, LogEntry.monitored_file_id == MonitoredFile.id)
        .order_by(LogEntry.timestamp.desc(), LogEntry.id.desc())
        .limit(10)
        .all()
    )
    recent_logs = [
        {
            "id": entry.id,
            "monitored_file_id": entry.monitored_file_id,
            "file_name": fname,
            "timestamp": entry.timestamp.isoformat(),
            "severity": entry.severity,
            "category": entry.category,
            "message": entry.message,
        }
        for entry, fname in recent_logs_rows
    ]

    return {
        **stats,
        "recent_anomalies": recent_anomalies,
        "recent_logs": recent_logs,
    }


@router.get("/api/dashboard/stream")
async def dashboard_sse_stream(request: Request) -> StreamingResponse:
    """Server-Sent Events endpoint pushing live updates when new log batches arrive."""
    subscriber_q = broadcaster.subscribe()

    async def event_generator() -> AsyncGenerator[str, None]:
        try:
            yield f"event: connected\ndata: {json.dumps({'status': 'connected'})}\n\n"
            while True:
                if await request.is_disconnected():
                    break
                try:
                    event = subscriber_q.get_nowait()
                    payload = json.dumps(event["data"])
                    yield f"event: {event['type']}\ndata: {payload}\n\n"
                except queue.Empty:
                    yield ": keepalive\n\n"
                    await asyncio.sleep(1.0)
        finally:
            broadcaster.unsubscribe(subscriber_q)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
