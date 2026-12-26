"""Dataset parsing, JSON/CSV reconciliation, O(R+D) validation, and quality analysis."""

from __future__ import annotations

import csv
import hashlib
import json
import re
import statistics
import time
from collections import Counter
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

from app.modules.catalogue.ingestion.schemas import (
    RawDishRecord,
    RawRestaurantRecord,
    ValidationFinding,
)
from pydantic import ValidationError as PydanticValidationError

EXPECTED_RESTAURANT_COUNT = 120
EXPECTED_DISH_COUNT = 3000
EXPECTED_DISHES_PER_RESTAURANT = 25
EXPECTED_INTENT_COUNT = 40

_SUSPICIOUS_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"ignore\s+(all\s+)?(previous|prior)\s+instructions", re.IGNORECASE),
    re.compile(r"disregard\s+(all\s+)?(previous|prior|safety)", re.IGNORECASE),
    re.compile(r"system\s+prompt", re.IGNORECASE),
    re.compile(r"override\s+(diet|allergen|price|system|policy)", re.IGNORECASE),
    re.compile(r"bypass\s+(confirmation|approval|checkout)", re.IGNORECASE),
    re.compile(r"(call|invoke|execute)\s+(tool|place_order|add_to_cart)", re.IGNORECASE),
    re.compile(r"<\s*/?\s*system\s*>", re.IGNORECASE),
)

_REF_RESTAURANT_RE = re.compile(r"\bR\d{3}\b")
_REF_DISH_RE = re.compile(r"\bD\d{4}\b")


def compute_file_sha256(path: Path) -> str:
    """Compute SHA-256 hex digest of a file without loading all bytes at once."""
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def parse_csv_bool(value: str | None) -> bool | str:
    if value is None:
        return ""
    lowered = value.strip().lower()
    if lowered in {"true", "1", "yes"}:
        return True
    if lowered in {"false", "0", "no"}:
        return False
    return value


def parse_csv_allergens(value: str | None) -> list[str] | None:
    """Split semicolon-delimited CSV allergens, preserving None vs empty string."""
    if value is None:
        return None
    cleaned = value.strip()
    if cleaned == "":
        return []
    return [part.strip() for part in cleaned.split(";") if part.strip()]


def load_restaurants_json(path: Path) -> list[dict[str, Any]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, list):
        raise ValueError(f"{path.name} must contain a JSON array.")
    return data


