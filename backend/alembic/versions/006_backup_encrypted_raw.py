"""Add raw_config_encrypted column to config_backups for H3 secret redaction.

Revision ID: 006_backup_encrypted_raw
Revises: 005_sync_review_ip_fields
Create Date: 2026-11-29 11:52:00.000000
"""

import sqlalchemy as sa

from alembic import op

revision = "006_backup_encrypted_raw"
down_revision = "005_sync_review_ip_fields"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("config_backups", sa.Column("raw_config_encrypted", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("config_backups", "raw_config_encrypted")
