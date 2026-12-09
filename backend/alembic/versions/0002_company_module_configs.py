"""add company_module_configs table

Revision ID: 0002_company_module_configs
Revises: 0001_initial_schema
Create Date: 2026-12-08 00:00:00.000000
"""
from alembic import op
import sqlalchemy as sa

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "company_module_configs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("company_id", sa.Integer(), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, unique=True),
        sa.Column("enabled_modules", sa.JSON(), nullable=False),
        sa.Column("nfe_config", sa.JSON(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_company_module_configs_company_id", "company_module_configs", ["company_id"], unique=True)


def downgrade() -> None:
    op.drop_index("ix_company_module_configs_company_id", table_name="company_module_configs")
    op.drop_table("company_module_configs")
