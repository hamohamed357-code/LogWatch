"""Automatic MySQL database creation, schema setup, and default rule seeding."""

import logging
import re
from typing import Optional

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import OperationalError, SQLAlchemyError

from app.core.config import Settings, get_settings
from app.database.database import check_database_connection, configure_database, get_session_factory
from app.database.models import AppSetting, Base, MonitoringRule

logger = logging.getLogger(__name__)

_VALID_DB_NAME_RE = re.compile(r"^[A-Za-z0-9_]{1,64}$")

DEFAULT_MONITORING_RULES = [
    {
        "rule_name": "Error Spike Detection",
        "rule_type": "ERROR_SPIKE",
        "threshold": 5,
        "time_window": 120,
        "is_enabled": True,
        "description": "Triggers when ERROR/CRITICAL entries exceed threshold within the time window (seconds).",
    },
    {
        "rule_name": "Warning Spike Detection",
        "rule_type": "WARNING_SPIKE",
        "threshold": 8,
        "time_window": 180,
        "is_enabled": True,
        "description": "Triggers when WARNING entries exceed threshold within the time window (seconds).",
    },
    {
        "rule_name": "Repeated Error Detection",
        "rule_type": "REPEATED_ERROR",
        "threshold": 3,
        "time_window": 300,
        "is_enabled": True,
        "description": "Triggers when the same normalized error occurs repeatedly within the time window (seconds).",
    },
    {
        "rule_name": "Critical Event Detection",
        "rule_type": "CRITICAL_EVENT",
        "threshold": 1,
        "time_window": 60,
        "is_enabled": True,
        "description": "Triggers immediately whenever a CRITICAL or FATAL log event is detected.",
    },
    {
        "rule_name": "Suspicious Security Activity",
        "rule_type": "SUSPICIOUS_ACTIVITY",
        "threshold": 4,
        "time_window": 300,
        "is_enabled": True,
        "description": "Triggers on repeated failed logins, unauthorized access, or security warnings in the window.",
    },
    {
        "rule_name": "Total Error Threshold",
        "rule_type": "ERROR_THRESHOLD",
        "threshold": 20,
        "time_window": 3600,
        "is_enabled": True,
        "description": "Triggers when cumulative errors in a file cross the configured hourly threshold.",
    },
]

DEFAULT_APP_SETTINGS = [
    {
        "setting_key": "monitor_interval_seconds",
        "setting_value": "2.0",
        "description": "Polling fallback interval in seconds for checking monitored files.",
    },
    {
        "setting_key": "alert_retention_days",
        "setting_value": "30",
        "description": "Number of days before old acknowledged alerts are eligible for cleanup.",
    },
    {
        "setting_key": "anomaly_cooldown_seconds",
        "setting_value": "60",
        "description": "Minimum cooldown in seconds between identical spike anomalies per file.",
    },
    {
        "setting_key": "max_lines_per_batch",
        "setting_value": "500",
        "description": "Maximum log lines processed per file batch transaction.",
    },
]


class DatabaseInitializationError(RuntimeError):
    """Raised when MySQL server cannot be reached or initialized."""


def validate_database_name(db_name: str) -> str:
    """Validate MySQL identifier to prevent SQL injection in CREATE DATABASE."""
    if not _VALID_DB_NAME_RE.match(db_name):
        raise ValueError(
            f"Invalid MySQL database name '{db_name}'. Use 1-64 alphanumeric/underscore characters."
        )
    return db_name


def ensure_database_exists(settings: Settings, database_name: Optional[str] = None) -> None:
    """Connect to MySQL server and create target database if missing."""
    target_db = validate_database_name(database_name or settings.db_name)
    server_url = settings.get_mysql_server_url()
    server_engine = create_engine(server_url, pool_pre_ping=True, future=True)

    try:
        with server_engine.connect() as conn:
            conn.execute(
                text(
                    f"CREATE DATABASE IF NOT EXISTS `{target_db}` "
                    "CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
                )
            )
            conn.commit()
        logger.info("Verified MySQL database '%s' exists.", target_db)
    except OperationalError as exc:
        raise DatabaseInitializationError(
            "Failed to connect to MySQL Server.\n"
            f"Host: {settings.db_host}:{settings.db_port}, User: '{settings.db_user}', Database: '{target_db}'.\n"
            "Please ensure:\n"
            "  1. MySQL 8.0+ Server is installed and running locally.\n"
            "  2. DB_HOST, DB_PORT, DB_USER, and DB_PASSWORD in .env are accurate.\n"
            "  3. The configured MySQL user has privileges to create or access the database.\n"
            f"Underlying error: {exc}"
        ) from exc
    except SQLAlchemyError as exc:
        raise DatabaseInitializationError(
            f"Unexpected SQLAlchemy error while ensuring database '{target_db}': {exc}"
        ) from exc
    finally:
        server_engine.dispose()


def seed_defaults(engine: Engine) -> None:
    """Insert default monitoring rules and application settings idempotently."""
    factory = get_session_factory()
    db = factory()
    try:
        existing_rules = {
            r.rule_type: r for r in db.query(MonitoringRule).all()
        }
        for rule_data in DEFAULT_MONITORING_RULES:
            if rule_data["rule_type"] not in existing_rules:
                db.add(MonitoringRule(**rule_data))

        existing_settings = {
            s.setting_key: s for s in db.query(AppSetting).all()
        }
        for setting_data in DEFAULT_APP_SETTINGS:
            if setting_data["setting_key"] not in existing_settings:
                db.add(AppSetting(**setting_data))

        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def initialize_database(
    settings: Optional[Settings] = None,
    database_name: Optional[str] = None,
    seed: bool = True,
) -> Engine:
    """Ensure database exists, create tables, verify connection, and seed defaults."""
    cfg = settings or get_settings()
    target_db = database_name or cfg.db_name

    ensure_database_exists(cfg, database_name=target_db)
    engine = configure_database(settings=cfg, database_name=target_db)

    try:
        Base.metadata.create_all(bind=engine)
    except SQLAlchemyError as exc:
        raise DatabaseInitializationError(
            f"Connected to MySQL database '{target_db}', but table creation failed: {exc}"
        ) from exc

    if not check_database_connection(engine):
        raise DatabaseInitializationError(
            f"MySQL database '{target_db}' failed post-initialization connection verification."
        )

    if seed:
        seed_defaults(engine)

    logger.info("MySQL database '%s' initialized and verified.", target_db)
    return engine
