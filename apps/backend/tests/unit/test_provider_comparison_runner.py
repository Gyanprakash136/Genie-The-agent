"""The comparison runner does not invent semantic scores or use remote backends."""

import importlib.util
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "evals"))
spec = importlib.util.spec_from_file_location(
    "provider_comparison", ROOT / "evals/compare_providers.py"
)
assert spec and spec.loader
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)


@pytest.mark.asyncio
async def test_comparison_preserves_unknown_semantic_outcomes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def mock_scenario(*args: object) -> dict:
        return {
            "status": "passed",
            "task_success": True,
            "usage": [{"provider": "numes", "model": "deepseek/deepseek-v4.1-flash:free"}],
        }

    monkeypatch.setattr(runner, "scenario_run", mock_scenario)
    args = SimpleNamespace(
        provider="numes",
        model="deepseek/deepseek-v4.1-flash:free",
        base_url="http://127.0.0.1:8000",
        output=tmp_path / "report.json",
        confirm_isolated_backend=True,
        confirm_free_tier=True,
    )
    await runner.main(args)
    data = json.loads(args.output.read_text())
    assert len(data["results"]) == len(runner.SCENARIOS)
    assert all(
        r["task_success"] is None and r["grounding_accuracy"] is None for r in data["results"]
    )


@pytest.mark.asyncio
async def test_comparison_rejects_nonlocal_backend(tmp_path: Path) -> None:
    args = SimpleNamespace(
        base_url="https://example.com",
        output=tmp_path / "report.json",
        provider="numes",
        model="deepseek/deepseek-v4.1-flash:free",
        confirm_isolated_backend=True,
        confirm_free_tier=True,
    )
    with pytest.raises(SystemExit, match="local"):
        await runner.main(args)
