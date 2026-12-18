"""Log batch processing, deduplication, and live SSE event broadcasting."""

import hashlib
import logging
import queue
import threading
from datetime import datetime
from typing import Any, Optional

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database.models import LogEntry, MonitoredFile, utc_now
from app.services.anomaly_detector import evaluate_anomalies_for_entry
from app.services.error_detector import record_error_pattern
from app.services.log_parser import parse_log_line

logger = logging.getLogger(__name__)


class LiveEventBroadcaster:
    """Thread-safe pub/sub broadcaster delivering real-time updates to SSE clients."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._subscribers: set[queue.Queue[dict[str, Any]]] = set()

    def subscribe(self) -> queue.Queue[dict[str, Any]]:
        subscriber_queue: queue.Queue[dict[str, Any]] = queue.Queue(maxsize=100)
        with self._lock:
            self._subscribers.add(subscriber_queue)
        return subscriber_queue

    def unsubscribe(self, subscriber_queue: queue.Queue[dict[str, Any]]) -> None:
        with self._lock:
            self._subscribers.discard(subscriber_queue)

    def publish(self, event_type: str, payload: dict[str, Any]) -> None:
        event = {"type": event_type, "data": payload}
        with self._lock:
            dead: list[queue.Queue[dict[str, Any]]] = []
            for sub in self._subscribers:
                try:
                    sub.put_nowait(event)
                except queue.Full:
                    # Drop oldest event or skip slow subscriber without blocking monitor
                    try:
                        sub.get_nowait()
                        sub.put_nowait(event)
                    except queue.Empty:
                        pass
                except Exception:
                    dead.append(sub)
            for sub in dead:
                self._subscribers.discard(sub)


broadcaster = LiveEventBroadcaster()


def build_dedup_key(monitored_file_id: int, file_offset: int, raw_line: str) -> str:
    """Create a deterministic SHA-256 deduplication key for a log line at a file offset."""
    normalized_raw = raw_line.rstrip("\r\n")
    payload = f"{monitored_file_id}:{file_offset}:{normalized_raw}".encode("utf-8", errors="replace")
    return hashlib.sha256(payload).hexdigest()


def process_log_lines(
    db: Session,
    monitored_file: MonitoredFile,
    lines_with_offsets: list[tuple[int, str]],
    new_position: int,
    header_hash: Optional[str] = None,
    file_mtime: Optional[datetime] = None,
) -> dict[str, int]:
    """Parse and persist a batch of log lines, patterns, anomalies, and alerts."""
    inserted_count = 0
    error_count = 0
    anomaly_count = 0

    for offset, raw_line in lines_with_offsets:
        parsed = parse_log_line(raw_line)
        if parsed is None:
            continue

        dedup_key = build_dedup_key(monitored_file.id, offset, raw_line)
        exists = db.query(LogEntry.id).filter(LogEntry.dedup_key == dedup_key).first()
        if exists is not None:
            continue

        entry = LogEntry(
            monitored_file_id=monitored_file.id,
            timestamp=parsed.timestamp,
            severity=parsed.severity,
            category=parsed.category,
            message=parsed.message,
            normalized_message=parsed.normalized_message,
            file_offset=offset,
            dedup_key=dedup_key,
        )

        try:
            with db.begin_nested():
                db.add(entry)
                db.flush()
        except IntegrityError:
            # Duplicate line already persisted concurrently
            continue

        inserted_count += 1
        pattern = record_error_pattern(db, monitored_file.id, parsed)
        if pattern is not None:
            error_count += 1

        anomalies = evaluate_anomalies_for_entry(
            db=db,
            monitored_file=monitored_file,
            log_entry=entry,
            parsed_entry=parsed,
            error_pattern=pattern,
        )
        anomaly_count += len(anomalies)

    monitored_file.last_read_position = new_position
    if header_hash is not None:
        monitored_file.file_header_hash = header_hash
    monitored_file.last_modified_at = file_mtime or utc_now()
    monitored_file.last_status = "OK"
    db.flush()

    if inserted_count > 0 or anomaly_count > 0:
        broadcaster.publish(
            "log_batch",
            {
                "file_id": monitored_file.id,
                "file_name": monitored_file.file_name,
                "inserted": inserted_count,
                "errors": error_count,
                "anomalies": anomaly_count,
            },
        )

    return {
        "inserted": inserted_count,
        "errors": error_count,
        "anomalies": anomaly_count,
    }
