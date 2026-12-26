"""CLI entrypoint for dataset validation, quality reporting, and transactional seeding."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

# Allow running directly via `uv run python scripts/seed_dataset.py` from repo root
BACKEND_DIR = Path(__file__).resolve().parents[1] / "apps" / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import REPO_ROOT, get_settings  # noqa: E402
from app.infrastructure.database.engine import create_db_engine, dispose_db_engine  # noqa: E402
from app.infrastructure.database.session import (  # noqa: E402
    create_session_factory,
    session_context,
)
from app.modules.catalogue.ingestion.importer import (  # noqa: E402
    ingest_dataset,
    write_dataset_artifacts,
)
from app.modules.catalogue.ingestion.validator import validate_and_analyze_dataset  # noqa: E402


def _resolve_dataset_path(raw_path: str) -> Path:
    candidate = Path(raw_path)
    if candidate.is_absolute():
        return candidate
    return (REPO_ROOT / candidate).resolve()


async def _run(args: argparse.Namespace) -> int:
    settings = get_settings()
    dataset_dir = _resolve_dataset_path(args.dataset_path or settings.dataset_path)
    target_env = args.target_environment or settings.app_env

    dataset = validate_and_analyze_dataset(dataset_dir)
    if not dataset.is_valid:
        print(
            json.dumps(
                {
                    "status": "validation_failed",
                    "finding_count": len(dataset.findings),
                    "findings": [f.model_dump() for f in dataset.findings[:20]],
                },
                indent=2,
            )
        )
        return 1

    if args.validate_only:
        artifacts = write_dataset_artifacts(
            dataset=dataset,
            repo_root=REPO_ROOT,
            target_environment=target_env,
            import_outcome="validated_only",
        )
        print(
            json.dumps(
                {
                    "status": "valid",
                    "timings_ms": dataset.timings_ms,
                    "quality_summary": dataset.quality_report["integrity"],
                    "artifacts": {k: str(v.relative_to(REPO_ROOT)) for k, v in artifacts.items()},
                },
                indent=2,
            )
        )
        return 0

    if not settings.get_database_url():
        print("ERROR: DATABASE_URL is not configured.", file=sys.stderr)
        return 2

    engine = create_db_engine(settings)
    assert engine is not None
    factory = create_session_factory(engine)
    try:
        async with session_context(factory) as session:
            summary = await ingest_dataset(
                session,
                dataset,
                batch_size=args.batch_size,
                dry_run=args.dry_run,
                sync_mode=args.sync,
            )
    finally:
        await dispose_db_engine(engine)

    outcome = "dry_run" if args.dry_run else "seeded"
    artifacts = write_dataset_artifacts(
        dataset=dataset,
        repo_root=REPO_ROOT,
        target_environment=target_env,
        import_outcome=outcome,
    )
    print(
        json.dumps(
            {
                "status": outcome,
                "target_environment": target_env,
                "timings_ms": {**dataset.timings_ms, "db_insert_ms": summary.db_insert_ms, "db_total_ms": summary.total_ms},
                "restaurants": {
                    "inserted": summary.restaurants_inserted,
                    "unchanged": summary.restaurants_unchanged,
                    "updated": summary.restaurants_updated,
                    "conflicting": summary.restaurants_conflicting,
                    "db_total": summary.db_restaurant_count,
                },
                "dishes": {
                    "inserted": summary.dishes_inserted,
                    "unchanged": summary.dishes_unchanged,
                    "updated": summary.dishes_updated,
                    "conflicting": summary.dishes_conflicting,
                    "db_total": summary.db_dish_count,
                },
                "batch_count": summary.batch_count,
                "artifacts": {k: str(v.relative_to(REPO_ROOT)) for k, v in artifacts.items()},
            },
            indent=2,
        )
    )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Twiggy Genie dataset validator and seeder")
    parser.add_argument("--dataset-path", default=None, help="Path to dataset directory")
    parser.add_argument("--dry-run", action="store_true", help="Validate and diff without writing")
    parser.add_argument("--validate-only", action="store_true", help="Validate and generate reports only")
    parser.add_argument("--sync", action="store_true", help="Overwrite conflicting existing records")
    parser.add_argument("--batch-size", type=int, default=500, help="Batch size for bulk inserts")
    parser.add_argument("--target-environment", default=None, help="Label for target environment")
    parser.add_argument("--report-dir", default=None, help="Reserved report directory override")
    args = parser.parse_args()
    return asyncio.run(_run(args))


if __name__ == "__main__":
    raise SystemExit(main())
