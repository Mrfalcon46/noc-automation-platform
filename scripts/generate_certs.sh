#!/usr/bin/env bash
set -euo pipefail

# Generate self-signed TLS certificate and private key for Nginx (M6).
# Usage: bash scripts/generate_certs.sh [SERVER_IP_OR_HOSTNAME]

TARGET="${1:-$(hostname -I 2>/dev/null | awk '{print $1}' || echo 'localhost')}"
CERT_DIR="certs"
FULLCHAIN="${CERT_DIR}/fullchain.pem"
PRIVKEY="${CERT_DIR}/privkey.pem"

mkdir -p "${CERT_DIR}"

if [[ "${TARGET}" =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
    SAN="DNS:localhost,IP:127.0.0.1,IP:${TARGET}"
else
    SAN="DNS:localhost,IP:127.0.0.1,DNS:${TARGET}"
fi

openssl req -x509 -nodes -newkey rsa:2048 -days 365 \
    -keyout "${PRIVKEY}" \
    -out "${FULLCHAIN}" \
    -subj "/CN=${TARGET}/O=NOC Automation Platform" \
    -addext "subjectAltName=${SAN}"

chmod 600 "${PRIVKEY}"
chmod 644 "${FULLCHAIN}"
echo "[OK] Generated TLS cert (${FULLCHAIN}) and key (${PRIVKEY}) with SAN=${SAN}"
