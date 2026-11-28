"""004_phase1_credential_security

Revision ID: 004_phase1_credential_security
Revises: 003_evolution_schema
Create Date: 2026-11-28 00:00:00.000000

Phase 1 Security Hardening:
  - audit_logs table (append-only security audit trail, actor_id ON DELETE SET NULL)
  - devices: review_state, ssh_host_key_fingerprint (Text), ssh_host_key_type,
             ssh_host_key_status, ssh_host_key_pending_fingerprint, ssh_host_key_pending_type
  - device_groups: is_default_cred_eligible
  - credentials: allowed_vendors
  - config_jobs: credential_id (FK credentials.id ON DELETE SET NULL)
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "004_phase1_credential_security"
down_revision: str | None = "003_evolution_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "audit_logs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("actor_id", sa.Integer(), nullable=True),
        sa.Column("actor_email", sa.String(length=255), nullable=False),
        sa.Column("action", sa.String(length=100), nullable=False),
        sa.Column("target_type", sa.String(length=50), nullable=False),
        sa.Column("target_id", sa.String(length=100), nullable=True),
        sa.Column("outcome", sa.String(length=20), nullable=False, server_default="success"),
        sa.Column("details", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["actor_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_audit_logs_actor_id", "audit_logs", ["actor_id"])
    op.create_index("ix_audit_logs_actor_email", "audit_logs", ["actor_email"])
    op.create_index("ix_audit_logs_action", "audit_logs", ["action"])
    op.create_index("ix_audit_logs_target_type", "audit_logs", ["target_type"])
    op.create_index("ix_audit_logs_target_id", "audit_logs", ["target_id"])
    op.create_index("ix_audit_logs_created_at", "audit_logs", ["created_at"])

    op.add_column("credentials", sa.Column("allowed_vendors", sa.JSON(), nullable=True))
    op.add_column(
        "device_groups",
        sa.Column("is_default_cred_eligible", sa.Boolean(), nullable=False, server_default=sa.false()),
    )

    op.add_column(
        "devices",
        sa.Column("review_state", sa.String(length=30), nullable=False, server_default="approved"),
    )
    op.create_index("ix_devices_review_state", "devices", ["review_state"])
    op.add_column("devices", sa.Column("ssh_host_key_fingerprint", sa.Text(), nullable=True))
    op.add_column("devices", sa.Column("ssh_host_key_type", sa.String(length=64), nullable=True))
    op.add_column(
        "devices",
        sa.Column("ssh_host_key_status", sa.String(length=20), nullable=False, server_default="unverified"),
    )
    op.add_column("devices", sa.Column("ssh_host_key_pending_fingerprint", sa.Text(), nullable=True))
    op.add_column("devices", sa.Column("ssh_host_key_pending_type", sa.String(length=64), nullable=True))

    with op.batch_alter_table("config_jobs") as batch_op:
        batch_op.add_column(sa.Column("credential_id", sa.Integer(), nullable=True))
        batch_op.create_foreign_key(
            "fk_config_jobs_credential_id",
            "credentials",
            ["credential_id"],
            ["id"],
            ondelete="SET NULL",
        )


def downgrade() -> None:
    with op.batch_alter_table("config_jobs") as batch_op:
        batch_op.drop_constraint("fk_config_jobs_credential_id", type_="foreignkey")
        batch_op.drop_column("credential_id")

    op.drop_column("devices", "ssh_host_key_pending_type")
    op.drop_column("devices", "ssh_host_key_pending_fingerprint")
    op.drop_column("devices", "ssh_host_key_status")
    op.drop_column("devices", "ssh_host_key_type")
    op.drop_column("devices", "ssh_host_key_fingerprint")
    op.drop_index("ix_devices_review_state", table_name="devices")
    op.drop_column("devices", "review_state")

    op.drop_column("device_groups", "is_default_cred_eligible")
    op.drop_column("credentials", "allowed_vendors")

    op.drop_index("ix_audit_logs_created_at", table_name="audit_logs")
    op.drop_index("ix_audit_logs_target_id", table_name="audit_logs")
    op.drop_index("ix_audit_logs_target_type", table_name="audit_logs")
    op.drop_index("ix_audit_logs_action", table_name="audit_logs")
    op.drop_index("ix_audit_logs_actor_email", table_name="audit_logs")
    op.drop_index("ix_audit_logs_actor_id", table_name="audit_logs")
    op.drop_table("audit_logs")
