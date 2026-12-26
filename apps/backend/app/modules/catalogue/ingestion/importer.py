"""Transactional batched PostgreSQL ingestion with idempotent conflict handling."""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.modules.catalogue.ingestion.schemas import RawDishRecord, RawRestaurantRecord
from app.modules.catalogue.ingestion.validator import (
    EXPECTED_DISH_COUNT,
    EXPECTED_RESTAURANT_COUNT,
    ValidatedDataset,
)
from app.modules.catalogue.models import Dish, Restaurant
from sqlalchemy import func, select, text, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

VALIDATION_SCHEMA_VERSION = "1.0.0"
NORMALIZATION_VERSION = "1.0.0"


@dataclass
class ImportSummary:
    dry_run: bool
    sync_mode: bool
    batch_size: int
    restaurants_inserted: int
    restaurants_unchanged: int
    restaurants_updated: int
    restaurants_conflicting: int
    dishes_inserted: int
    dishes_unchanged: int
    dishes_updated: int
    dishes_conflicting: int
    db_restaurant_count: int
    db_dish_count: int
    batch_count: int
    db_insert_ms: float
    total_ms: float
    conflicts: list[dict[str, str]]


def _restaurant_values(r: RawRestaurantRecord) -> dict[str, Any]:
    return {
        "id": r.id,
        "name": r.name,
        "city": r.city,
        "cuisine": r.cuisine,
        "rating": r.rating,
        "latitude": r.lat,
        "longitude": r.lng,
        "is_open": r.is_open,
        "open_hours": r.open_hours,
        "price_band": r.price_band,
        "raw_description": r.description,
    }


def _dish_values(d: RawDishRecord) -> dict[str, Any]:
    return {
        "id": d.id,
        "restaurant_id": d.restaurant_id,
        "name": d.name,
        "dietary_category": d.veg_type,
        "is_jain_friendly": d.jain_friendly,
        "spice_level": d.spice_level,
        "allergens": d.allergens,
        "price_paise": d.price_paise,
        "prep_time_minutes": d.prep_minutes,
        "rating": d.rating,
        "is_available": True,
    }


def _restaurant_matches(existing: Restaurant, target: RawRestaurantRecord) -> bool:
    return (
        existing.name == target.name
        and existing.city == target.city
        and existing.cuisine == target.cuisine
        and abs(float(existing.rating) - target.rating) < 1e-6
        and abs(float(existing.latitude) - target.lat) < 1e-6
        and abs(float(existing.longitude) - target.lng) < 1e-6
        and existing.is_open == target.is_open
        and existing.open_hours == target.open_hours
        and existing.price_band == target.price_band
        and existing.raw_description == target.description
    )


def _dish_matches(existing: Dish, target: RawDishRecord) -> bool:
    return (
        existing.restaurant_id == target.restaurant_id
        and existing.name == target.name
        and existing.dietary_category == target.veg_type
        and existing.is_jain_friendly == target.jain_friendly
        and existing.spice_level == target.spice_level
        and existing.allergens == target.allergens
        and existing.price_paise == target.price_paise
        and existing.prep_time_minutes == target.prep_minutes
        and abs(float(existing.rating) - target.rating) < 1e-6
    )


async def ensure_migrations_current(session: AsyncSession) -> None:
    """Verify that the twiggy schema and alembic_version exist before seeding."""
    res = await session.execute(text("SELECT version_num FROM twiggy.alembic_version"))
    versions = [row[0] for row in res.fetchall()]
    if not versions:
        raise RuntimeError(
            "Database schema is not migrated (twiggy.alembic_version is empty). "
            "Run `alembic upgrade head` first."
        )


