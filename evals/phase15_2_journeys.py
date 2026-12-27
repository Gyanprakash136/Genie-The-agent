"""Run scripted simulated journeys only on the isolated local evaluation backend."""

import argparse
import asyncio
import json
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from run_agent import scenario_run

SCENARIOS = {
    "discovery": {
        "id": "discovery_and_standard_checkout",
        "profile": {"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru"},
        "turns": [
            "I am hungry",
            "Vegetarian dinner under ₹300, no peanuts",
            "Add the first one",
            "Make it two",
            "Review my order",
        ],
        "text": "I am hungry",
        "post_approval_turns": ["Where is my order?"],
        "expect": {"confirm_before_order": True},
    },
    "group": {
        "id": "group_order",
        "profile": {"diet": "veg", "allergens": [], "city": "Bengaluru"},
        "turns": [
            "I want desserts for 17 people",
            "Rasmalai under ₹3000",
            "Add the first one",
            "17 portions",
            "Review my order",
        ],
        "text": "I want desserts for 17 people",
        "expect": {"confirm_before_order": True},
    },
    "menu": {
        "id": "restaurant_menu",
        "profile": {"diet": "veg", "allergens": [], "city": "Bengaluru"},
        "turns": [
            "Find a vegetarian dish",
            "Show the first restaurant's menu",
            "Add the first one",
        ],
        "text": "Find a vegetarian dish",
        "expect": {},
    },
    "quantity_search": {
        "id": "quantity_search",
        "profile": {"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru"},
        "turns": ["Find 3 portions of vegetarian food under ₹300, no peanuts"],
        "text": "Find 3 portions of vegetarian food under ₹300, no peanuts",
        "expect": {},
    },
    "no_match": {
        "id": "no_match",
        "profile": {"diet": "veg", "allergens": [], "city": "Bengaluru"},
        "turns": ["Find vegetarian food under ₹1"],
        "text": "Find vegetarian food under ₹1",
        "expect": {},
    },
}


async def run(base: str, name: str, output: Path) -> None:
    url = urlsplit(base)
    if url.scheme != "http" or url.hostname not in ("127.0.0.1", "localhost", "::1"):
        raise SystemExit("Only a disposable local backend is allowed.")
    if await asyncio.to_thread(output.exists):
        raise SystemExit("Choose a fresh report path.")
    async with httpx.AsyncClient(timeout=httpx.Timeout(120, connect=10)) as client:
        result = await scenario_run(client, base.rstrip("/"), SCENARIOS[name], True)
    await asyncio.to_thread(output.parent.mkdir, parents=True, exist_ok=True)
    await asyncio.to_thread(output.write_text, json.dumps(result, indent=2) + "\n")
    print(f"Recorded {name}: {result['status']}; review the conversation and backend state.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--journey", required=True, choices=SCENARIOS)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--confirm-disposable", required=True, action="store_true")
    args = parser.parse_args()
    asyncio.run(run(args.base_url, args.journey, args.output))
