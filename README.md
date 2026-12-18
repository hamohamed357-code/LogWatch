# LogWatch – Log Monitoring & Alert System

LogWatch is a local, real-time log monitoring, error pattern aggregation, rule-based anomaly detection, and alerting system built with **Python 3.11+**, **FastAPI**, **SQLAlchemy**, **Watchdog**, **MySQL 8.0+**, and **Chart.js**.

All monitored files, parsed log entries, recurring error patterns, anomalies, alerts, rules, and settings are persisted exclusively in **MySQL**.

---

## Features

- **Continuous Multi-File Monitoring**: Uses `watchdog` plus a resilient polling fallback to tail `.log` and `.txt` files in real time, persist byte read offsets across restarts, and handle truncation/file rotation and missing/deleted files gracefully.
- **Automatic Severity Detection**: Classifies entries into `DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL`, and `UNKNOWN` across varied formats (`ERROR`, `[ERROR]`, `Error:`, `FATAL`, `WARN`, etc.).
- **Recurring Error Grouping**: Normalizes variable tokens (IDs, IPs, UUIDs, hex values, timestamps) to group identical recurring failures into `ErrorPattern` records without collapsing unrelated errors.
- **Rule-Based Statistical Anomaly Detection**:
  - `CRITICAL_EVENT`: Immediate detection on `CRITICAL` / `FATAL` entries.
  - `ERROR_SPIKE`: High volume of `ERROR`/`CRITICAL` entries inside a configurable time window.
  - `WARNING_SPIKE`: Unusual surge in `WARNING` entries inside a configurable time window.
  - `REPEATED_ERROR`: Same normalized error repeating above threshold within a time window.
  - `SUSPICIOUS_ACTIVITY`: Repeated failed logins, unauthorized access, or security warnings.
  - `ERROR_THRESHOLD`: Cumulative error threshold per monitored file.
- **Alert System**: Automatic alert generation with severity/type filtering, acknowledgment (`Acknowledge` / `Acknowledge All`), archiving/cleanup, and optional SMTP email notifications.
- **Search, Filtering & Pagination**: Case-insensitive keyword search combined with severity, source file, category, and date/time range filters.
- **Dark Observability Dashboard**: Interactive dark-themed UI with live Server-Sent Events (SSE) updates and Chart.js visualizations (Severity Distribution, Errors Over Time, Alerts Over Time, Top Recurring Errors).

---

## Technologies Used

- **Backend**: Python 3.11+, FastAPI, Uvicorn, SQLAlchemy 2.0, Pydantic v2, Watchdog, python-dotenv
- **Database**: MySQL 8.0+, PyMySQL
- **Frontend**: HTML5, CSS3, Vanilla JavaScript, Chart.js 4
- **Testing**: Pytest, HTTPX

---

## Architecture & Project Structure

```text
LogWatch/
├── app/
│   ├── main.py                  # FastAPI entrypoint, lifespan, HTML routes
│   ├── api/routes/              # REST API + SSE stream endpoints
│   ├── core/                    # Settings (.env) & logging config
│   ├── database/                # MySQL engine, ORM models, auto-initializer
│   ├── schemas/                 # Pydantic request/response schemas
│   ├── services/                # Parser, monitor, detectors, alerts, stats
│   ├── static/                  # Dark-theme CSS & frontend JS controllers
│   └── templates/               # Jinja2 HTML pages
├── monitored_logs/              # Sample .log files monitored out of the box
├── scripts/init_database.sql    # Manual MySQL 8.0+ SQL initialization script
├── tests/                       # Pytest unit & MySQL integration tests
├── .env.example
├── pytest.ini
├── requirements.txt
├── run.py
└── start.bat
```

---

## Prerequisites & Setup (Windows 11)

### 1. Python 3.11+

Verify Python is installed:

```powershell
python --version
```

### 2. MySQL 8.0+ Installation (Windows 11)

1. Download **MySQL Installer for Windows** from [dev.mysql.com](https://dev.mysql.com/downloads/installer/) (MySQL Server 8.0 or newer).
2. Run the installer, choose **Server only** (or Developer Default), and configure the `MySQL80` Windows service on port `3306`.
3. Ensure the `MySQL80` service is running (from an elevated PowerShell or Services panel):

```powershell
Start-Service MySQL80
Get-Service MySQL80
```

### 3. Create MySQL User & Databases (Optional Manual Step)

LogWatch automatically creates `logwatch_db` on startup if the configured MySQL user has `CREATE DATABASE` privileges. You can also initialize both the main database and the test database manually:

```powershell
& "C:\Program Files\MySQL\MySQL Server 8.0\bin\mysql.exe" -u root -p < scripts\init_database.sql
```

Or create a dedicated MySQL user:

```sql
CREATE USER 'logwatch_user'@'localhost' IDENTIFIED BY 'StrongPassword123!';
GRANT ALL PRIVILEGES ON logwatch_db.* TO 'logwatch_user'@'localhost';
GRANT ALL PRIVILEGES ON logwatch_test_db.* TO 'logwatch_user'@'localhost';
FLUSH PRIVILEGES;
```

### 4. Configure `.env`

Copy `.env.example` to `.env` and set your MySQL credentials:

```powershell
Copy-Item .env.example .env
```

Edit `.env`:

```ini
DB_HOST=localhost
DB_PORT=3306
DB_NAME=logwatch_db
DB_USER=root
DB_PASSWORD=your_mysql_password
DB_TEST_NAME=logwatch_test_db
```

### 5. Install Dependencies

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

---

## Launching the Application

### Option A: Using `start.bat` (Recommended on Windows)

Double-click `start.bat` or run it from Command Prompt / PowerShell:

```bat
start.bat
```

### Option B: Manual Launch

```powershell
.\venv\Scripts\Activate.ps1
python run.py
```

Open your browser to:

**http://127.0.0.1:8000**

---

## Usage Guide

- **Adding Monitored Files**: Open **Monitored Files** (`/files`), enter a `.log`/`.txt` file path or a directory path, choose whether to read from the beginning, and click **Add to Monitor**.
- **Alert Rules & Thresholds**: Open **Settings** (`/settings`) to tune `ERROR_SPIKE`, `WARNING_SPIKE`, `REPEATED_ERROR`, `CRITICAL_EVENT`, `SUSPICIOUS_ACTIVITY`, and `ERROR_THRESHOLD` thresholds and time windows (in seconds).
- **Anomaly Detection**: All detections are deterministic, statistical, and rule-based over sliding time windows persisted in MySQL.

---

## Database Schema Overview

- `monitored_files`: Registered file paths, active state, byte `last_read_position`, header hash for rotation detection, status.
- `log_entries`: Parsed entries with timestamp, severity, category, raw/normalized messages, offset, and unique `dedup_key`.
- `error_patterns`: Aggregated recurring error signatures per file with `occurrence_count`, `first_seen`, `last_seen`, and status.
- `anomalies`: Rule-based anomaly events linked to monitored files and optional patterns.
- `alerts`: Generated alerts with severity, acknowledgment status/timestamp, and archive flag.
- `monitoring_rules`: Configurable thresholds, windows, and enabled toggles.
- `app_settings`: Persistent application settings (poll interval, alert retention, cooldown, batch size).

---

## Running Automated Tests

Automated tests use a **separate MySQL database** (`logwatch_test_db`, configured via `DB_TEST_NAME` in `.env`) and never touch `logwatch_db`.

Ensure MySQL is running and `.env` is configured, then run:

```powershell
.\venv\Scripts\Activate.ps1
pytest
```
