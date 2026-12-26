# Twiggy Genie — Dataset Ingestion Guide

## 1. Source Directory
- Repository-relative path: `./twiggy_genie_v1` (configurable via `DATASET_PATH` in `.env`).
- JSON (`restaurants.json`, `dishes.json`) is the primary ingestion source; CSV (`restaurants.csv`, `dishes.csv`) is independently parsed and reconciled field-by-field.

## 2. CLI & Makefile Commands
```bash
make dataset-validate   # Validate, reconcile, and write manifest/reports/centroids (no DB writes)
make dataset-seed       # Validate + transactional bulk insert into PostgreSQL
make dataset-report     # Regenerate quality report and manifest
```
Direct `uv` invocation from `apps/backend`:
```bash
uv run python ../../scripts/seed_dataset.py --validate-only
uv run python ../../scripts/seed_dataset.py --dry-run
uv run python ../../scripts/seed_dataset.py --batch-size 500
```

## 3. Transaction & Idempotency Strategy
- Verifies `twiggy.alembic_version` is populated before importing.
- Executes inside a single atomic transaction (`batch_size=500` default) and verifies final counts (`120` restaurants, `3000` dishes) before commit.
- On re-import, unchanged records are skipped, and records modified operationally in the DB are reported as conflicts without overwriting unless `--sync` is explicitly passed.
