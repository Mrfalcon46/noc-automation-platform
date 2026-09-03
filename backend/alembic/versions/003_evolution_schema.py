"""003_evolution_schema

Revision ID: 003_evolution_schema
Revises: 002_hardening
Create Date: 2026-08-29 00:00:00.000000

Evolution API isolated database schema:
  - CREATE SCHEMA IF NOT EXISTS evolution
"""
from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "003_evolution_schema"
down_revision: str | None = "002_hardening"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Dedicated schema for Evolution WhatsApp API Prisma migrations (PostgreSQL only)
    bind = op.get_bind()
    if bind.dialect.name != "sqlite":
        try:
            op.execute("CREATE SCHEMA IF NOT EXISTS evolution")
        except Exception:
            pass


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "sqlite":
        op.execute("DROP SCHEMA IF EXISTS evolution CASCADE")