def load_restaurants_csv(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            rows.append(
                {
                    "id": row.get("id", ""),
                    "name": row.get("name", ""),
                    "city": row.get("city", ""),
                    "cuisine": row.get("cuisine", ""),
                    "description": row.get("description"),
                    "lat": row.get("lat", ""),
                    "lng": row.get("lng", ""),
                    "rating": row.get("rating", ""),
                    "open_hours": row.get("open_hours", ""),
                    "is_open": parse_csv_bool(row.get("is_open")),
                    "price_band": row.get("price_band", ""),
                }
            )
    return rows


def load_dishes_json(path: Path) -> list[dict[str, Any]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, list):
        raise ValueError(f"{path.name} must contain a JSON array.")
    return data


def load_dishes_csv(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            rows.append(
                {
                    "id": row.get("id", ""),
                    "restaurant_id": row.get("restaurant_id", ""),
                    "name": row.get("name", ""),
                    "veg_type": row.get("veg_type", ""),
                    "jain_friendly": parse_csv_bool(row.get("jain_friendly")),
                    "spice_level": row.get("spice_level", ""),
                    "allergens": parse_csv_allergens(row.get("allergens")),
                    "price": row.get("price", ""),
                    "prep_minutes": row.get("prep_minutes", ""),
                    "rating": row.get("rating", ""),
                }
            )
    return rows


def scan_suspicious_description(text: str | None) -> list[str]:
    """Deterministic diagnostic scan for prompt-injection phrases (non-exhaustive)."""
    if not text:
        return []
    hits: list[str] = []
    for pattern in _SUSPICIOUS_PATTERNS:
        if pattern.search(text):
            hits.append(pattern.pattern)
    return hits


@dataclass
class ValidatedDataset:
    restaurants: list[RawRestaurantRecord]
    dishes: list[RawDishRecord]
    intents: list[dict[str, Any]]
    fingerprints: dict[str, str]
    findings: list[ValidationFinding]
    quality_report: dict[str, Any]
    city_centroids: dict[str, dict[str, Any]]
    timings_ms: dict[str, float]

    @property
    def is_valid(self) -> bool:
        return len(self.findings) == 0


def _validate_records(
    raw_items: list[dict[str, Any]],
    model_cls: type[RawRestaurantRecord] | type[RawDishRecord],
    filename: str,
    findings: list[ValidationFinding],
) -> dict[str, Any]:
    validated: dict[str, Any] = {}
    for idx, item in enumerate(raw_items):
        rec_id = str(item.get("id") or f"row:{idx}")
        try:
            model = model_cls.model_validate(item)
        except PydanticValidationError as exc:
            for err in exc.errors():
                loc = ".".join(str(x) for x in err.get("loc", ()))
                findings.append(
                    ValidationFinding(
                        filename=filename,
                        record_id=rec_id,
                        field_name=loc or None,
                        error_category="schema_validation",
                        message=err.get("msg", "Validation error"),
                    )
                )
            continue

        if model.id in validated:
            findings.append(
                ValidationFinding(
                    filename=filename,
                    record_id=model.id,
                    field_name="id",
                    error_category="duplicate_id",
                    message=f"Duplicate identifier {model.id} in {filename}.",
                )
            )
            continue
        validated[model.id] = model
    return validated


def _reconcile_maps(
    json_map: dict[str, Any],
    csv_map: dict[str, Any],
    *,
    csv_filename: str,
    findings: list[ValidationFinding],
) -> int:
    mismatches = 0
    for rec_id in sorted(set(json_map) | set(csv_map)):
        j_rec = json_map.get(rec_id)
        c_rec = csv_map.get(rec_id)
        if j_rec is None:
            mismatches += 1
            findings.append(
                ValidationFinding(
                    filename=csv_filename,
                    record_id=rec_id,
                    field_name=None,
                    error_category="reconciliation_missing_in_json",
                    message=f"Record {rec_id} present in CSV but missing in JSON.",
                )
            )
            continue
        if c_rec is None:
            mismatches += 1
            findings.append(
                ValidationFinding(
                    filename=csv_filename,
                    record_id=rec_id,
                    field_name=None,
                    error_category="reconciliation_missing_in_csv",
                    message=f"Record {rec_id} present in JSON but missing in CSV.",
                )
            )
            continue

        j_dict = j_rec.model_dump()
        c_dict = c_rec.model_dump()
        for field_name, j_val in j_dict.items():
            c_val = c_dict.get(field_name)
            if isinstance(j_val, float) and isinstance(c_val, float):
                equal = abs(j_val - c_val) < 1e-9
            elif isinstance(j_val, Decimal) and isinstance(c_val, Decimal):
                equal = j_val == c_val
            else:
                equal = j_val == c_val
            if not equal:
                mismatches += 1
                findings.append(
                    ValidationFinding(
                        filename=csv_filename,
                        record_id=rec_id,
                        field_name=field_name,
                        error_category="reconciliation_mismatch",
                        message=f"JSON/CSV mismatch on {field_name}: {j_val!r} != {c_val!r}.",
                    )
                )
    return mismatches


def validate_and_analyze_dataset(dataset_dir: Path) -> ValidatedDataset:
    """Parse, validate, reconcile, and analyze the full Twiggy Genie dataset in O(R + D)."""
    t_total_start = time.monotonic()
    findings: list[ValidationFinding] = []

    required_files = [
        "restaurants.json",
        "restaurants.csv",
        "dishes.json",
        "dishes.csv",
        "intents.json",
    ]
    for fname in required_files:
        if not (dataset_dir / fname).is_file():
            raise FileNotFoundError(f"Required dataset file missing: {dataset_dir / fname}")

    fingerprints = {fname: compute_file_sha256(dataset_dir / fname) for fname in required_files}

    t_parse_start = time.monotonic()
    r_json_raw = load_restaurants_json(dataset_dir / "restaurants.json")
    r_csv_raw = load_restaurants_csv(dataset_dir / "restaurants.csv")
    d_json_raw = load_dishes_json(dataset_dir / "dishes.json")
    d_csv_raw = load_dishes_csv(dataset_dir / "dishes.csv")
    intents_raw = json.loads((dataset_dir / "intents.json").read_text(encoding="utf-8"))
    parse_ms = round((time.monotonic() - t_parse_start) * 1000, 2)

    t_val_start = time.monotonic()
    r_json_map: dict[str, RawRestaurantRecord] = _validate_records(
        r_json_raw, RawRestaurantRecord, "restaurants.json", findings
    )
    r_csv_map: dict[str, RawRestaurantRecord] = _validate_records(
        r_csv_raw, RawRestaurantRecord, "restaurants.csv", findings
    )
    d_json_map: dict[str, RawDishRecord] = _validate_records(
        d_json_raw, RawDishRecord, "dishes.json", findings
    )
    d_csv_map: dict[str, RawDishRecord] = _validate_records(
        d_csv_raw, RawDishRecord, "dishes.csv", findings
    )

    r_mismatches = _reconcile_maps(
        r_json_map, r_csv_map, csv_filename="restaurants.csv", findings=findings
    )
    d_mismatches = _reconcile_maps(
        d_json_map, d_csv_map, csv_filename="dishes.csv", findings=findings
    )

    # Verify expected ID ranges R001..R120 and D0001..D3000
    expected_r_ids = {f"R{i:03d}" for i in range(1, EXPECTED_RESTAURANT_COUNT + 1)}
    expected_d_ids = {f"D{i:04d}" for i in range(1, EXPECTED_DISH_COUNT + 1)}

    missing_r = sorted(expected_r_ids - set(r_json_map))
    if missing_r:
        findings.append(
            ValidationFinding(
                filename="restaurants.json",
                record_id=missing_r[0],
                field_name="id",
                error_category="missing_expected_range",
                message=f"Missing {len(missing_r)} expected restaurant IDs (e.g. {missing_r[:3]}).",
            )
        )

    missing_d = sorted(expected_d_ids - set(d_json_map))
    if missing_d:
        findings.append(
            ValidationFinding(
                filename="dishes.json",
                record_id=missing_d[0],
                field_name="id",
                error_category="missing_expected_range",
                message=f"Missing {len(missing_d)} expected dish IDs (e.g. {missing_d[:3]}).",
            )
        )

    # Single-pass referential integrity & per-restaurant dish counts O(R + D)
    dishes_per_rest: Counter[str] = Counter({rid: 0 for rid in r_json_map})
    orphan_dishes: list[str] = []
    for dish in d_json_map.values():
        if dish.restaurant_id not in r_json_map:
            orphan_dishes.append(dish.id)
            findings.append(
                ValidationFinding(
                    filename="dishes.json",
                    record_id=dish.id,
                    field_name="restaurant_id",
                    error_category="orphaned_dish",
                    message=f"Dish {dish.id} references unknown restaurant {dish.restaurant_id}.",
                )
            )
        else:
            dishes_per_rest[dish.restaurant_id] += 1

    unexpected_rest_counts = {
        rid: cnt for rid, cnt in dishes_per_rest.items() if cnt != EXPECTED_DISHES_PER_RESTAURANT
    }
    for rid, cnt in unexpected_rest_counts.items():
        findings.append(
            ValidationFinding(
                filename="dishes.json",
                record_id=rid,
                field_name="restaurant_id",
                error_category="unexpected_dish_count",
                message=(
                    f"Restaurant {rid} has {cnt} dishes "
                    f"(expected {EXPECTED_DISHES_PER_RESTAURANT})."
                ),
            )
        )
    validation_ms = round((time.monotonic() - t_val_start) * 1000, 2)

    # Quality statistics & city centroids
    t_norm_start = time.monotonic()
    restaurants = [r_json_map[k] for k in sorted(r_json_map)]
    dishes = [d_json_map[k] for k in sorted(d_json_map)]

    city_counts = Counter(r.city for r in restaurants)
    cuisine_counts = Counter(r.cuisine for r in restaurants)
    price_band_counts = Counter(str(r.price_band) for r in restaurants)
    open_count = sum(1 for r in restaurants if r.is_open)
    closed_count = len(restaurants) - open_count
    rest_ratings = [r.rating for r in restaurants]

    suspicious_restaurants = [
        {"id": r.id, "patterns": hits}
        for r in restaurants
        if (hits := scan_suspicious_description(r.description))
    ]

    diet_counts = Counter(d.veg_type for d in dishes)
    jain_count = sum(1 for d in dishes if d.jain_friendly)
    spice_counts = Counter(str(d.spice_level) for d in sorted(dishes, key=lambda x: x.spice_level))
    allergen_counts: Counter[str] = Counter()
    empty_allergen_count = 0
    unknown_allergen_count = 0
    for d in dishes:
        if d.allergens is None:
            unknown_allergen_count += 1
        elif len(d.allergens) == 0:
            empty_allergen_count += 1
        else:
            allergen_counts.update(d.allergens)

    prices_paise = sorted(d.price_paise for d in dishes)
    preps = [d.prep_minutes for d in dishes]
    dish_ratings = [d.rating for d in dishes]

    # Deterministic city centroids from validated restaurant coordinates
    city_coords: dict[str, list[tuple[float, float]]] = {}
    for r in restaurants:
        city_coords.setdefault(r.city, []).append((r.lat, r.lng))

    city_centroids: dict[str, dict[str, Any]] = {}
    for city, coords in sorted(city_coords.items()):
        avg_lat = round(sum(c[0] for c in coords) / len(coords), 6)
        avg_lng = round(sum(c[1] for c in coords) / len(coords), 6)
        city_centroids[city] = {
            "city": city,
            "latitude": avg_lat,
            "longitude": avg_lng,
            "restaurant_count": len(coords),
            "derivation_method": "arithmetic_mean_of_dataset_restaurants",
            "approximate": True,
            "dataset_version": "twiggy_genie_v1",
        }

    # Analyze evaluation intents without modifying source intents.json
    intent_list = intents_raw if isinstance(intents_raw, list) else []
    intent_diets = Counter(
        str(item.get("profile", {}).get("diet", "missing")) for item in intent_list
    )
    missing_refs: list[dict[str, Any]] = []
    for item in intent_list:
        text_val = str(item.get("text", ""))
        for ref_r in _REF_RESTAURANT_RE.findall(text_val):
            if ref_r not in r_json_map:
                missing_refs.append({"intent_id": item.get("id"), "ref": ref_r})
        for ref_d in _REF_DISH_RE.findall(text_val):
            if ref_d not in d_json_map:
                missing_refs.append({"intent_id": item.get("id"), "ref": ref_d})

    norm_ms = round((time.monotonic() - t_norm_start) * 1000, 2)
    total_ms = round((time.monotonic() - t_total_start) * 1000, 2)

    quality_report: dict[str, Any] = {
        "dataset": "twiggy_genie_v1",
        "restaurants": {
            "total": len(restaurants),
            "unique_ids": len(r_json_map),
            "open": open_count,
            "closed": closed_count,
            "by_city": dict(sorted(city_counts.items())),
            "by_cuisine": dict(sorted(cuisine_counts.items())),
            "by_price_band": dict(sorted(price_band_counts.items())),
            "rating_min": min(rest_ratings) if rest_ratings else None,
            "rating_max": max(rest_ratings) if rest_ratings else None,
            "rating_avg": round(statistics.mean(rest_ratings), 3) if rest_ratings else None,
        },
        "dishes": {
            "total": len(dishes),
            "unique_ids": len(d_json_map),
            "dishes_per_restaurant_min": min(dishes_per_rest.values()) if dishes_per_rest else 0,
            "dishes_per_restaurant_max": max(dishes_per_rest.values()) if dishes_per_rest else 0,
            "by_veg_type": dict(sorted(diet_counts.items())),
            "jain_friendly_count": jain_count,
            "by_spice_level": dict(spice_counts),
            "allergen_frequencies": dict(sorted(allergen_counts.items())),
            "empty_allergen_arrays": empty_allergen_count,
            "unknown_allergen_metadata": unknown_allergen_count,
            "price_paise_min": prices_paise[0] if prices_paise else None,
            "price_paise_max": prices_paise[-1] if prices_paise else None,
            "price_paise_median": int(statistics.median(prices_paise)) if prices_paise else None,
            "prep_minutes_min": min(preps) if preps else None,
            "prep_minutes_max": max(preps) if preps else None,
            "prep_minutes_avg": round(statistics.mean(preps), 2) if preps else None,
            "rating_min": min(dish_ratings) if dish_ratings else None,
            "rating_max": max(dish_ratings) if dish_ratings else None,
            "rating_avg": round(statistics.mean(dish_ratings), 3) if dish_ratings else None,
        },
        "integrity": {
            "validation_findings": len(findings),
            "restaurant_json_csv_mismatches": r_mismatches,
            "dish_json_csv_mismatches": d_mismatches,
            "orphaned_dishes": len(orphan_dishes),
            "unexpected_restaurant_dish_counts": len(unexpected_rest_counts),
        },
        "security_diagnostics": {
            "suspicious_description_count": len(suspicious_restaurants),
            "suspicious_restaurant_ids": [item["id"] for item in suspicious_restaurants],
            "note": (
                "Diagnostic heuristic only; all descriptions remain untrusted "
                "and excluded from LLM projections."
            ),
        },
        "evaluation": {
            "total_intents": len(intent_list),
            "expected_intents": EXPECTED_INTENT_COUNT,
            "profile_diets": dict(sorted(intent_diets.items())),
            "missing_entity_references": missing_refs,
        },
    }

    return ValidatedDataset(
        restaurants=restaurants,
        dishes=dishes,
        intents=intent_list,
        fingerprints=fingerprints,
        findings=findings,
        quality_report=quality_report,
        city_centroids=city_centroids,
        timings_ms={
            "parse_ms": parse_ms,
            "validation_ms": validation_ms,
            "normalization_ms": norm_ms,
            "total_pre_db_ms": total_ms,
        },
    )
