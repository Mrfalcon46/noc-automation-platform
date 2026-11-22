#!/usr/bin/env bash
set -euo pipefail

echo "==================================================="
echo "    NOC Automation Platform - Linux Launcher"
echo "==================================================="

# Check for .env file
if [ ! -f .env ]; then
    echo "[*] No .env found. Copying from .env.example..."
    cp .env.example .env
    echo "[!] Generated default .env file. Please review your secrets."
fi

# Ensure strong SECRET_KEY / ENCRYPTION_KEY (C-2)
echo "[*] Ensuring strong secrets in .env..."
if [ -x "backend/.venv/bin/python" ]; then
    backend/.venv/bin/python scripts/generate_secrets.py || true
else
    python3 scripts/generate_secrets.py || true
fi

# Build and start Docker services
echo "[*] Pulling and building Docker images..."
docker compose up -d --build

echo "[*] Waiting for PostgreSQL to be ready..."
until docker compose exec -T db pg_isready -U "${DB_USER:-noc_admin}" -d "${DB_NAME:-noc_platform}" > /dev/null 2>&1; do
    echo "  - Waiting for database socket..."
    sleep 3
done

echo "[*] Running database migrations..."
docker compose exec -T backend alembic upgrade head

echo "[*] Initializing production operational defaults..."
docker compose exec -T backend python scripts/init_production.py

echo "==================================================="
echo "[OK] NOC Automation Platform is LIVE & Operational!"
echo "  - Web Dashboard:    http://$(hostname -I | awk '{print $1}') (or http://localhost)"
echo "  - OpenAPI Docs:     http://localhost/api/docs"
echo "  - WhatsApp Gateway: http://localhost:8080"
echo "==================================================="
