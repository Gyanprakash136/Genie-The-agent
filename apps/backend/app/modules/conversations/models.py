"""AI conversation, message ordering, tool execution log, and inference usage ORM models."""

from __future__ import annotations

import uuid
from decimal import Decimal

from app.infrastructure.database.base import APP_SCHEMA, Base
from app.infrastructure.database.enums import ConversationStatus, MessageRole, ToolExecutionStatus
from app.infrastructure.database.mixins import CreatedAtMixin, TimestampMixin, sql_enum_values
from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column


class Conversation(TimestampMixin, Base):
    """Customer conversation session with Genie."""

    __tablename__ = "conversations"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{APP_SCHEMA}.users.id", ondelete="CASCADE"),
        nullable=False,
    )
    title: Mapped[str | None] = mapped_column(String(200), nullable=True)
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default=ConversationStatus.ACTIVE.value,
        server_default=text(f"'{ConversationStatus.ACTIVE.value}'"),
    )
    agent_state: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        default="IDLE",
        server_default=text("'IDLE'"),
    )
    state_metadata: Mapped[dict[str, object] | None] = mapped_column(
        JSONB,
        nullable=True,
    )
    turn_version: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        server_default=text("1"),
    )

    __table_args__ = (
        CheckConstraint(
            f"status IN ({sql_enum_values(ConversationStatus)})",
            name="valid_status",
        ),
        Index("ix_conversations_user_updated", "user_id", "updated_at"),
    )


class ConversationMessage(CreatedAtMixin, Base):
    """Ordered conversation message log with unique sequence per conversation."""

    __tablename__ = "conversation_messages"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{APP_SCHEMA}.conversations.id", ondelete="CASCADE"),
        nullable=False,
    )
    role: Mapped[str] = mapped_column(String(32), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    sequence_number: Mapped[int] = mapped_column(Integer, nullable=False)

    __table_args__ = (
        UniqueConstraint(
            "conversation_id",
            "sequence_number",
            name="uq_conv_messages_conv_seq",
        ),
        CheckConstraint(
            f"role IN ({sql_enum_values(MessageRole)})",
            name="valid_role",
        ),
        CheckConstraint("sequence_number >= 1", name="positive_sequence_number"),
        Index("ix_conv_messages_conv_seq", "conversation_id", "sequence_number"),
    )


class ToolExecutionLog(CreatedAtMixin, Base):
    """Sanitized telemetry for MCP and agent tool invocations."""

    __tablename__ = "tool_execution_logs"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    conversation_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{APP_SCHEMA}.conversations.id", ondelete="SET NULL"),
        nullable=True,
    )
    message_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{APP_SCHEMA}.conversation_messages.id", ondelete="SET NULL"),
        nullable=True,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{APP_SCHEMA}.users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    tool_name: Mapped[str] = mapped_column(String(64), nullable=False)
    request_id: Mapped[str] = mapped_column(String(128), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    redacted_metadata: Mapped[dict[str, object] | None] = mapped_column(JSONB, nullable=True)

    __table_args__ = (
        CheckConstraint(
            f"status IN ({sql_enum_values(ToolExecutionStatus)})",
            name="valid_status",
        ),
        CheckConstraint("duration_ms >= 0", name="non_negative_duration"),
        Index("ix_tool_logs_conv_created", "conversation_id", "created_at"),
        Index("ix_tool_logs_request_id", "request_id"),
    )


class InferenceUsage(CreatedAtMixin, Base):
    """Token and fractional-paise inference cost accounting per LLM turn."""

    __tablename__ = "inference_usage"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    conversation_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{APP_SCHEMA}.conversations.id", ondelete="SET NULL"),
        nullable=True,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{APP_SCHEMA}.users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    model_provider: Mapped[str] = mapped_column(String(64), nullable=False)
    model_identifier: Mapped[str] = mapped_column(String(128), nullable=False)
    input_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    output_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    # Exact fractional paise (up to 6 decimal places) when known; NULL if unknown
    cost_paise_exact: Mapped[Decimal | None] = mapped_column(Numeric(14, 6), nullable=True)
    currency: Mapped[str] = mapped_column(
        String(3),
        nullable=False,
        default="INR",
        server_default=text("'INR'"),
    )

    __table_args__ = (
        CheckConstraint(
            "input_tokens IS NULL OR input_tokens >= 0",
            name="non_negative_input_tokens",
        ),
        CheckConstraint(
            "output_tokens IS NULL OR output_tokens >= 0",
            name="non_negative_output_tokens",
        ),
        CheckConstraint("duration_ms >= 0", name="non_negative_duration"),
        CheckConstraint(
            "cost_paise_exact IS NULL OR cost_paise_exact >= 0",
            name="non_negative_cost",
        ),
        Index("ix_inference_usage_user_created", "user_id", "created_at"),
    )
