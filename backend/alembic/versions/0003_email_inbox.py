"""add email_inbox_configs and email_ingest_logs tables

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-09
"""
from alembic import op
import sqlalchemy as sa


revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "email_inbox_configs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("company_id", sa.Integer(), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, unique=True),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("imap_host", sa.String(200), nullable=False, server_default=""),
        sa.Column("imap_port", sa.Integer(), nullable=False, server_default="993"),
        sa.Column("imap_use_ssl", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("imap_username", sa.String(200), nullable=False, server_default=""),
        sa.Column("imap_password", sa.String(300), nullable=False, server_default=""),
        sa.Column("imap_folder", sa.String(120), nullable=False, server_default="INBOX"),
        sa.Column("subject_filter", sa.String(120), nullable=False, server_default=""),
        sa.Column("allowed_senders", sa.String(500), nullable=False, server_default=""),
        sa.Column("poll_interval_minutes", sa.Integer(), nullable=False, server_default="5"),
        sa.Column("auto_validate_nfe", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("workbook_document_id", sa.Integer(), sa.ForeignKey("documents.id", ondelete="SET NULL"), nullable=True),
        sa.Column("webhook_token", sa.String(80), nullable=False, unique=True),
        sa.Column("last_polled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.String(500), nullable=False, server_default=""),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_email_inbox_configs_company_id", "email_inbox_configs", ["company_id"], unique=True)
    op.create_index("ix_email_inbox_configs_webhook_token", "email_inbox_configs", ["webhook_token"], unique=True)

    op.create_table(
        "email_ingest_logs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("company_id", sa.Integer(), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("source", sa.String(20), nullable=False, server_default="imap"),
        sa.Column("message_uid", sa.String(200), nullable=False, server_default=""),
        sa.Column("sender", sa.String(200), nullable=False, server_default=""),
        sa.Column("subject", sa.String(300), nullable=False, server_default=""),
        sa.Column("attachments_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("document_ids", sa.JSON(), nullable=False),
        sa.Column("nfe_results", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(30), nullable=False, server_default="processed"),
        sa.Column("detail", sa.String(500), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_email_ingest_logs_company_id", "email_ingest_logs", ["company_id"])
    op.create_index("ix_email_ingest_logs_message_uid", "email_ingest_logs", ["message_uid"])


def downgrade() -> None:
    op.drop_index("ix_email_ingest_logs_message_uid", table_name="email_ingest_logs")
    op.drop_index("ix_email_ingest_logs_company_id", table_name="email_ingest_logs")
    op.drop_table("email_ingest_logs")
    op.drop_index("ix_email_inbox_configs_webhook_token", table_name="email_inbox_configs")
    op.drop_index("ix_email_inbox_configs_company_id", table_name="email_inbox_configs")
    op.drop_table("email_inbox_configs")
