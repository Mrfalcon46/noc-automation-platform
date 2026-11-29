"""Add credential_id column to config_templates to match ORM model.

Revision ID: 007_config_templates_credential_id
Revises: 006_backup_encrypted_raw
Create Date: 2026-11-29 13:25:00.000000
"""

import sqlalchemy as sa

from alembic import op

revision = "007_config_templates_credential_id"
down_revision = "006_backup_encrypted_raw"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("config_templates") as batch_op:
        batch_op.add_column(sa.Column("credential_id", sa.Integer(), nullable=True))
        batch_op.create_foreign_key(
            "fk_config_templates_credential_id",
            "credentials",
            ["credential_id"],
            ["id"],
            ondelete="SET NULL",
        )


def downgrade() -> None:
    with op.batch_alter_table("config_templates") as batch_op:
        batch_op.drop_constraint("fk_config_templates_credential_id", type_="foreignkey")
        batch_op.drop_column("credential_id")
