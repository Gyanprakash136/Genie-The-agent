"""Identity, profile, address, access token, and restaurant membership ORM models."""

from __future__ import annotations

import uuid
from datetime import datetime

from app.infrastructure.database.base import APP_SCHEMA, Base
from app.infrastructure.database.enums import (
    CANONICAL_ALLERGENS,
    AccountStatus,
    AccountType,
    DietType,
    MembershipRole,
    MembershipStatus,
    TokenType,
    UserRole,
)
from app.infrastructure.database.mixins import CreatedAtMixin, TimestampMixin, sql_enum_values
from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

_ALLERGEN_ARRAY_SQL = "ARRAY[" + ", ".join(f"'{a}'" for a in CANONICAL_ALLERGENS) + "]::text[]"


class User(TimestampMixin, Base):
    """Internal user identity mapped from Supabase Auth or evaluation tokens."""

    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    supabase_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        unique=True,
        nullable=True,
    )
    account_type: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
    )
    account_status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default=AccountStatus.ACTIVE.value,
        server_default=text(f"'{AccountStatus.ACTIVE.value}'"),
    )
    role: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default=UserRole.CUSTOMER.value,
        server_default=text(f"'{UserRole.CUSTOMER.value}'"),
    )

    profile: Mapped[UserProfile | None] = relationship(
        back_populates="user",
        uselist=False,
        lazy="raise",
    )
    addresses: Mapped[list[Address]] = relationship(
        back_populates="user",
        lazy="raise",
    )
    access_tokens: Mapped[list[AccessToken]] = relationship(
        back_populates="user",
        lazy="raise",
    )

    __table_args__ = (
        CheckConstraint(
            f"account_type IN ({sql_enum_values(AccountType)})",
            name="valid_account_type",
        ),
        CheckConstraint(
            f"account_status IN ({sql_enum_values(AccountStatus)})",
            name="valid_account_status",
        ),
        CheckConstraint(
            f"role IN ({sql_enum_values(UserRole)})",
            name="valid_role",
        ),
        CheckConstraint(
            "(account_type = 'registered' AND supabase_user_id IS NOT NULL) "
            "OR (account_type = 'evaluation' AND supabase_user_id IS NULL)",
            name="subject_matches_account_type",
        ),
        CheckConstraint(
            "account_type != 'evaluation' OR role = 'CUSTOMER'",
            name="eval_user_customer_only",
        ),
    )


class UserProfile(TimestampMixin, Base):
    """Persistent dietary, allergen, city, and default budget profile."""

    __tablename__ = "user_profiles"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{APP_SCHEMA}.users.id", ondelete="CASCADE"),
        primary_key=True,
    )
    diet: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default=DietType.VEG.value,
        server_default=text(f"'{DietType.VEG.value}'"),
    )
    restricted_allergens: Mapped[list[str]] = mapped_column(
        ARRAY(String(32)),
        nullable=False,
        default=list,
        server_default=text("'{}'::text[]"),
    )
    unverified_allergens: Mapped[list[str]] = mapped_column(
        ARRAY(String(64)),
        nullable=False,
        default=list,
        server_default=text("'{}'::text[]"),
    )
    default_budget_paise: Mapped[int | None] = mapped_column(
        BigInteger,
        nullable=True,
    )
    city: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
    )
    version: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        server_default=text("1"),
    )

    user: Mapped[User] = relationship(back_populates="profile", lazy="raise")

    __table_args__ = (
        CheckConstraint(
            f"diet IN ({sql_enum_values(DietType)})",
            name="valid_diet",
        ),
        CheckConstraint(
            f"restricted_allergens::text[] <@ {_ALLERGEN_ARRAY_SQL}",
            name="valid_restricted_allergens",
        ),
        CheckConstraint(
            "cardinality(unverified_allergens) <= 32",
            name="bounded_unverified_allergens",
        ),
        CheckConstraint(
            "default_budget_paise IS NULL OR default_budget_paise >= 0",
            name="non_negative_budget",
        ),
        CheckConstraint("version >= 1", name="positive_version"),
    )


class Address(TimestampMixin, Base):
    """Customer delivery address with validated coordinates and single-default invariant."""

    __tablename__ = "addresses"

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
    label: Mapped[str] = mapped_column(String(64), nullable=False)
    address_line_1: Mapped[str] = mapped_column(String(255), nullable=False)
    address_line_2: Mapped[str | None] = mapped_column(String(255), nullable=True)
    landmark: Mapped[str | None] = mapped_column(String(128), nullable=True)
    city: Mapped[str] = mapped_column(String(64), nullable=False)
    postal_code: Mapped[str | None] = mapped_column(String(16), nullable=True)
    latitude: Mapped[float] = mapped_column(Numeric(9, 6), nullable=False)
    longitude: Mapped[float] = mapped_column(Numeric(9, 6), nullable=False)
    is_default: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )

    user: Mapped[User] = relationship(back_populates="addresses", lazy="raise")

    __table_args__ = (
        CheckConstraint(
            "latitude >= -90 AND latitude <= 90",
            name="valid_latitude",
        ),
        CheckConstraint(
            "longitude >= -180 AND longitude <= 180",
            name="valid_longitude",
        ),
        Index(
            "uq_addresses_one_default_per_user",
            "user_id",
            unique=True,
            postgresql_where=text("is_default = true"),
        ),
        Index("ix_addresses_user_city", "user_id", "city"),
    )


class AccessToken(CreatedAtMixin, Base):
    """Hashed opaque bearer token record for MCP and evaluation access."""

    __tablename__ = "access_tokens"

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
    token_digest: Mapped[str] = mapped_column(
        String(128),
        unique=True,
        nullable=False,
    )
    token_type: Mapped[str] = mapped_column(String(32), nullable=False)
    label: Mapped[str | None] = mapped_column(String(100), nullable=True)
    scopes: Mapped[list[str]] = mapped_column(
        ARRAY(String(64)),
        nullable=False,
        default=list,
        server_default=text("'{}'::text[]"),
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    user: Mapped[User] = relationship(back_populates="access_tokens", lazy="raise")

    __table_args__ = (
        CheckConstraint(
            f"token_type IN ({sql_enum_values(TokenType)})",
            name="valid_token_type",
        ),
        CheckConstraint("expires_at > created_at", name="expires_after_creation"),
        Index("ix_access_tokens_user_id", "user_id"),
        Index(
            "ix_access_tokens_active_expires",
            "expires_at",
            postgresql_where=text("revoked_at IS NULL"),
        ),
    )


class RestaurantMembership(TimestampMixin, Base):
    """Authorization mapping between operator users and restaurants."""

    __tablename__ = "restaurant_memberships"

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
    restaurant_id: Mapped[str] = mapped_column(
        String(32),
        ForeignKey(f"{APP_SCHEMA}.restaurants.id", ondelete="CASCADE"),
        nullable=False,
    )
    membership_role: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default=MembershipStatus.ACTIVE.value,
        server_default=text(f"'{MembershipStatus.ACTIVE.value}'"),
    )

    __table_args__ = (
        UniqueConstraint("user_id", "restaurant_id", name="uq_restaurant_memberships_user_rest"),
        CheckConstraint(
            f"membership_role IN ({sql_enum_values(MembershipRole)})",
            name="valid_membership_role",
        ),
        CheckConstraint(
            f"status IN ({sql_enum_values(MembershipStatus)})",
            name="valid_membership_status",
        ),
        Index("ix_restaurant_memberships_restaurant", "restaurant_id", "status"),
    )
