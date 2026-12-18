"""Application configuration loaded from environment variables and .env."""

from functools import lru_cache
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL

BASE_DIR = Path(__file__).resolve().parent.parent.parent
ENV_FILE_PATH = BASE_DIR / ".env"

# Load .env explicitly if present so os.environ stays consistent
if ENV_FILE_PATH.exists():
    load_dotenv(dotenv_path=ENV_FILE_PATH, override=False)


class Settings(BaseSettings):
    """Typed application settings loaded from .env and environment variables."""

    model_config = SettingsConfigDict(
        env_file=str(ENV_FILE_PATH),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # MySQL configuration (no hardcoded passwords)
    db_host: str = Field(default="localhost", alias="DB_HOST")
    db_port: int = Field(default=3306, alias="DB_PORT")
    db_name: str = Field(default="logwatch_db", alias="DB_NAME")
    db_user: str = Field(default="root", alias="DB_USER")
    db_password: str = Field(default="", alias="DB_PASSWORD")
    db_test_name: str = Field(default="logwatch_test_db", alias="DB_TEST_NAME")

    # Connection pool configuration
    db_pool_size: int = Field(default=10, ge=1, le=100)
    db_max_overflow: int = Field(default=20, ge=0, le=100)
    db_pool_recycle: int = Field(default=1800, ge=60)

    # Application server settings
    app_host: str = Field(default="127.0.0.1", alias="APP_HOST")
    app_port: int = Field(default=8000, alias="APP_PORT")
    app_log_level: str = Field(default="INFO", alias="APP_LOG_LEVEL")
    monitor_interval_seconds: float = Field(
        default=2.0, ge=0.5, le=300.0, alias="MONITOR_INTERVAL_SECONDS"
    )
    monitored_logs_dir: str = Field(
        default=str(BASE_DIR / "monitored_logs"), alias="MONITORED_LOGS_DIR"
    )

    # Optional SMTP notification settings
    smtp_enabled: bool = Field(default=False, alias="SMTP_ENABLED")
    smtp_host: Optional[str] = Field(default=None, alias="SMTP_HOST")
    smtp_port: int = Field(default=587, alias="SMTP_PORT")
    smtp_use_tls: bool = Field(default=True, alias="SMTP_USE_TLS")
    smtp_user: Optional[str] = Field(default=None, alias="SMTP_USER")
    smtp_password: Optional[str] = Field(default=None, alias="SMTP_PASSWORD")
    smtp_from: Optional[str] = Field(default=None, alias="SMTP_FROM")
    smtp_to: Optional[str] = Field(default=None, alias="SMTP_TO")

    @field_validator("db_port", "app_port", "smtp_port")
    @classmethod
    def validate_port(cls, value: int) -> int:
        if not 1 <= value <= 65535:
            raise ValueError("Port must be between 1 and 65535.")
        return value

    def get_mysql_server_url(self) -> URL:
        """Return a SQLAlchemy URL targeting the MySQL server without a database."""
        return URL.create(
            drivername="mysql+pymysql",
            username=self.db_user,
            password=self.db_password,
            host=self.db_host,
            port=self.db_port,
            query={"charset": "utf8mb4"},
        )

    def get_database_url(self, database_name: Optional[str] = None) -> URL:
        """Return a SQLAlchemy URL targeting the configured MySQL database."""
        target_db = database_name or self.db_name
        return URL.create(
            drivername="mysql+pymysql",
            username=self.db_user,
            password=self.db_password,
            host=self.db_host,
            port=self.db_port,
            database=target_db,
            query={"charset": "utf8mb4"},
        )

    def get_monitored_logs_path(self) -> Path:
        """Resolve the default monitored logs directory relative to project root."""
        path = Path(self.monitored_logs_dir)
        if not path.is_absolute():
            path = (BASE_DIR / path).resolve()
        return path


@lru_cache
def get_settings() -> Settings:
    """Return cached Settings instance."""
    return Settings()
