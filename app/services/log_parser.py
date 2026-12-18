"""Log line parsing, severity detection, categorization, and normalization."""

import hashlib
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional

VALID_SEVERITIES = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL", "UNKNOWN")

# Timestamp patterns ordered from most specific to general
_TIMESTAMP_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    # 2026-12-18 10:30:15,123 or 2026-12-18 10:30:15.123
    (
        re.compile(r"^(\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2})[.,]\d{1,6}(?:Z|[+-]\d{2}:?\d{2})?\s*"),
        "%Y-%m-%d %H:%M:%S",
    ),
    # 2026-12-18 10:30:15 or 2026-12-18T10:30:15Z
    (
        re.compile(r"^(\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2})(?:Z|[+-]\d{2}:?\d{2})?\s*"),
        "%Y-%m-%d %H:%M:%S",
    ),
    # 2026/12/18 10:30:15
    (
        re.compile(r"^(\d{4}/\d{2}/\d{2}\s+\d{2}:\d{2}:\d{2})\s*"),
        "%Y/%m/%d %H:%M:%S",
    ),
    # [2026-12-18 10:30:15]
    (
        re.compile(r"^\[(\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2})(?:[.,]\d{1,6})?\]\s*"),
        "%Y-%m-%d %H:%M:%S",
    ),
    # 18-Dec-2026 10:30:15
    (
        re.compile(r"^(\d{2}-[A-Za-z]{3}-\d{4}\s+\d{2}:\d{2}:\d{2})\s*"),
        "%d-%b-%Y %H:%M:%S",
    ),
]

# Ordered by priority: CRITICAL > ERROR > WARNING > INFO > DEBUG
_SEVERITY_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        "CRITICAL",
        re.compile(
            r"(?:^|[\s\[\(\|\-])(CRITICAL|CRIT|FATAL|EMERGENCY|EMERG|PANIC)(?:$|[\s\]\)\:\|\-,])",
            re.IGNORECASE,
        ),
    ),
    (
        "ERROR",
        re.compile(
            r"(?:^|[\s\[\(\|\-])(ERROR|ERR|SEVERE|EXCEPTION|TRACEBACK)(?:$|[\s\]\)\:\|\-,])",
            re.IGNORECASE,
        ),
    ),
    (
        "WARNING",
        re.compile(
            r"(?:^|[\s\[\(\|\-])(WARNING|WARN)(?:$|[\s\]\)\:\|\-,])",
            re.IGNORECASE,
        ),
    ),
    (
        "INFO",
        re.compile(
            r"(?:^|[\s\[\(\|\-])(INFO|INFORMATION|NOTICE)(?:$|[\s\]\)\:\|\-,])",
            re.IGNORECASE,
        ),
    ),
    (
        "DEBUG",
        re.compile(
            r"(?:^|[\s\[\(\|\-])(DEBUG|TRACE)(?:$|[\s\]\)\:\|\-,])",
            re.IGNORECASE,
        ),
    ),
]

_CATEGORY_KEYWORDS: list[tuple[str, tuple[str, ...]]] = [
    (
        "AUTHENTICATION",
        (
            "failed login",
            "login failed",
            "authentication failed",
            "auth failed",
            "invalid password",
            "invalid credentials",
            "unauthorized",
            "forbidden",
            "access denied",
            "invalid token",
            "expired token",
            "brute force",
            "account locked",
            "permission denied",
        ),
    ),
    (
        "DATABASE",
        (
            "database",
            "mysql",
            "sql",
            "deadlock",
            "query",
            "connection pool",
            "db connection",
            "transaction",
            "foreign key",
            "duplicate entry",
            "table",
        ),
    ),
    (
        "NETWORK",
        (
            "timeout",
            "timed out",
            "connection refused",
            "connection reset",
            "socket",
            "dns",
            "unreachable",
            "http 5",
            "502 bad gateway",
            "503 service unavailable",
            "504 gateway",
            "ssl",
            "tls",
        ),
    ),
    (
        "STORAGE",
        (
            "disk",
            "no space left",
            "i/o error",
            "file not found",
            "cannot open file",
            "read-only file system",
            "permission error",
        ),
    ),
    (
        "MEMORY_CPU",
        (
            "out of memory",
            "oom",
            "memory usage",
            "heap",
            "cpu",
            "thread pool",
            "stack overflow",
        ),
    ),
]

_SUSPICIOUS_RE = re.compile(
    r"(failed\s+login|login\s+failed|authentication\s+failed|invalid\s+password|"
    r"invalid\s+credentials|unauthorized\s+access|brute\s*force|account\s+locked|"
    r"invalid\s+token|suspicious|sql\s+injection|intrusion|forbidden\s+access)",
    re.IGNORECASE,
)

