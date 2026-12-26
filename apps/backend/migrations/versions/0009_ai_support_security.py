"""Create conversations, support, security, and audit tables

Revision ID: 0009_ai_support_security
Revises: 0008_ops_and_logistics
Create Date: 2026-12-25 13:45:00.000000

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0009_ai_support_security"
down_revision: str | Sequence[str] | None = "0008_ops_and_logistics"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "conversations",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=True),
        sa.Column(
            "status", sa.String(length=32), server_default=sa.text("'active'"), nullable=False
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('active', 'archived')", name=op.f("ck_conversations_valid_status")
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["twiggy.users.id"],
            name=op.f("fk_conversations_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_conversations")),
        schema="twiggy",
    )
    op.create_index(
        "ix_conversations_user_updated",
        "conversations",
        ["user_id", "updated_at"],
        unique=False,
        schema="twiggy",
    )
    op.create_table(
        "conversation_messages",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("conversation_id", sa.UUID(), nullable=False),
        sa.Column("role", sa.String(length=32), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("sequence_number", sa.Integer(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "role IN ('user', 'assistant', 'tool', 'system')",
            name=op.f("ck_conversation_messages_valid_role"),
        ),
        sa.CheckConstraint(
            "sequence_number >= 1", name=op.f("ck_conversation_messages_positive_sequence_number")
        ),
        sa.ForeignKeyConstraint(
            ["conversation_id"],
            ["twiggy.conversations.id"],
            name=op.f("fk_conversation_messages_conversation_id_conversations"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_conversation_messages")),
        sa.UniqueConstraint("conversation_id", "sequence_number", name="uq_conv_messages_conv_seq"),
        schema="twiggy",
    )
    op.create_index(
        "ix_conv_messages_conv_seq",
        "conversation_messages",
        ["conversation_id", "sequence_number"],
        unique=False,
        schema="twiggy",
    )
    op.create_table(
        "tool_execution_logs",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("conversation_id", sa.UUID(), nullable=True),
        sa.Column("message_id", sa.UUID(), nullable=True),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("tool_name", sa.String(length=64), nullable=False),
        sa.Column("request_id", sa.String(length=128), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=False),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("redacted_metadata", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('succeeded', 'failed', 'denied')",
            name=op.f("ck_tool_execution_logs_valid_status"),
        ),
        sa.CheckConstraint(
            "duration_ms >= 0", name=op.f("ck_tool_execution_logs_non_negative_duration")
        ),
        sa.ForeignKeyConstraint(
            ["conversation_id"],
            ["twiggy.conversations.id"],
            name=op.f("fk_tool_execution_logs_conversation_id_conversations"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["message_id"],
            ["twiggy.conversation_messages.id"],
            name=op.f("fk_tool_execution_logs_message_id_conversation_messages"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["twiggy.users.id"],
            name=op.f("fk_tool_execution_logs_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tool_execution_logs")),
        schema="twiggy",
    )
    op.create_index(
        "ix_tool_logs_conv_created",
        "tool_execution_logs",
        ["conversation_id", "created_at"],
        unique=False,
        schema="twiggy",
    )
    op.create_index(
        "ix_tool_logs_request_id",
        "tool_execution_logs",
        ["request_id"],
        unique=False,
        schema="twiggy",
    )
    op.create_table(
        "inference_usage",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("conversation_id", sa.UUID(), nullable=True),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("model_provider", sa.String(length=64), nullable=False),
        sa.Column("model_identifier", sa.String(length=128), nullable=False),
        sa.Column("input_tokens", sa.Integer(), nullable=True),
        sa.Column("output_tokens", sa.Integer(), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=False),
        sa.Column("cost_paise_exact", sa.Numeric(precision=14, scale=6), nullable=True),
        sa.Column("currency", sa.String(length=3), server_default=sa.text("'INR'"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "cost_paise_exact IS NULL OR cost_paise_exact >= 0",
            name=op.f("ck_inference_usage_non_negative_cost"),
        ),
        sa.CheckConstraint(
            "duration_ms >= 0", name=op.f("ck_inference_usage_non_negative_duration")
        ),
        sa.CheckConstraint(
            "input_tokens IS NULL OR input_tokens >= 0",
            name=op.f("ck_inference_usage_non_negative_input_tokens"),
        ),
        sa.CheckConstraint(
            "output_tokens IS NULL OR output_tokens >= 0",
            name=op.f("ck_inference_usage_non_negative_output_tokens"),
        ),
        sa.ForeignKeyConstraint(
            ["conversation_id"],
            ["twiggy.conversations.id"],
            name=op.f("fk_inference_usage_conversation_id_conversations"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["twiggy.users.id"],
            name=op.f("fk_inference_usage_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_inference_usage")),
        schema="twiggy",
    )
    op.create_index(
        "ix_inference_usage_user_created",
        "inference_usage",
        ["user_id", "created_at"],
        unique=False,
        schema="twiggy",
    )
    op.create_table(
        "support_tickets",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("order_id", sa.UUID(), nullable=True),
        sa.Column("issue_category", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=32), server_default=sa.text("'open'"), nullable=False),
        sa.Column(
            "priority", sa.String(length=32), server_default=sa.text("'medium'"), nullable=False
        ),
        sa.Column("assigned_operator_id", sa.UUID(), nullable=True),
        sa.Column("resolution", sa.Text(), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "priority IN ('low', 'medium', 'high', 'urgent')",
            name=op.f("ck_support_tickets_valid_priority"),
        ),
        sa.CheckConstraint(
            "status IN ('open', 'in_progress', 'resolved', 'closed')",
            name=op.f("ck_support_tickets_valid_status"),
        ),
        sa.ForeignKeyConstraint(
            ["assigned_operator_id"],
            ["twiggy.users.id"],
            name=op.f("fk_support_tickets_assigned_operator_id_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["order_id", "user_id"],
            ["twiggy.orders.id", "twiggy.orders.user_id"],
            name="fk_support_tickets_order_user",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["twiggy.users.id"],
            name=op.f("fk_support_tickets_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_support_tickets")),
        schema="twiggy",
    )
    op.create_index(
        "ix_support_tickets_user_status",
        "support_tickets",
        ["user_id", "status"],
        unique=False,
        schema="twiggy",
    )
    op.create_table(
        "support_ticket_events",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("ticket_id", sa.UUID(), nullable=False),
        sa.Column("actor_user_id", sa.UUID(), nullable=True),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["actor_user_id"],
            ["twiggy.users.id"],
            name=op.f("fk_support_ticket_events_actor_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["ticket_id"],
            ["twiggy.support_tickets.id"],
            name=op.f("fk_support_ticket_events_ticket_id_support_tickets"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_support_ticket_events")),
        schema="twiggy",
    )
    op.create_index(
        "ix_support_ticket_events_ticket_created",
        "support_ticket_events",
        ["ticket_id", "created_at"],
        unique=False,
        schema="twiggy",
    )
    op.create_table(
        "security_model_versions",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("version_tag", sa.String(length=64), nullable=False),
        sa.Column("threshold", sa.Numeric(precision=5, scale=4), nullable=False),
        sa.Column("metrics_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "threshold >= 0 AND threshold <= 1",
            name=op.f("ck_security_model_versions_valid_threshold"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_security_model_versions")),
        sa.UniqueConstraint("version_tag", name=op.f("uq_security_model_versions_version_tag")),
        schema="twiggy",
    )
    op.create_table(
        "security_incidents",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=True),
        sa.Column("restaurant_id", sa.String(length=32), nullable=True),
        sa.Column("source", sa.String(length=32), nullable=False),
        sa.Column("category", sa.String(length=64), nullable=False),
        sa.Column("severity", sa.String(length=16), nullable=False),
        sa.Column("detection_method", sa.String(length=64), nullable=False),
        sa.Column("model_version_id", sa.UUID(), nullable=True),
        sa.Column("risk_score", sa.Numeric(precision=5, scale=4), nullable=True),
        sa.Column(
            "review_status",
            sa.String(length=32),
            server_default=sa.text("'unreviewed'"),
            nullable=False,
        ),
        sa.Column("request_id", sa.String(length=128), nullable=True),
        sa.Column("redacted_metadata", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "review_status IN ('unreviewed', 'confirmed_benign', 'confirmed_malicious')",
            name=op.f("ck_security_incidents_valid_review_status"),
        ),
        sa.CheckConstraint(
            "severity IN ('low', 'medium', 'high', 'critical')",
            name=op.f("ck_security_incidents_valid_severity"),
        ),
        sa.CheckConstraint(
            "source IN ('user_input', 'restaurant_content', 'tool_argument', 'auth')",
            name=op.f("ck_security_incidents_valid_source"),
        ),
        sa.CheckConstraint(
            "risk_score IS NULL OR (risk_score >= 0 AND risk_score <= 1)",
            name=op.f("ck_security_incidents_valid_risk_score"),
        ),
        sa.ForeignKeyConstraint(
            ["model_version_id"],
            ["twiggy.security_model_versions.id"],
            name=op.f("fk_security_incidents_model_version_id_security_model_versions"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["restaurant_id"],
            ["twiggy.restaurants.id"],
            name=op.f("fk_security_incidents_restaurant_id_restaurants"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["twiggy.users.id"],
            name=op.f("fk_security_incidents_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_security_incidents")),
        schema="twiggy",
    )
    op.create_index(
        "ix_security_incidents_source_severity",
        "security_incidents",
        ["source", "severity", "created_at"],
        unique=False,
        schema="twiggy",
    )
    op.create_table(
        "account_risk_states",
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column(
            "restriction_level",
            sa.String(length=32),
            server_default=sa.text("'none'"),
            nullable=False,
        ),
        sa.Column(
            "risk_score",
            sa.Numeric(precision=5, scale=4),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column("last_incident_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "risk_score >= 0 AND risk_score <= 1",
            name=op.f("ck_account_risk_states_valid_risk_score"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["twiggy.users.id"],
            name=op.f("fk_account_risk_states_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("user_id", name=op.f("pk_account_risk_states")),
        schema="twiggy",
    )
    op.create_table(
        "audit_logs",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("actor_user_id", sa.UUID(), nullable=True),
        sa.Column("action", sa.String(length=64), nullable=False),
        sa.Column("resource_type", sa.String(length=64), nullable=False),
        sa.Column("resource_id", sa.String(length=128), nullable=False),
        sa.Column("request_id", sa.String(length=128), nullable=True),
        sa.Column("redacted_metadata", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["actor_user_id"],
            ["twiggy.users.id"],
            name=op.f("fk_audit_logs_actor_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_audit_logs")),
        schema="twiggy",
    )
    op.create_index(
        "ix_audit_logs_actor_created",
        "audit_logs",
        ["actor_user_id", "created_at"],
        unique=False,
        schema="twiggy",
    )
    op.create_index(
        "ix_audit_logs_resource",
        "audit_logs",
        ["resource_type", "resource_id"],
        unique=False,
        schema="twiggy",
    )


def downgrade() -> None:
    op.drop_index("ix_audit_logs_resource", table_name="audit_logs", schema="twiggy")
    op.drop_index("ix_audit_logs_actor_created", table_name="audit_logs", schema="twiggy")
    op.drop_table("audit_logs", schema="twiggy")
    op.drop_table("account_risk_states", schema="twiggy")
    op.drop_index(
        "ix_security_incidents_source_severity", table_name="security_incidents", schema="twiggy"
    )
    op.drop_table("security_incidents", schema="twiggy")
    op.drop_table("security_model_versions", schema="twiggy")
    op.drop_index(
        "ix_support_ticket_events_ticket_created",
        table_name="support_ticket_events",
        schema="twiggy",
    )
    op.drop_table("support_ticket_events", schema="twiggy")
    op.drop_index("ix_support_tickets_user_status", table_name="support_tickets", schema="twiggy")
    op.drop_table("support_tickets", schema="twiggy")
    op.drop_index("ix_inference_usage_user_created", table_name="inference_usage", schema="twiggy")
    op.drop_table("inference_usage", schema="twiggy")
    op.drop_index("ix_tool_logs_request_id", table_name="tool_execution_logs", schema="twiggy")
    op.drop_index("ix_tool_logs_conv_created", table_name="tool_execution_logs", schema="twiggy")
    op.drop_table("tool_execution_logs", schema="twiggy")
    op.drop_index("ix_conv_messages_conv_seq", table_name="conversation_messages", schema="twiggy")
    op.drop_table("conversation_messages", schema="twiggy")
    op.drop_index("ix_conversations_user_updated", table_name="conversations", schema="twiggy")
    op.drop_table("conversations", schema="twiggy")
