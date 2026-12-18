"""Pydantic schemas for LogWatch API request and response models."""

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator


class MonitoredFileCreate(BaseModel):
    """Payload to register a file or directory for monitoring."""

    path: str = Field(..., min_length=1, max_length=512, description="Path to a .log/.txt file or directory")
    is_active: bool = Field(default=True)
    read_from_beginning: bool = Field(
        default=True,
        description="If true, process existing contents from offset 0; otherwise tail from current EOF.",
    )


class MonitoredFileUpdate(BaseModel):
    """Payload to enable or disable a monitored file."""

    is_active: bool


class MonitoredFileResponse(BaseModel):
    """Serialized MonitoredFile response."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    file_path: str
    file_name: str
    is_active: bool
    last_read_position: int
    last_status: str
    created_at: datetime
    last_modified_at: Optional[datetime] = None


class LogEntryResponse(BaseModel):
    """Serialized LogEntry response."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    monitored_file_id: int
    file_name: Optional[str] = None
    timestamp: datetime
    severity: str
    category: Optional[str] = None
    message: str
    normalized_message: str
    file_offset: int
    created_at: datetime


class PaginatedLogEntriesResponse(BaseModel):
    """Paginated list of log entries."""

    items: list[LogEntryResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class ErrorPatternResponse(BaseModel):
    """Serialized recurring ErrorPattern response."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    signature: str
    message: str
    monitored_file_id: int
    file_name: Optional[str] = None
    occurrence_count: int
    first_seen: datetime
    last_seen: datetime
    severity: str
    category: Optional[str] = None
    status: str


class ErrorPatternStatusUpdate(BaseModel):
    """Payload to update an ErrorPattern status."""

    status: str = Field(..., pattern="^(ACTIVE|ACKNOWLEDGED|RESOLVED)$")


class AnomalyResponse(BaseModel):
    """Serialized Anomaly response."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    anomaly_type: str
    description: str
    monitored_file_id: int
    file_name: Optional[str] = None
    detected_at: datetime
    severity: str
    event_count: int
    related_pattern_id: Optional[int] = None
    metadata_json: Optional[str] = None


class AlertResponse(BaseModel):
    """Serialized Alert response."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    alert_type: str
    severity: str
    description: str
    monitored_file_id: Optional[int] = None
    file_name: Optional[str] = None
    anomaly_id: Optional[int] = None
    error_pattern_id: Optional[int] = None
    created_at: datetime
    is_acknowledged: bool
    acknowledged_at: Optional[datetime] = None
    is_archived: bool


class AlertArchiveRequest(BaseModel):
    """Payload for archiving or clearing old alerts."""

    older_than_days: Optional[int] = Field(default=None, ge=0, le=3650)
    acknowledged_only: bool = Field(default=True)
    delete_permanently: bool = Field(default=False)


class MonitoringRuleUpdate(BaseModel):
    """Payload to update a monitoring rule's parameters."""

    threshold: Optional[int] = Field(default=None, ge=1, le=100000)
    time_window: Optional[int] = Field(default=None, ge=1, le=86400)
    is_enabled: Optional[bool] = None


class MonitoringRuleResponse(BaseModel):
    """Serialized MonitoringRule response."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    rule_name: str
    rule_type: str
    threshold: int
    time_window: int
    is_enabled: bool
    description: Optional[str] = None
    updated_at: datetime


class AppSettingsUpdate(BaseModel):
    """Validated payload for updating application-wide settings."""

    monitor_interval_seconds: Optional[float] = Field(default=None, ge=0.5, le=300.0)
    alert_retention_days: Optional[int] = Field(default=None, ge=1, le=3650)
    anomaly_cooldown_seconds: Optional[int] = Field(default=None, ge=5, le=86400)
    max_lines_per_batch: Optional[int] = Field(default=None, ge=10, le=10000)

    @field_validator("monitor_interval_seconds")
    @classmethod
    def round_interval(cls, value: Optional[float]) -> Optional[float]:
        if value is not None:
            return round(value, 2)
        return value


class AppSettingResponse(BaseModel):
    """Serialized AppSetting response."""

    model_config = ConfigDict(from_attributes=True)

    setting_key: str
    setting_value: str
    description: Optional[str] = None
    updated_at: datetime