async def ingest_dataset(
    session: AsyncSession,
    dataset: ValidatedDataset,
    *,
    batch_size: int = 500,
    dry_run: bool = False,
    sync_mode: bool = False,
) -> ImportSummary:
    """Atomically import validated restaurants and dishes into PostgreSQL."""
    if not dataset.is_valid:
        raise ValueError(
            f"Cannot ingest invalid dataset ({len(dataset.findings)} validation findings)."
        )
    if batch_size < 1:
        raise ValueError("batch_size must be >= 1.")

    t_start = time.monotonic()
    await ensure_migrations_current(session)

    existing_rest_rows = (await session.execute(select(Restaurant))).scalars().all()
    existing_rest_map = {r.id: r for r in existing_rest_rows}

    existing_dish_rows = (await session.execute(select(Dish))).scalars().all()
    existing_dish_map = {d.id: d for d in existing_dish_rows}

    rest_to_insert: list[dict[str, Any]] = []
    rest_to_update: list[dict[str, Any]] = []
    rest_unchanged = 0
    conflicts: list[dict[str, str]] = []

    for r in dataset.restaurants:
        existing_r = existing_rest_map.get(r.id)
        if existing_r is None:
            rest_to_insert.append(_restaurant_values(r))
        elif _restaurant_matches(existing_r, r):
            rest_unchanged += 1
        else:
            conflicts.append({"entity": "restaurant", "id": r.id})
            if sync_mode:
                rest_to_update.append(_restaurant_values(r))

    dish_to_insert: list[dict[str, Any]] = []
    dish_to_update: list[dict[str, Any]] = []
    dish_unchanged = 0

    for d in dataset.dishes:
        existing_d = existing_dish_map.get(d.id)
        if existing_d is None:
            dish_to_insert.append(_dish_values(d))
        elif _dish_matches(existing_d, d):
            dish_unchanged += 1
        else:
            conflicts.append({"entity": "dish", "id": d.id})
            if sync_mode:
                dish_to_update.append(_dish_values(d))

    batch_count = 0
    t_db_start = time.monotonic()

    if not dry_run:
        for i in range(0, len(rest_to_insert), batch_size):
            batch = rest_to_insert[i : i + batch_size]
            await session.execute(pg_insert(Restaurant).values(batch))
            batch_count += 1

        if sync_mode and rest_to_update:
            for item in rest_to_update:
                rid = item.pop("id")
                await session.execute(update(Restaurant).where(Restaurant.id == rid).values(**item))

        for i in range(0, len(dish_to_insert), batch_size):
            batch = dish_to_insert[i : i + batch_size]
            await session.execute(pg_insert(Dish).values(batch))
            batch_count += 1

        if sync_mode and dish_to_update:
            for item in dish_to_update:
                did = item.pop("id")
                await session.execute(update(Dish).where(Dish.id == did).values(**item))

        await session.flush()

        db_r_count = int(
            (await session.execute(select(func.count()).select_from(Restaurant))).scalar_one()
        )
        db_d_count = int(
            (await session.execute(select(func.count()).select_from(Dish))).scalar_one()
        )
        if db_r_count < EXPECTED_RESTAURANT_COUNT or db_d_count < EXPECTED_DISH_COUNT:
            raise RuntimeError(
                f"Post-import verification failed: restaurants={db_r_count}, dishes={db_d_count}."
            )
        await session.commit()
    else:
        db_r_count = len(existing_rest_map)
        db_d_count = len(existing_dish_map)

    db_insert_ms = round((time.monotonic() - t_db_start) * 1000, 2)
    total_ms = round((time.monotonic() - t_start) * 1000, 2)

    return ImportSummary(
        dry_run=dry_run,
        sync_mode=sync_mode,
        batch_size=batch_size,
        restaurants_inserted=len(rest_to_insert),
        restaurants_unchanged=rest_unchanged,
        restaurants_updated=len(rest_to_update) if sync_mode else 0,
        restaurants_conflicting=sum(1 for c in conflicts if c["entity"] == "restaurant"),
        dishes_inserted=len(dish_to_insert),
        dishes_unchanged=dish_unchanged,
        dishes_updated=len(dish_to_update) if sync_mode else 0,
        dishes_conflicting=sum(1 for c in conflicts if c["entity"] == "dish"),
        db_restaurant_count=db_r_count,
        db_dish_count=db_d_count,
        batch_count=batch_count,
        db_insert_ms=db_insert_ms,
        total_ms=total_ms,
        conflicts=conflicts,
    )


def write_dataset_artifacts(
    *,
    dataset: ValidatedDataset,
    repo_root: Path,
    target_environment: str,
    import_outcome: str,
) -> dict[str, Path]:
    """Write manifest, quality report, city centroids, and eval scenario fixtures."""
    manifests_dir = repo_root / "data" / "manifests"
    reports_dir = repo_root / "data" / "reports"
    processed_dir = repo_root / "data" / "processed"
    eval_scenarios_dir = repo_root / "evals" / "scenarios"

    for d in (manifests_dir, reports_dir, processed_dir, eval_scenarios_dir):
        d.mkdir(parents=True, exist_ok=True)

    manifest_path = manifests_dir / "twiggy_genie_v1_manifest.json"
    manifest = {
        "dataset_name": "twiggy_genie_v1",
        "dataset_version": "1.0",
        "validation_schema_version": VALIDATION_SCHEMA_VERSION,
        "normalization_version": NORMALIZATION_VERSION,
        "source_fingerprints_sha256": dataset.fingerprints,
        "record_counts": {
            "restaurants": len(dataset.restaurants),
            "dishes": len(dataset.dishes),
            "intents": len(dataset.intents),
        },
        "import_metadata": {
            "target_environment": target_environment,
            "timestamp_utc": datetime.now(UTC).isoformat(),
            "outcome": import_outcome,
        },
    }
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    report_path = reports_dir / "twiggy_genie_v1_quality_report.json"
    report_path.write_text(json.dumps(dataset.quality_report, indent=2) + "\n", encoding="utf-8")

    centroids_path = processed_dir / "city_centroids.json"
    centroids_path.write_text(json.dumps(dataset.city_centroids, indent=2) + "\n", encoding="utf-8")

    eval_path = eval_scenarios_dir / "intents_v1.json"
    eval_path.write_text(json.dumps(dataset.intents, indent=2) + "\n", encoding="utf-8")

    return {
        "manifest": manifest_path,
        "quality_report": report_path,
        "city_centroids": centroids_path,
        "eval_scenarios": eval_path,
    }
