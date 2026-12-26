"""Security incident, risk state, model version, and audit log ORM models."""

from __future__ import annotations

import uuid
from datetime import datetime

from app.infrastructure.database.base import APP_SCHEMA, Base
from app.infrastructure.database.enums import (
    SecurityIncidentSource,
    SecurityReviewStatus,
    SecuritySeverity,
)
from app.infrastructure.database.mixins import CreatedAtMixin, TimestampMixin, sql_enum_values
from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column


class SecurityModelVersion(CreatedAtMixin, Base):
    """Registered Twiggy Shield classifier metadata (optional Phase 08 module)."""

    __tablename__ = "security_model_versions"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    version_tag: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    threshold: Mapped[float] = mapped_column(Numeric(5, 4), nullable=False)
    metrics_json: Mapped[dict[str, object] | None] = mapped_column(JSONB, nullable=True)

    __table_args__ = (CheckConstraint("threshold >= 0 AND threshold <= 1", name="valid_threshold"),)


class SecurityIncident(CreatedAtMixin, Base):
    """Security incident separating user-input vs untrusted restaurant-content origins."""

    __tablename__ = "security_incidents"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{APP_SCHEMA}.users.id", ondelete="SET NULL"),
        nullable=True,
    )
    restaurant_id: Mapped[str | None] = mapped_column(
        String(32),
        ForeignKey(f"{APP_SCHEMA}.restaurants.id", ondelete="SET NULL"),
        nullable=True,
    )
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    category: Mapped[str] = mapped_column(String(64), nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    detection_method: Mapped[str] = mapped_column(String(64), nullable=False)
    model_version_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{APP_SCHEMA}.security_model_versions.id", ondelete="SET NULL"),
        nullable=True,
    )
    risk_score: Mapped[float | None] = mapped_column(Numeric(5, 4), nullable=True)
    review_status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default=SecurityReviewStatus.UNREVIEWED.value,
        server_default=text(f"'{SecurityReviewStatus.UNREVIEWED.value}'"),
    )
    request_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    redacted_metadata: Mapped[dict[str, object] | None] = mapped_column(JSONB, nullable=True)

    __table_args__ = (
        CheckConstraint(
            f"source IN ({sql_enum_values(SecurityIncidentSource)})",
            name="valid_source",
        ),
        CheckConstraint(
            f"severity IN ({sql_enum_values(SecuritySeverity)})",
            name="valid_severity",
        ),
        CheckConstraint(
            f"review_status IN ({sql_enum_values(SecurityReviewStatus)})",
            name="valid_review_status",
        ),
        CheckConstraint(
            "risk_score IS NULL OR (risk_score >= 0 AND risk_score <= 1)",
            name="valid_risk_score",
        ),
        Index("ix_security_incidents_source_severity", "source", "severity", "created_at"),
    )


class AccountRiskState(TimestampMixin, Base):
    """Per-user advisory risk state (never auto-suspended by a single ML prediction)."""

    __tablename__ = "account_risk_states"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{APP_SCHEMA}.users.id", ondelete="CASCADE"),
        primary_key=True,
    )
    restriction_level: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="none",
        server_default=text("'none'"),
    )
    risk_score: Mapped[float] = mapped_column(
        Numeric(5, 4),
        nullable=False,
        default=0,
        server_default=text("0"),
    )
    last_incident_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    __table_args__ = (
        CheckConstraint("risk_score >= 0 AND risk_score <= 1", name="valid_risk_score"),
    )


class AuditLog(CreatedAtMixin, Base):
    """Append-only security and administrative audit trail."""

    __tablename__ = "audit_logs"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{APP_SCHEMA}.users.id", ondelete="SET NULL"),
        nullable=True,
    )
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    resource_type: Mapped[str] = mapped_column(String(64), nullable=False)
    resource_id: Mapped[str] = mapped_column(String(128), nullable=False)
    request_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    redacted_metadata: Mapped[dict[str, object] | None] = mapped_column(JSONB, nullable=True)

    __table_args__ = (
        Index("ix_audit_logs_actor_created", "actor_user_id", "created_at"),
        Index("ix_audit_logs_resource", "resource_type", "resource_id"),
    )
