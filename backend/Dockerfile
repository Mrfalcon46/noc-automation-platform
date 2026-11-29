# ── Stage 1: Builder — Compile C extensions (psycopg2, bcrypt, etc.) ─────
FROM python:3.11-slim AS builder

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    libpq-dev \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /build

COPY requirements.lock .
RUN pip install --no-cache-dir --upgrade pip && \
    pip wheel --no-cache-dir --require-hashes --wheel-dir /wheels -r requirements.lock


# ── Stage 2: Runtime — Minimal production image ─────────────────────────
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

# Runtime-only system dependencies:
#   libpq5      — PostgreSQL client library (psycopg2 runtime)
#   openssh-client — SSH client for Netmiko network automation
RUN apt-get update && apt-get install -y --no-install-recommends \
    libpq5 \
    openssh-client \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install pre-built wheels from builder stage (no compiler needed)
COPY --from=builder /wheels /tmp/wheels
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir /tmp/wheels/* && \
    rm -rf /tmp/wheels

# Copy application code
COPY . .

# Install the package for CLI entrypoint (contract C7)
# This makes the `noc` CLI binary available system-wide
RUN pip install --no-cache-dir --no-deps .

# Create non-root user for security
RUN addgroup --system noc && adduser --system --ingroup noc noc
USER noc

# Default command (overridden per service in docker-compose.yml)
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--loop", "uvloop", "--proxy-headers", "--forwarded-allow-ips=*"]
