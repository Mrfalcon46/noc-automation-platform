"""002_hardening

Revision ID: 002_hardening
Revises: 001_initial_schema
Create Date: 2026-08-26 00:00:00.000000

Security / hardening migration:
  - users.token_version column (JWT revocation, M-7)
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "002_hardening"
down_revision: str | None = "001_initial_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Token revocation counter (M-7) — all existing sessions remain valid (ver=0)
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "users" in inspector.get_table_names():
        columns = [c["name"] for c in inspector.get_columns("users")]
        if "token_version" not in columns:
            op.add_column(
                "users",
                sa.Column("token_version", sa.Integer(), nullable=False, server_default="0"),
            )
        indexes = [i["name"] for i in inspector.get_indexes("users")]
        if "ix_users_token_version" not in indexes:
            op.create_index("ix_users_token_version", "users", ["token_version"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_users_token_version", table_name="users")
    op.drop_column("users", "token_version")
