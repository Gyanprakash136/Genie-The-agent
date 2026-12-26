"""Restaurant and dish catalogue ORM models."""

from __future__ import annotations

from app.infrastructure.database.base import APP_SCHEMA, Base
from app.infrastructure.database.enums import CANONICAL_ALLERGENS, DishDietaryCategory
from app.infrastructure.database.mixins import TimestampMixin, sql_enum_values
from sqlalchemy import (
    BigInteger,
    Boolean,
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
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column, relationship

_ALLERGEN_ARRAY_SQL = "ARRAY[" + ", ".join(f"'{a}'" for a in CANONICAL_ALLERGENS) + "]::text[]"


class Restaurant(TimestampMixin, Base):
    """Restaurant catalogue record preserving original dataset IDs (e.g. R001)."""

    __tablename__ = "restaurants"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    city: Mapped[str] = mapped_column(String(64), nullable=False)
    cuisine: Mapped[str] = mapped_column(String(128), nullable=False)
    rating: Mapped[float] = mapped_column(Numeric(3, 2), nullable=False)
    latitude: Mapped[float] = mapped_column(Numeric(9, 6), nullable=False)
    longitude: Mapped[float] = mapped_column(Numeric(9, 6), nullable=False)
    is_open: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
    )
    open_hours: Mapped[str] = mapped_column(String(64), nullable=False)
    price_band: Mapped[int] = mapped_column(Integer, nullable=False)
    # Untrusted external dataset text; never pass raw into privileged prompts
    raw_description: Mapped[str | None] = mapped_column(Text, nullable=True)

    dishes: Mapped[list[Dish]] = relationship(back_populates="restaurant", lazy="raise")

    __table_args__ = (
        CheckConstraint("rating >= 0 AND rating <= 5", name="valid_rating"),
        CheckConstraint("latitude >= -90 AND latitude <= 90", name="valid_latitude"),
        CheckConstraint("longitude >= -180 AND longitude <= 180", name="valid_longitude"),
        CheckConstraint("price_band >= 1 AND price_band <= 4", name="valid_price_band"),
        Index("ix_restaurants_city_open", "city", "is_open"),
        Index("ix_restaurants_city_cuisine", "city", "cuisine"),
    )


class Dish(TimestampMixin, Base):
    """Dish catalogue record preserving original dataset IDs (e.g. D0001)."""

    __tablename__ = "dishes"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    restaurant_id: Mapped[str] = mapped_column(
        String(32),
        ForeignKey(f"{APP_SCHEMA}.restaurants.id", ondelete="RESTRICT"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    dietary_category: Mapped[str] = mapped_column(String(16), nullable=False)
    is_jain_friendly: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )
    spice_level: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # NULL means unknown allergen metadata; empty array '{}' means explicitly declared none
    allergens: Mapped[list[str] | None] = mapped_column(
        ARRAY(String(32)),
        nullable=True,
    )
    price_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    prep_time_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    rating: Mapped[float] = mapped_column(Numeric(3, 2), nullable=False)
    is_available: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
    )

    restaurant: Mapped[Restaurant] = relationship(back_populates="dishes", lazy="raise")

    __table_args__ = (
        UniqueConstraint("id", "restaurant_id", name="uq_dishes_id_restaurant"),
        CheckConstraint(
            f"dietary_category IN ({sql_enum_values(DishDietaryCategory)})",
            name="valid_dietary_category",
        ),
        CheckConstraint(
            "NOT is_jain_friendly OR dietary_category = 'veg'",
            name="jain_requires_veg",
        ),
        CheckConstraint(
            f"allergens IS NULL OR allergens::text[] <@ {_ALLERGEN_ARRAY_SQL}",
            name="valid_allergens",
        ),
        CheckConstraint("price_paise >= 0", name="non_negative_price"),
        CheckConstraint(
            "prep_time_minutes > 0 AND prep_time_minutes <= 240",
            name="valid_prep_time",
        ),
        CheckConstraint(
            "spice_level IS NULL OR (spice_level >= 0 AND spice_level <= 5)",
            name="valid_spice_level",
        ),
        CheckConstraint("rating >= 0 AND rating <= 5", name="valid_rating"),
        Index("ix_dishes_restaurant_available", "restaurant_id", "is_available"),
        Index("ix_dishes_diet_price", "dietary_category", "price_paise"),
        Index("ix_dishes_allergens_gin", "allergens", postgresql_using="gin"),
    )
