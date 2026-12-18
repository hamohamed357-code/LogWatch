# LogWatch — Real-Time Log Monitoring & Alerting System

LogWatch is a local log monitoring, recurring error aggregation, rule-based anomaly detection, and alerting platform built with Python, FastAPI, SQLAlchemy, Watchdog, MySQL 8.0+, and Chart.js.

![LogWatch Overview Dashboard](screenshots/dashboard.png)

## Overview

LogWatch continuously monitors `.log` and `.txt` files, incrementally parses newly appended lines without duplicating previously processed entries, normalizes variable tokens to group recurring failures, evaluates statistical sliding-window rules to detect anomalies, generates actionable alerts, and streams live updates to a dark-themed observability dashboard over Server-Sent Events (SSE).

All monitored files, log entries, error patterns, anomalies, alerts, rules, and application settings are persisted in **MySQL 8.0+**.

## Key Features

- **Incremental Multi-File Monitoring:** Combines `watchdog` filesystem events with a resilient polling fallback, tracks byte offsets (`last_read_position`) across restarts, detects log rotation/truncation via header hashes, and handles missing or unreadable files gracefully.
- **Automatic Severity Classification & Categorization:** Parses structured and unstructured log lines, detecting `DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL`, and `UNKNOWN` levels across common formats (`ERROR`, `[ERROR]`, `Error:`, `FATAL`, `WARN`, etc.).
- **Recurring Error Pattern Aggregation:** Normalizes variable tokens (IDs, IP addresses, UUIDs, hex strings, timestamps) to group identical failures into `ErrorPattern` records without collapsing distinct errors.
- **Rule-Based Statistical Anomaly Detection:** Evaluates sliding time windows and thresholds persisted in `monitoring_rules`:
  - `CRITICAL_EVENT` — Immediate detection on `CRITICAL` / `FATAL` entries.
  - `ERROR_SPIKE` — High volume of `ERROR`/`CRITICAL` entries within a configured window.
  - `WARNING_SPIKE` — Surge in `WARNING` entries within a configured window.
  - `REPEATED_ERROR` — Same normalized error repeating above threshold within a window.
  - `SUSPICIOUS_ACTIVITY` — Repeated authentication failures, unauthorized access, or security warnings.
  - `ERROR_THRESHOLD` — Cumulative error threshold per monitored file.
- **Alert Lifecycle & Optional Email Notifications:** Generates deduplicated alerts with cooldown support, severity/type filtering, acknowledgment (`Acknowledge` / `Acknowledge All`), archiving/cleanup, and optional SMTP notifications.
- **Live Observability Dashboard & Search API:** Multi-page UI (`/`, `/logs`, `/errors`, `/alerts`, `/anomalies`, `/files`, `/settings`) with real-time SSE streaming, Chart.js visualizations, and keyword/severity/file/time-range filtering.

## Technology Stack

- **Backend:** Python 3.11+, FastAPI, Uvicorn, SQLAlchemy 2.0, Pydantic v2, pydantic-settings, Watchdog, python-dotenv
- **Database:** MySQL 8.0+, PyMySQL
- **Frontend:** Jinja2 templates, HTML5, CSS3, Vanilla JavaScript, Chart.js 4, Server-Sent Events (SSE)
- **Testing:** Pytest, HTTPX (`fastapi.testclient`)

## Architecture

