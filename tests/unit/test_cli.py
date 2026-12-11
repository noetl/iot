"""Local CLI: python3 -m iot.inventory {validate,topology,sql,health} (spec 001 developer tooling)."""
from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from ._support import EXAMPLE_INVENTORY, INVENTORY_FIXTURES

from iot.inventory.cli import main


def run(*argv: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = main(list(argv))
    return code, out.getvalue(), err.getvalue()


class CliTests(unittest.TestCase):
    def test_validate_ok(self):
        code, out, _ = run("validate", str(EXAMPLE_INVENTORY))
        self.assertEqual(code, 0)
        self.assertIn("OK", out)

    def test_validate_rejects(self):
        code, out, _ = run("validate", str(INVENTORY_FIXTURES / "invalid_duplicate_id.yaml"))
        self.assertEqual(code, 1)
        self.assertIn("leak_kitchen_01", out)

    def test_validate_flags_segmentation(self):
        code, out, _ = run("validate", str(INVENTORY_FIXTURES / "violation_guest_vlan_devices.yaml"))
        self.assertEqual(code, 1)
        self.assertIn("SAFETY_CRITICAL_ON_GUEST_VLAN", out)

    def test_topology_mermaid_and_json(self):
        code, out, _ = run("topology", str(EXAMPLE_INVENTORY))
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith("flowchart"))
        code, out, _ = run("topology", str(EXAMPLE_INVENTORY), "--format", "json")
        self.assertEqual(json.loads(out)["edge_box"], "edge-box")

    def test_sql(self):
        code, out, _ = run("sql", str(EXAMPLE_INVENTORY), "--correlation-id", "cli-corr")
        self.assertEqual(code, 0)
        self.assertIn("'cli-corr'", out)

    def test_sql_refuses_invalid_inventory(self):
        code, out, _ = run("sql", str(INVENTORY_FIXTURES / "invalid_missing_room.yaml"))
        self.assertEqual(code, 1)
        self.assertNotIn("BEGIN;", out)

    def test_health(self):
        obs = {"leak_kitchen_01": {"last_seen_at": "2026-12-09T03:30:00Z"},
               "zigbee-coordinator": {"last_seen_at": "2026-12-09T03:59:00Z"}}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "obs.json"
            path.write_text(json.dumps(obs), encoding="utf-8")
            code, out, _ = run("health", str(EXAMPLE_INVENTORY), "--observations", str(path),
                               "--now", "2026-12-09T04:00:00Z", "--correlation-id", "cli-sweep")
        self.assertEqual(code, 0)
        result = json.loads(out)
        self.assertEqual(result["states"]["leak_kitchen_01"]["status"], "offline")

    def test_usage_error(self):
        with self.assertRaises(SystemExit):
            run("bogus")


if __name__ == "__main__":
    unittest.main()
