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

# Ensure strong SECRET_KEY / ENCRYPTION_KEY / DB_PASSWORD / REDIS_PASSWORD / FLOWER_PASSWORD (C-2)
echo "[*] Ensuring strong secrets in .env..."
if [ -x "backend/.venv/bin/python" ]; then
    backend/.venv/bin/python scripts/generate_secrets.py || true
else
    python3 scripts/generate_secrets.py || true
fi

# Safely read DB_USER and DB_NAME from .env without sourcing (dotenv values like APP_NAME may be unquoted)
DB_USER="$(grep -E '^DB_USER=' .env | tail -n1 | cut -d= -f2- | tr -d '"' | tr -d "'" | tr -d '\r' || true)"
DB_NAME="$(grep -E '^DB_NAME=' .env | tail -n1 | cut -d= -f2- | tr -d '"' | tr -d "'" | tr -d '\r' || true)"
DB_USER="${DB_USER:-noc_admin}"
DB_NAME="${DB_NAME:-noc_platform}"

# Generate self-signed TLS certificates if missing (M6)
HOST_IP="$(hostname -I 2>/dev/null | awk '{print $1}' || echo 'localhost')"
if [ ! -f "certs/fullchain.pem" ] || [ ! -f "certs/privkey.pem" ]; then
    echo "[*] TLS certs missing — generating self-signed certificate for ${HOST_IP}..."
    bash scripts/generate_certs.sh "${HOST_IP}"
fi

# Build and start Docker services (init-container `migrate` runs alembic upgrade head)
echo "[*] Pulling and building Docker images..."
docker compose up -d --build

echo "[*] Waiting for PostgreSQL to be ready (max 60s)..."
MAX_WAIT=20
COUNT=0
until docker compose exec -T db pg_isready -U "${DB_USER}" -d "${DB_NAME}" > /dev/null 2>&1; do
    COUNT=$((COUNT + 1))
    if [ "${COUNT}" -ge "${MAX_WAIT}" ]; then
        echo "[ERROR] PostgreSQL did not become ready within 60s."
        exit 1
    fi
    echo "  - Waiting for database socket (${COUNT}/${MAX_WAIT})..."
    sleep 3
done

echo "[*] Initializing production operational defaults..."
docker compose exec -T backend python scripts/init_production.py

echo "==================================================="
echo "[OK] NOC Automation Platform is LIVE & Operational!"
echo "  - Web Dashboard:    https://${HOST_IP} (or https://localhost)"
echo "  - OpenAPI Docs:     https://localhost/api/docs (DEBUG=true only)"
echo "==================================================="