```text
LogWatch/
├── app/
│   ├── main.py                  # FastAPI app factory, lifespan startup/shutdown, HTML routes
│   ├── api/routes/              # REST API endpoints (dashboard, logs, errors, alerts, anomalies, files, settings) + SSE
│   ├── core/
│   │   ├── config.py            # Typed Settings loaded from .env / environment variables
│   │   └── logging_config.py    # Application logging setup
│   ├── database/
│   │   ├── database.py          # SQLAlchemy engine, pooling, session & health check
│   │   ├── init_db.py           # Auto database/table creation & default rule seeding
│   │   └── models.py            # ORM models (7 tables)
│   ├── schemas/                 # Pydantic request/response schemas
│   ├── services/
│   │   ├── file_monitor.py      # Watchdog observer + polling loop with byte-offset tracking
│   │   ├── log_parser.py        # Severity extraction, categorization & message normalization
│   │   ├── log_processor.py     # Ingestion pipeline, deduplication & SSE broadcaster
│   │   ├── error_detector.py    # ErrorPattern aggregation
│   │   ├── anomaly_detector.py  # Sliding-window rule evaluation
│   │   ├── alert_manager.py     # Alert generation, cooldowns, ack/archive & optional SMTP
│   │   └── statistics.py        # Time-series and KPI dashboard queries
│   ├── static/                  # CSS & page JS controllers
│   └── templates/               # Jinja2 HTML views
├── monitored_logs/              # Sample .log files monitored by default
├── scripts/init_database.sql    # Optional manual MySQL initialization script
├── tests/                       # Unit and MySQL integration tests
├── screenshots/                 # Captured dashboard screenshot
├── .env.example                 # Safe placeholder environment configuration
├── pytest.ini
├── requirements.txt
├── run.py                       # Pre-flight MySQL check + Uvicorn launcher
└── start.bat                    # Windows launcher
```

### MySQL Schema Summary

- `monitored_files` — Tracked paths, active flags, `last_read_position`, header hash for rotation detection, and status.
- `log_entries` — Parsed entries with timestamp, severity, category, raw/normalized messages, byte offset, and unique `dedup_key`.
- `error_patterns` — Aggregated recurring error signatures per file with `occurrence_count`, `first_seen`, and `last_seen`.
- `anomalies` — Detected rule violations linked to monitored files and optional error patterns.
- `alerts` — Generated alerts with severity, acknowledgment timestamps, and archive state.
- `monitoring_rules` — Thresholds, sliding time windows (seconds), and enable/disable toggles.
- `app_settings` — Runtime configuration (poll interval, retention, alert cooldown, batch size).

## Prerequisites

- **Python 3.11+**
- **MySQL 8.0+ Server** running locally (e.g., Windows service `MySQL80` on port `3306`)

## Installation and Setup

### 1. Clone and Create a Virtual Environment

```powershell
git clone https://github.com/hamohamed357-code/LogWatch.git
cd LogWatch
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

*(On Linux/macOS: `source venv/bin/activate`)*

### 2. Configure MySQL and Environment Variables

Copy `.env.example` to `.env` and fill in your local MySQL credentials (never commit `.env`):

```powershell
Copy-Item .env.example .env
```

Example `.env` configuration (matches `.env.example`):

```ini
# MySQL Database Configuration (Required)
DB_HOST=localhost
DB_PORT=3306
DB_NAME=logwatch_db
DB_USER=root
DB_PASSWORD=your_password

# Separate MySQL Database for Automated Tests (Never point tests to logwatch_db)
DB_TEST_NAME=logwatch_test_db

# Application Server Settings
APP_HOST=127.0.0.1
APP_PORT=8000
APP_LOG_LEVEL=INFO
MONITOR_INTERVAL_SECONDS=2.0
MONITORED_LOGS_DIR=./monitored_logs

# Optional Email Alert Notifications (SMTP) - App works fully with SMTP_ENABLED=false
SMTP_ENABLED=false
SMTP_HOST=
SMTP_PORT=587
SMTP_USE_TLS=true
SMTP_USER=
SMTP_PASSWORD=
SMTP_FROM=
SMTP_TO=
```

On startup, LogWatch automatically creates `logwatch_db` and its tables if the configured MySQL user has `CREATE DATABASE` privileges. Alternatively, you can run `scripts/init_database.sql` manually against MySQL.

### 3. Run the Application

```bash
python run.py
```

Or on Windows:

```bat
start.bat
```

Open **http://127.0.0.1:8000** in your browser. Health status is exposed at `GET /api/health`.

## Testing

The test suite uses the separate `DB_TEST_NAME` MySQL database (`logwatch_test_db` by default) so development data in `logwatch_db` is untouched. Ensure MySQL 8.0+ is running and `.env` is configured, then run:

```bash
pytest -v
```

*(Pure unit tests in `tests/test_log_parser.py` and connection error handling run without an active MySQL instance; database-backed integration tests require a running MySQL server and skip cleanly with setup diagnostics if MySQL is unreachable.)*
