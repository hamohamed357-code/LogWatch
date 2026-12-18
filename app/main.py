"""FastAPI application entrypoint, lifespan management, and HTML dashboard routes."""

import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncGenerator, Optional

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy.exc import SQLAlchemyError

from app.api.routes import alerts, anomalies, dashboard, errors, files, logs, settings
from app.core.config import get_settings
from app.core.logging_config import setup_logging
from app.database.database import dispose_database
from app.database.init_db import DatabaseInitializationError, initialize_database
from app.services.file_monitor import file_monitor_service

logger = logging.getLogger(__name__)

APP_DIR = Path(__file__).resolve().parent
TEMPLATES_DIR = APP_DIR / "templates"
STATIC_DIR = APP_DIR / "static"


def create_app(
    database_name: Optional[str] = None,
    start_monitor: bool = True,
) -> FastAPI:
    """Create and configure the LogWatch FastAPI application."""

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncGenerator[None, None]:
        cfg = get_settings()
        setup_logging(level=cfg.app_log_level)

        try:
            initialize_database(settings=cfg, database_name=database_name, seed=True)
        except DatabaseInitializationError as exc:
            logger.critical("\n%s", exc)
            raise

        if start_monitor:
            try:
                file_monitor_service.register_default_directory()
            except Exception as exc:
                logger.warning("Could not auto-register default monitored_logs directory: %s", exc)
            file_monitor_service.start()

        logger.info(
            "LogWatch started at http://%s:%d (MySQL DB: %s)",
            cfg.app_host,
            cfg.app_port,
            database_name or cfg.db_name,
        )
        try:
            yield
        finally:
            if start_monitor:
                file_monitor_service.stop()
            dispose_database()
            logger.info("LogWatch shut down cleanly.")

    application = FastAPI(
        title="LogWatch – Log Monitoring & Alert System",
        description="Local real-time log monitoring, recurring error tracking, anomaly detection, and alerting backed by MySQL.",
        version="1.0.0",
        lifespan=lifespan,
    )

    STATIC_DIR.mkdir(parents=True, exist_ok=True)
    (STATIC_DIR / "css").mkdir(parents=True, exist_ok=True)
    (STATIC_DIR / "js").mkdir(parents=True, exist_ok=True)
    (STATIC_DIR / "images").mkdir(parents=True, exist_ok=True)
    TEMPLATES_DIR.mkdir(parents=True, exist_ok=True)

    application.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
    templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

    # Global SQLAlchemy exception handler for graceful API responses on transient DB errors
    @application.exception_handler(SQLAlchemyError)
    async def sqlalchemy_exception_handler(_request: Request, exc: SQLAlchemyError) -> JSONResponse:
        logger.error("Database operation failed: %s", exc)
        return JSONResponse(
            status_code=503,
            content={
                "detail": "MySQL database temporarily unavailable. Verify MySQL Server is running and credentials are valid."
            },
        )

    # Register API routers
    application.include_router(dashboard.router)
    application.include_router(logs.router)
    application.include_router(errors.router)
    application.include_router(alerts.router)
    application.include_router(anomalies.router)
    application.include_router(files.router)
    application.include_router(settings.router)

    # HTML Dashboard Page Routes
    def _render(request: Request, template_name: str, active_page: str, title: str) -> HTMLResponse:
        return templates.TemplateResponse(
            request=request,
            name=template_name,
            context={"active_page": active_page, "page_title": title},
        )

    @application.get("/", response_class=HTMLResponse)
    def page_overview(request: Request) -> HTMLResponse:
        return _render(request, "index.html", "overview", "Overview Dashboard")

    @application.get("/logs", response_class=HTMLResponse)
    def page_logs(request: Request) -> HTMLResponse:
        return _render(request, "logs.html", "logs", "Live Logs")

    @application.get("/errors", response_class=HTMLResponse)
    def page_errors(request: Request) -> HTMLResponse:
        return _render(request, "errors.html", "errors", "Errors & Recurring Patterns")

    @application.get("/alerts", response_class=HTMLResponse)
    def page_alerts(request: Request) -> HTMLResponse:
        return _render(request, "alerts.html", "alerts", "Alerts")

    @application.get("/anomalies", response_class=HTMLResponse)
    def page_anomalies(request: Request) -> HTMLResponse:
        return _render(request, "anomalies.html", "anomalies", "Detected Anomalies")

    @application.get("/files", response_class=HTMLResponse)
    def page_files(request: Request) -> HTMLResponse:
        return _render(request, "files.html", "files", "Monitored Files")

    @application.get("/settings", response_class=HTMLResponse)
    def page_settings(request: Request) -> HTMLResponse:
        return _render(request, "settings.html", "settings", "Settings & Rules")

    return application


app = create_app()
