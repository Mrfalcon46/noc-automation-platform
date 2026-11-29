"""Add pending_new_ip and rejected_sync_ip to devices for sync IP review actions.

Revision ID: 005_sync_review_ip_fields
Revises: 004_phase1_credential_security
Create Date: 2026-11-29 11:10:00.000000
"""

from alembic import op
import sqlalchemy as sa

revision = "005_sync_review_ip_fields"
down_revision = "004_phase1_credential_security"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("devices", sa.Column("pending_new_ip", sa.String(length=45), nullable=True))
    op.add_column("devices", sa.Column("rejected_sync_ip", sa.String(length=45), nullable=True))


def downgrade() -> None:
    op.drop_column("devices", "rejected_sync_ip")
    op.drop_column("devices", "pending_new_ip")
