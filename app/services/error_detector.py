"""Error and recurring error pattern detection service."""

from typing import Optional

from sqlalchemy.orm import Session

from app.database.models import ErrorPattern
from app.services.log_parser import ParsedLogEntry

ERROR_SEVERITIES = {"ERROR", "CRITICAL"}


def record_error_pattern(
    db: Session,
    monitored_file_id: int,
    parsed_entry: ParsedLogEntry,
) -> Optional[ErrorPattern]:
    """Create or increment an ErrorPattern when an ERROR or CRITICAL entry is processed."""
    if parsed_entry.severity not in ERROR_SEVERITIES:
        return None

    pattern = (
        db.query(ErrorPattern)
        .filter(
            ErrorPattern.monitored_file_id == monitored_file_id,
            ErrorPattern.signature == parsed_entry.signature,
        )
        .first()
    )

    if pattern is None:
        pattern = ErrorPattern(
            signature=parsed_entry.signature,
            message=parsed_entry.message,
            monitored_file_id=monitored_file_id,
            occurrence_count=1,
            first_seen=parsed_entry.timestamp,
            last_seen=parsed_entry.timestamp,
            severity=parsed_entry.severity,
            category=parsed_entry.category,
            status="ACTIVE",
        )
        db.add(pattern)
        db.flush()
        return pattern

    pattern.occurrence_count += 1
    if parsed_entry.timestamp < pattern.first_seen:
        pattern.first_seen = parsed_entry.timestamp
    if parsed_entry.timestamp >= pattern.last_seen:
        pattern.last_seen = parsed_entry.timestamp
        pattern.message = parsed_entry.message

    if parsed_entry.severity == "CRITICAL":
        pattern.severity = "CRITICAL"

    # Re-open pattern if it was marked resolved and occurred again
    if pattern.status == "RESOLVED":
        pattern.status = "ACTIVE"

    db.flush()
    return pattern
