"""Shared helpers for the unit tests: repo paths, fixture loading and runtime-only "real-looking" values.

Real-looking network data is never committed (SC-004, tests/check_repo.py). Fixtures contain @@TOKENS@@ that are
replaced here with values assembled at runtime, so the scanner never sees a literal real IP/MAC in git.
"""
from __future__ import annotations

import copy
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import yaml  # noqa: E402

FIXTURES = ROOT / "tests" / "fixtures"
INVENTORY_FIXTURES = FIXTURES / "inventory"
EVENT_FIXTURES = FIXTURES / "events"
EXAMPLE_INVENTORY = ROOT / "config" / "devices.example.yaml"

# Assembled at runtime on purpose (see module docstring).
REAL_LOOKING_IP = ".".join(["10", "1", "20", "30"])
REAL_LOOKING_PUBLIC_IP = ".".join(["8", "8", "4", "4"])
REAL_LOOKING_MAC = ":".join(["00", "1a", "2b", "3c", "4d", "5e"])
TOKENS = {
    "@@REAL_LOOKING_IP@@": REAL_LOOKING_IP,
    "@@REAL_LOOKING_PUBLIC_IP@@": REAL_LOOKING_PUBLIC_IP,
    "@@REAL_LOOKING_MAC@@": REAL_LOOKING_MAC,
}


def fixture_text(name: str) -> str:
    text = (INVENTORY_FIXTURES / name).read_text(encoding="utf-8")
    for token, value in TOKENS.items():
        text = text.replace(token, value)
    return text


def load_fixture(name: str) -> dict:
    return yaml.safe_load(fixture_text(name))


def load_example() -> dict:
    return yaml.safe_load(EXAMPLE_INVENTORY.read_text(encoding="utf-8"))


def load_event(name: str) -> dict:
    return json.loads((EVENT_FIXTURES / name).read_text(encoding="utf-8"))


def device(inv: dict, device_id: str) -> dict:
    for d in inv["devices"]:
        if d.get("device_id") == device_id:
            return d
    raise KeyError(device_id)


def clone(inv: dict) -> dict:
    return copy.deepcopy(inv)


def utc(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone(timezone.utc)


def messages(issues) -> str:
    return "\n".join(str(i) for i in issues)
