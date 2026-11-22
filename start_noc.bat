@echo off
setlocal enabledelayedexpansion

echo ===================================================
echo     NOC Automation Platform - Single Command Launcher
echo ===================================================

:: Check if .env exists
if not exist .env (
    echo [*] No .env found. Generating from .env.example...
    copy .env.example .env
    echo [!] Generated default .env file. Please review your secrets.
)

:: Ensure strong SECRET_KEY / ENCRYPTION_KEY (C-2)
echo [*] Ensuring strong secrets in .env...
if exist backend\.venv\Scripts\python.exe (
    backend\.venv\Scripts\python.exe scripts\generate_secrets.py
) else (
    python scripts\generate_secrets.py 2>nul
)

:: Check Docker
docker --version >nul 2>&1
if %ERRORLEVEL% NEQ 0 (
    echo [!] Docker is not installed or not running in PATH.
    echo [*] Starting local standalone development mode instead...
    cd backend
    start cmd /k "call .venv\Scripts\activate.bat && uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload"
    cd ..\frontend
    start cmd /k "npm run dev -- --host 0.0.0.0 --port 3000"
    cd ..
    echo [OK] Started Backend (http://localhost:8000) and Frontend (http://localhost:3000)
    goto :end
)

echo [*] Building and launching full container stack...
docker compose up -d --build

echo [*] Waiting for database to become healthy...
timeout /t 10 /nobreak >nul

echo [*] Running database migrations...
docker compose exec backend alembic upgrade head

echo [*] Initializing production operational defaults...
docker compose exec backend python scripts/init_production.py

echo.
echo ===================================================
echo [OK] NOC Automation Platform is LIVE!
echo  - Frontend Web UI:  http://localhost
echo  - Backend API Docs: http://localhost/api/docs
echo  - WhatsApp Gateway: http://localhost:8080
echo ===================================================

:end
endlocal
pause
