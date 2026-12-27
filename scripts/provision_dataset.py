"""Provision the authorized private Twiggy Genie dataset into a clean checkout.

This script never bundles or redistributes dataset files. It takes a local
archive path or an authorized private URL (``--archive-url`` or
``TWIGGY_DATASET_ARCHIVE_URL``), optionally verifies its SHA-256 digest
(``--sha256`` or ``TWIGGY_DATASET_ARCHIVE_SHA256``), safely extracts the six
challenge dataset files into ``twiggy_genie_v1/``, and copies ``intents.json``
to ``evals/scenarios/intents_v1.json``.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
DATASET_DIR = REPO_ROOT / "twiggy_genie_v1"
EVAL_INTENTS_PATH = REPO_ROOT / "evals" / "scenarios" / "intents_v1.json"
REQUIRED_FILES = (
    "restaurants.json",
    "restaurants.csv",
    "dishes.json",
    "dishes.csv",
    "intents.json",
)


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _safe_extract_zip(archive_path: Path, target_dir: Path) -> None:
    target_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive_path, "r") as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            member_name = Path(info.filename).name
            if not member_name or member_name.startswith("."):
                continue
            # Flatten nested top-level folder (e.g. twiggy_genie_v1/restaurants.json)
            dest = (target_dir / member_name).resolve()
            if dest.parent != target_dir.resolve():
                raise ValueError(f"Refusing unsafe archive member path: {info.filename}")
            with zf.open(info, "r") as src, dest.open("wb") as dst:
                shutil.copyfileobj(src, dst)


def provision_dataset(
    *,
    archive_path: Path | None = None,
    archive_url: str | None = None,
    expected_sha256: str | None = None,
) -> None:
    if (DATASET_DIR / "restaurants.json").is_file() and EVAL_INTENTS_PATH.is_file():
        print("Dataset already present in twiggy_genie_v1/ and evals/scenarios/intents_v1.json.")
        return

    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_archive = Path(tmp_dir) / "twiggy_genie_v1.zip"
        if archive_path is not None:
            if not archive_path.is_file():
                raise FileNotFoundError(f"Dataset archive not found: {archive_path}")
            shutil.copy2(archive_path, tmp_archive)
        elif archive_url:
            print("Downloading authorized dataset archive...")
            urllib.request.urlretrieve(archive_url, tmp_archive)  # noqa: S310
        else:
            raise RuntimeError(
                "No dataset source provided. Pass --archive-path, --archive-url, "
                "or set TWIGGY_DATASET_ARCHIVE_URL."
            )

        if expected_sha256:
            actual_sha256 = _sha256_file(tmp_archive)
            if actual_sha256.lower() != expected_sha256.strip().lower():
                raise ValueError(
                    "Dataset archive SHA-256 mismatch: "
                    f"expected {expected_sha256}, got {actual_sha256}"
                )

        _safe_extract_zip(tmp_archive, DATASET_DIR)

    missing = [name for name in REQUIRED_FILES if not (DATASET_DIR / name).is_file()]
    if missing:
        raise RuntimeError(f"Extracted archive is missing required files: {', '.join(missing)}")

    EVAL_INTENTS_PATH.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(DATASET_DIR / "intents.json", EVAL_INTENTS_PATH)
    print(f"Provisioned dataset into {DATASET_DIR} and {EVAL_INTENTS_PATH}.")


def main() -> int:
    parser = argparse.ArgumentParser(description="Provision authorized Twiggy Genie dataset.")
    parser.add_argument("--archive-path", type=Path, default=None, help="Local dataset .zip path")
    parser.add_argument(
        "--archive-url",
        type=str,
        default=os.environ.get("TWIGGY_DATASET_ARCHIVE_URL"),
        help="Authorized private archive URL (or TWIGGY_DATASET_ARCHIVE_URL)",
    )
    parser.add_argument(
        "--sha256",
        type=str,
        default=os.environ.get("TWIGGY_DATASET_ARCHIVE_SHA256"),
        help="Expected SHA-256 checksum (or TWIGGY_DATASET_ARCHIVE_SHA256)",
    )
    args = parser.parse_args()
    provision_dataset(
        archive_path=args.archive_path,
        archive_url=args.archive_url,
        expected_sha256=args.sha256,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
