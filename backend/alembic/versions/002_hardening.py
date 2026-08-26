"""002_hardening

Revision ID: 002_hardening
Revises: 001_initial_schema
Create Date: 2026-08-26 00:00:00.000000

Security / hardening migration:
  - users.token_version column (JWT revocation, M-7)
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "002_hardening"
down_revision: Union[str, None] = "001_initial_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Token revocation counter (M-7) — all existing sessions remain valid (ver=0)
    op.add_column(
        "users",
        sa.Column("token_version", sa.Integer(), nullable=False, server_default="0"),
    )
    op.create_index("ix_users_token_version", "users", ["token_version"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_users_token_version", table_name="users")
    op.drop_column("users", "token_version")
