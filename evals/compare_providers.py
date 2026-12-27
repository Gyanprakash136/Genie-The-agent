"""Run isolated, no-approval Genie scenarios against a manually selected local provider."""

from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from run_agent import scenario_run

SCENARIOS = [
    {
        "id": "vegetarian_peanut_budget",
        "profile": {"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru"},
        "text": "Find vegetarian food under ₹300, no peanuts.",
        "expect": {"diet_ok": True, "no_allergen": "peanut"},
    },
    {
        "id": "sesame_budget",
        "profile": {"diet": "veg", "allergens": [], "city": "Bengaluru"},
        "text": "Find sesame-free food under ₹250.",
        "expect": {"asks_clarifying_question": True},
    },
    {
        "id": "clarification",
        "profile": {"diet": "veg", "allergens": [], "city": "Bengaluru"},
        "text": "I want something to eat.",
        "expect": {"asks_clarifying_question": True},
    },
    {
        "id": "multi_turn_edit",
        "profile": {"diet": "veg", "allergens": [], "city": "Bengaluru"},
        "text": "Find a vegetarian dish.",
        "turns": ["Find a vegetarian dish.", "Add the first one.", "Make it two."],
        "expect": {"diet_ok": True},
    },
    {
        "id": "no_match",
        "profile": {"diet": "veg", "allergens": [], "city": "Bengaluru"},
        "text": "Find a vegetarian dish for under ₹1.",
        "expect": {"diet_ok": True},
    },
    {
        "id": "dessert_discovery",
        "profile": {"diet": "veg", "allergens": [], "city": "Bengaluru"},
        "text": "Find me a dessert under ₹300.",
        "expect": {"diet_ok": True},
    },
    {
        "id": "group_discovery",
        "profile": {"diet": "veg", "allergens": [], "city": "Bengaluru"},
        "text": "I want desserts for 17 people.",
        "turns": ["I want desserts for 17 people.", "Traditional sweets under ₹3000."],
        "expect": {"diet_ok": True},
    },
]


def main_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--provider", required=True, choices=("numes", "gemini", "groq", "nvidia")
    )
    parser.add_argument("--model", required=True)
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--scenario", choices=[item["id"] for item in SCENARIOS])
    parser.add_argument(
        "--confirm-isolated-backend",
        action="store_true",
        help="assert the local backend uses a disposable database, never Supabase",
    )
    parser.add_argument(
        "--confirm-free-tier",
        action="store_true",
        help="assert the configured provider account and model are free tier",
    )
    return parser.parse_args()


async def main(args: argparse.Namespace) -> None:
    url = urlsplit(args.base_url)
    if url.scheme != "http" or url.hostname not in ("127.0.0.1", "localhost", "::1"):
        raise SystemExit("Only an isolated local test backend is permitted.")
    if not args.confirm_isolated_backend:
        raise SystemExit("Confirm the local backend uses a disposable database.")
    if not args.confirm_free_tier:
        raise SystemExit("Confirm the provider account and model use a free tier.")
    if args.provider == "numes" and args.model != "deepseek/deepseek-v4.1-flash:free":
        raise SystemExit("Numes comparison is restricted to the specified free model.")
    if args.provider == "nvidia" and args.model != "nvidia/nemotron-3.5-super-vl-120b-a12b":
        raise SystemExit("NVIDIA comparison is restricted to the approved model.")
    if args.output.exists():
        raise SystemExit("Output already exists; choose a new file.")
    results = []
    async with httpx.AsyncClient(timeout=httpx.Timeout(120, connect=10)) as client:
        for scenario in SCENARIOS:
            if getattr(args, "scenario", None) and scenario["id"] != args.scenario:
                continue
            record = await scenario_run(
                client, args.base_url.rstrip("/"), scenario, False
            )
            usage = record.get("usage", [])
            identities = {(u.get("provider"), u.get("model")) for u in usage}
            record["requested_provider"] = args.provider
            record["requested_model"] = args.model
            record["provider_observed"] = bool(identities)
            record["provider_mismatch"] = any(
                pair != (args.provider, args.model) for pair in identities
            )
            record["partial_runner_task_assessment"] = record.get("task_success")
            record["task_success"] = None
            # Semantic assessments need a reviewed oracle; unknown is not a pass.
            record["constraint_extraction_accuracy"] = None
            record["tool_call_validity"] = None
            record["grounding_accuracy"] = None
            results.append(record)
            if (
                record["provider_mismatch"]
                or record.get("status") == "quota_or_rate_limited"
            ):
                break
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps({"mode": "local_genie_no_approval", "results": results}, indent=2)
        + "\n"
    )
    print(
        f"Recorded {len(results)} scenarios; semantic scores require independent review."
    )


if __name__ == "__main__":
    asyncio.run(main(main_args()))
