@echo off
setlocal EnableDelayedExpansion

echo ============================================================
echo   LogWatch - Log Monitoring ^& Alert System
echo ============================================================

cd /d "%~dp0"

REM 1. Check Python installation
where python >nul 2>&1
if %ERRORLEVEL% NEQ 0 (
    echo [ERROR] Python is not found in PATH. Please install Python 3.11+ and add it to PATH.
    pause
    exit /b 1
)

for /f "tokens=*" %%i in ('python --version') do set PY_VER=%%i
echo [OK] Found %PY_VER%

REM 2. Create virtual environment if missing
if not exist "venv\Scripts\python.exe" (
    echo [INFO] Creating virtual environment in .\venv ...
    python -m venv venv
    if %ERRORLEVEL% NEQ 0 (
        echo [ERROR] Failed to create virtual environment.
        pause
        exit /b 1
    )
)

REM 3. Activate virtual environment
call "venv\Scripts\activate.bat"
if %ERRORLEVEL% NEQ 0 (
    echo [ERROR] Failed to activate virtual environment.
    pause
    exit /b 1
)

REM 4. Install dependencies if FastAPI/PyMySQL are missing
python -c "import fastapi, pymysql, watchdog, sqlalchemy" >nul 2>&1
if %ERRORLEVEL% NEQ 0 (
    echo [INFO] Installing Python dependencies from requirements.txt ...
    pip install --upgrade pip
    pip install -r requirements.txt
    if %ERRORLEVEL% NEQ 0 (
        echo [ERROR] Dependency installation failed.
        pause
        exit /b 1
    )
) else (
    echo [OK] Dependencies already installed.
)

REM 5. Check .env configuration
if not exist ".env" (
    echo [WARNING] .env file not found.
    if exist ".env.example" (
        copy ".env.example" ".env" >nul
        echo [INFO] Created .env from .env.example. Please edit .env with your MySQL password and re-run start.bat.
    ) else (
        echo [ERROR] .env and .env.example are both missing.
    )
    pause
    exit /b 1
)

REM 6 & 7. Initialize MySQL database and start LogWatch
echo [INFO] Initializing MySQL database and launching LogWatch at http://127.0.0.1:8000 ...
python run.py
if %ERRORLEVEL% NEQ 0 (
    echo [ERROR] LogWatch exited with an error. Check MySQL service and .env credentials above.
    pause
    exit /b 1
)

endlocal
