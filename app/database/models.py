"""SQLAlchemy ORM models for LogWatch stored exclusively in MySQL."""

from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utc_now() -> datetime:
    """Return current UTC datetime (naive UTC for MySQL DATETIME compatibility)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Base(DeclarativeBase):
    """Base class for all SQLAlchemy ORM models."""


class MonitoredFile(Base):
    """A log file registered for continuous monitoring."""

    __tablename__ = "monitored_files"
    __table_args__ = (
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4"},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    file_path: Mapped[str] = mapped_column(String(512), unique=True, nullable=False, index=True)
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, index=True)
    last_read_position: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    file_header_hash: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    last_status: Mapped[str] = mapped_column(String(64), default="OK", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, nullable=False)
    last_modified_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    log_entries: Mapped[list["LogEntry"]] = relationship(
        back_populates="monitored_file",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    error_patterns: Mapped[list["ErrorPattern"]] = relationship(
        back_populates="monitored_file",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    anomalies: Mapped[list["Anomaly"]] = relationship(
        back_populates="monitored_file",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    alerts: Mapped[list["Alert"]] = relationship(
        back_populates="monitored_file",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class LogEntry(Base):
    """An individual parsed log line persisted in MySQL."""

    __tablename__ = "log_entries"
    __table_args__ = (
        Index("ix_log_entries_file_timestamp", "monitored_file_id", "timestamp"),
        Index("ix_log_entries_severity_timestamp", "severity", "timestamp"),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4"},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    monitored_file_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("monitored_files.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    timestamp: Mapped[datetime] = mapped_column(DateTime, nullable=False, index=True)
    severity: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    category: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    normalized_message: Mapped[str] = mapped_column(String(512), nullable=False, index=True)
    file_offset: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    dedup_key: Mapped[Optional[str]] = mapped_column(String(64), unique=True, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, nullable=False, index=True)

    monitored_file: Mapped["MonitoredFile"] = relationship(back_populates="log_entries")


class ErrorPattern(Base):
    """Aggregated recurring error or critical event pattern per monitored file."""

    __tablename__ = "error_patterns"
    __table_args__ = (
        UniqueConstraint("monitored_file_id", "signature", name="uq_error_pattern_file_sig"),
        Index("ix_error_patterns_count", "occurrence_count"),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4"},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    signature: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    monitored_file_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("monitored_files.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    occurrence_count: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    first_seen: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    last_seen: Mapped[datetime] = mapped_column(DateTime, nullable=False, index=True)
    severity: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    category: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="ACTIVE", nullable=False, index=True)

    monitored_file: Mapped["MonitoredFile"] = relationship(back_populates="error_patterns")
    anomalies: Mapped[list["Anomaly"]] = relationship(back_populates="related_pattern")
    alerts: Mapped[list["Alert"]] = relationship(back_populates="error_pattern")


class Anomaly(Base):
    """Detected rule-based unusual activity record."""

    __tablename__ = "anomalies"
    __table_args__ = (
        Index("ix_anomalies_type_detected", "anomaly_type", "detected_at"),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4"},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    anomaly_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    monitored_file_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("monitored_files.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    detected_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, nullable=False, index=True)
    severity: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    event_count: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    related_pattern_id: Mapped[Optional[int]] = mapped_column(
        Integer,
        ForeignKey("error_patterns.id", ondelete="SET NULL"),
        nullable=True,
    )
    metadata_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    monitored_file: Mapped["MonitoredFile"] = relationship(back_populates="anomalies")
    related_pattern: Mapped[Optional["ErrorPattern"]] = relationship(back_populates="anomalies")
    alerts: Mapped[list["Alert"]] = relationship(back_populates="anomaly")


class Alert(Base):
    """Generated alert record triggered by monitoring rules or critical events."""

    __tablename__ = "alerts"
    __table_args__ = (
        Index("ix_alerts_ack_created", "is_acknowledged", "created_at"),
        Index("ix_alerts_archived_created", "is_archived", "created_at"),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4"},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    alert_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    severity: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    monitored_file_id: Mapped[Optional[int]] = mapped_column(
        Integer,
        ForeignKey("monitored_files.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    anomaly_id: Mapped[Optional[int]] = mapped_column(
        Integer,
        ForeignKey("anomalies.id", ondelete="SET NULL"),
        nullable=True,
    )
    error_pattern_id: Mapped[Optional[int]] = mapped_column(
        Integer,
        ForeignKey("error_patterns.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, nullable=False, index=True)
    is_acknowledged: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, index=True)
    acknowledged_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    is_archived: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, index=True)

    monitored_file: Mapped[Optional["MonitoredFile"]] = relationship(back_populates="alerts")
    anomaly: Mapped[Optional["Anomaly"]] = relationship(back_populates="alerts")
    error_pattern: Mapped[Optional["ErrorPattern"]] = relationship(back_populates="alerts")


class MonitoringRule(Base):
    """Configurable rule thresholds and time windows for detection and alerting."""

    __tablename__ = "monitoring_rules"
    __table_args__ = (
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4"},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    rule_name: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    rule_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    threshold: Mapped[int] = mapped_column(Integer, nullable=False)
    time_window: Mapped[int] = mapped_column(Integer, nullable=False)
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    description: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=utc_now, onupdate=utc_now, nullable=False
    )


class AppSetting(Base):
    """Key-value persistent application settings editable from the Settings page."""

    __tablename__ = "app_settings"
    __table_args__ = (
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4"},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    setting_key: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    setting_value: Mapped[str] = mapped_column(String(512), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=utc_now, onupdate=utc_now, nullable=False
    )
