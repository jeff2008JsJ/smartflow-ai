"""Persist NF-e reply history and carrier pickups.

Revision ID: 0005
Revises: 0004
"""
from alembic import op
import sqlalchemy as sa

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def company_id():
    return sa.Column("company_id", sa.Integer(), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False)


def created_at():
    return sa.Column("created_at", sa.DateTime(timezone=True), nullable=False)


def upgrade() -> None:
    op.add_column("company_alert_configs", sa.Column("notify_pickup_overdue", sa.Boolean(), nullable=False, server_default=sa.true()))
    op.add_column("company_alert_configs", sa.Column("pickup_sla_hours", sa.Integer(), nullable=False, server_default="24"))
    op.create_table(
        "nfe_validations",
        sa.Column("id", sa.Integer(), primary_key=True),
        company_id(),
        sa.Column("document_id", sa.Integer(), sa.ForeignKey("documents.id", ondelete="SET NULL")),
        sa.Column("filename", sa.String(255), nullable=False),
        sa.Column("result", sa.JSON(), nullable=False),
        sa.Column("pickup_data", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(30), nullable=False),
        created_at(),
    )
    op.create_table(
        "nfe_email_replies",
        sa.Column("id", sa.Integer(), primary_key=True),
        company_id(),
        sa.Column("validation_id", sa.Integer(), sa.ForeignKey("nfe_validations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("action", sa.String(20), nullable=False),
        sa.Column("recipients", sa.JSON(), nullable=False),
        sa.Column("subject", sa.String(240), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("delivery", sa.String(20), nullable=False),
        created_at(),
    )
    op.create_table(
        "carriers",
        sa.Column("id", sa.Integer(), primary_key=True),
        company_id(),
        sa.Column("name", sa.String(180), nullable=False),
        sa.Column("cnpj", sa.String(20), nullable=False),
        sa.Column("contact", sa.String(120), nullable=False),
        sa.Column("email", sa.String(254), nullable=False),
        sa.Column("phone", sa.String(40), nullable=False),
    )
    op.create_table(
        "carrier_pickups",
        sa.Column("id", sa.Integer(), primary_key=True),
        company_id(),
        sa.Column("carrier_id", sa.Integer(), sa.ForeignKey("carriers.id", ondelete="SET NULL")),
        sa.Column("validation_id", sa.Integer(), sa.ForeignKey("nfe_validations.id", ondelete="SET NULL"), unique=True),
        sa.Column("reference", sa.String(240), nullable=False),
        sa.Column("origin", sa.String(240), nullable=False),
        sa.Column("destination", sa.String(240), nullable=False),
        sa.Column("volumes", sa.Integer()),
        sa.Column("weight_kg", sa.Float()),
        sa.Column("requested_on", sa.Date(), nullable=False),
        sa.Column("expected_on", sa.Date()),
        sa.Column("collected_on", sa.Date()),
        sa.Column("protocol", sa.String(120), nullable=False),
        sa.Column("notes", sa.Text(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("status_changed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("tracking_token", sa.String(64), unique=True),
        sa.Column("carrier_token", sa.String(64), unique=True),
        created_at(),
    )
    op.create_table(
        "pickup_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        company_id(),
        sa.Column("pickup_id", sa.Integer(), sa.ForeignKey("carrier_pickups.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("detail", sa.Text(), nullable=False),
        sa.Column("public_status", sa.String(20)),
        sa.Column("proof_name", sa.String(255), nullable=False),
        sa.Column("stored_name", sa.String(255), nullable=False),
        created_at(),
    )
    for table in ("nfe_validations", "nfe_email_replies", "carriers", "carrier_pickups", "pickup_events"):
        op.create_index(f"ix_{table}_company_id", table, ["company_id"])
    op.create_index("ix_nfe_email_replies_validation_id", "nfe_email_replies", ["validation_id"])
    op.create_index("ix_carrier_pickups_expected_on", "carrier_pickups", ["expected_on"])
    op.create_index("ix_pickup_events_pickup_id", "pickup_events", ["pickup_id"])


def downgrade() -> None:
    for table in ("pickup_events", "carrier_pickups", "carriers", "nfe_email_replies", "nfe_validations"):
        op.drop_table(table)
    op.drop_column("company_alert_configs", "notify_pickup_overdue")
    op.drop_column("company_alert_configs", "pickup_sla_hours")