# Normalization patterns for grouping recurring errors without conflating distinct ones
_NORM_UUID_RE = re.compile(
    r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b",
    re.IGNORECASE,
)
_NORM_IPV4_PORT_RE = re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}(?::\d+)?\b")
_NORM_HEX_RE = re.compile(r"\b0x[0-9a-f]+\b", re.IGNORECASE)
_NORM_ISO_TS_RE = re.compile(r"\b\d{4}[-/]\d{2}[-/]\d{2}[T ]\d{2}:\d{2}:\d{2}(?:[.,]\d+)?\b")
_NORM_KV_NUM_RE = re.compile(r"(=|:)\s*-?\d+(?:\.\d+)?\b")
_NORM_STANDALONE_NUM_RE = re.compile(r"\b\d+\b")
_NORM_WHITESPACE_RE = re.compile(r"\s+")
_LEADING_SEVERITY_PREFIX_RE = re.compile(
    r"^[\[\(\s]*(CRITICAL|CRIT|FATAL|ERROR|ERR|WARNING|WARN|INFO|DEBUG|TRACE)[\]\)\:\-\s]+",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class ParsedLogEntry:
    """Structured representation of a single raw log line."""

    timestamp: datetime
    severity: str
    category: str
    message: str
    normalized_message: str
    signature: str
    is_suspicious: bool


def extract_timestamp(line: str, fallback_ts: Optional[datetime] = None) -> tuple[datetime, str]:
    """Extract leading timestamp from a log line, returning (timestamp, remaining_text)."""
    stripped = line.strip()
    for pattern, dt_fmt in _TIMESTAMP_PATTERNS:
        match = pattern.match(stripped)
        if match:
            raw_ts = match.group(1).replace("T", " ")
            try:
                parsed_dt = datetime.strptime(raw_ts, dt_fmt)
                remainder = stripped[match.end():].strip()
                return parsed_dt, remainder
            except ValueError:
                continue

    default_ts = fallback_ts or datetime.now(timezone.utc).replace(tzinfo=None)
    return default_ts, stripped


def detect_severity(text: str) -> str:
    """Detect log severity level from textual patterns, case-insensitively."""
    for severity, pattern in _SEVERITY_PATTERNS:
        if pattern.search(text):
            return severity
    return "UNKNOWN"


def categorize_message(text: str) -> str:
    """Assign a broad operational category based on message keywords."""
    lowered = text.lower()
    for category, keywords in _CATEGORY_KEYWORDS:
        if any(keyword in lowered for keyword in keywords):
            return category
    return "GENERAL"


def is_suspicious_message(text: str) -> bool:
    """Return True if log message matches security/suspicious activity patterns."""
    return bool(_SUSPICIOUS_RE.search(text))


def normalize_message(text: str) -> str:
    """Normalize variable tokens (IDs, IPs, timestamps, UUIDs) for pattern grouping."""
    cleaned = _LEADING_SEVERITY_PREFIX_RE.sub("", text.strip())
    cleaned = _NORM_ISO_TS_RE.sub("<TS>", cleaned)
    cleaned = _NORM_UUID_RE.sub("<UUID>", cleaned)
    cleaned = _NORM_IPV4_PORT_RE.sub("<IP>", cleaned)
    cleaned = _NORM_HEX_RE.sub("<HEX>", cleaned)
    cleaned = _NORM_KV_NUM_RE.sub(r"\1<NUM>", cleaned)
    cleaned = _NORM_STANDALONE_NUM_RE.sub("<NUM>", cleaned)
    cleaned = _NORM_WHITESPACE_RE.sub(" ", cleaned).strip()
    return cleaned[:500] if cleaned else "<EMPTY>"


def compute_signature(normalized_msg: str, category: str) -> str:
    """Compute stable SHA-256 signature for an error pattern."""
    payload = f"{category}:{normalized_msg.lower()}".encode("utf-8", errors="replace")
    return hashlib.sha256(payload).hexdigest()[:32]


def parse_log_line(
    raw_line: str,
    fallback_timestamp: Optional[datetime] = None,
) -> Optional[ParsedLogEntry]:
    """Parse a raw log line into a ParsedLogEntry; returns None for blank lines."""
    if not raw_line or not raw_line.strip():
        return None

    clean_line = raw_line.rstrip("\r\n")
    ts, remainder = extract_timestamp(clean_line, fallback_ts=fallback_timestamp)
    severity = detect_severity(remainder if remainder else clean_line)

    # Strip leading severity token if present so message body is concise yet complete
    body = _LEADING_SEVERITY_PREFIX_RE.sub("", remainder).strip()
    display_message = body if body else clean_line.strip()

    category = categorize_message(display_message)
    normalized = normalize_message(display_message)
    signature = compute_signature(normalized, category)
    suspicious = is_suspicious_message(display_message)

    return ParsedLogEntry(
        timestamp=ts,
        severity=severity,
        category=category,
        message=display_message,
        normalized_message=normalized,
        signature=signature,
        is_suspicious=suspicious,
    )
