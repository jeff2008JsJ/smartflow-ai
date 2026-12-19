"""add company_alert_configs, alert_delivery_logs, and asaas billing columns on subscriptions

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-19
"""
from alembic import op
import sqlalchemy as sa


revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("subscriptions", sa.Column("asaas_customer_id", sa.String(120), nullable=False, server_default=""))
    op.add_column("subscriptions", sa.Column("asaas_subscription_id", sa.String(120), nullable=False, server_default=""))
    op.add_column("subscriptions", sa.Column("billing_provider", sa.String(20), nullable=False, server_default=""))

    op.create_table(
        "company_alert_configs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("company_id", sa.Integer(), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, unique=True),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("email_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("email_recipients", sa.String(1000), nullable=False, server_default=""),
        sa.Column("whatsapp_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("whatsapp_provider", sa.String(30), nullable=False, server_default="webhook"),
        sa.Column("whatsapp_url", sa.String(500), nullable=False, server_default=""),
        sa.Column("whatsapp_phone", sa.String(40), nullable=False, server_default=""),
        sa.Column("whatsapp_phone_number_id", sa.String(80), nullable=False, server_default=""),
        sa.Column("whatsapp_token", sa.String(500), nullable=False, server_default=""),
        sa.Column("notify_nfe_divergence", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("notify_process_overdue", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("notify_process_due_soon", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("due_soon_days", sa.Integer(), nullable=False, server_default="2"),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_company_alert_configs_company_id", "company_alert_configs", ["company_id"], unique=True)

    op.create_table(
        "alert_delivery_logs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("company_id", sa.Integer(), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("event_type", sa.String(40), nullable=False),
        sa.Column("dedup_key", sa.String(160), nullable=False, server_default=""),
        sa.Column("channel", sa.String(20), nullable=False),
        sa.Column("recipient", sa.String(200), nullable=False, server_default=""),
        sa.Column("subject", sa.String(240), nullable=False, server_default=""),
        sa.Column("message", sa.Text(), nullable=False, server_default=""),
        sa.Column("status", sa.String(20), nullable=False, server_default="sent"),
        sa.Column("detail", sa.String(500), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_alert_delivery_logs_company_id", "alert_delivery_logs", ["company_id"])
    op.create_index("ix_alert_delivery_logs_dedup_key", "alert_delivery_logs", ["dedup_key"])


def downgrade() -> None:
    op.drop_index("ix_alert_delivery_logs_dedup_key", table_name="alert_delivery_logs")
    op.drop_index("ix_alert_delivery_logs_company_id", table_name="alert_delivery_logs")
    op.drop_table("alert_delivery_logs")
    op.drop_index("ix_company_alert_configs_company_id", table_name="company_alert_configs")
    op.drop_table("company_alert_configs")
    op.drop_column("subscriptions", "billing_provider")
    op.drop_column("subscriptions", "asaas_subscription_id")
    op.drop_column("subscriptions", "asaas_customer_id")
