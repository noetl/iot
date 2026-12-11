"""Playbook wiring for spec 001 (L1-lite): the python steps of the DRAFT playbooks are executed in-process with a
stubbed `input_data`, exactly as NoETL's python tool would hand it over (DRAFT contract: `input_data` in, `result`
out). No NoETL, database or network is involved. Maps to TC-001-01/-02 (inventory_load) and TC-001-06 (sweep).
"""
from __future__ import annotations

import unittest

import yaml

from ._support import EXAMPLE_INVENTORY, INVENTORY_FIXTURES, ROOT, load_event, load_example

PLAYBOOKS = ROOT / "playbooks" / "inventory"


def load_playbook(name: str) -> dict:
    return yaml.safe_load((PLAYBOOKS / name).read_text(encoding="utf-8"))


def step(pb: dict, name: str) -> dict:
    return next(s for s in pb["workflow"] if s["step"] == name)


def run_python_step(pb: dict, name: str, input_data: dict) -> dict:
    code = step(pb, name)["tool"]["code"]
    ns = {"input_data": input_data}
    exec(compile(code, f"{name}.py", "exec"), ns)  # noqa: S102 - repo-local playbook code under test
    return ns["result"]


class InventoryLoadPlaybookTests(unittest.TestCase):
    def setUp(self):
        self.pb = load_playbook("inventory_load.yaml")

    def test_header_and_steps(self):
        text = (PLAYBOOKS / "inventory_load.yaml").read_text(encoding="utf-8")
        self.assertIn("DRAFT", text.splitlines()[0])
        self.assertEqual(self.pb["apiVersion"], "noetl.io/v2")
        names = [s["step"] for s in self.pb["workflow"]]
        for required in ("start", "validate", "apply", "reject", "end"):
            self.assertIn(required, names)

    def test_apply_is_gated_on_validation(self):
        arcs = step(self.pb, "validate")["next"]["arcs"]
        self.assertEqual(arcs[0]["step"], "apply")
        self.assertIn("validate.valid", arcs[0]["when"])

    def test_validate_step_accepts_example(self):  # TC-001-01
        result = run_python_step(self.pb, "validate", {
            "repo_root": str(ROOT), "inventory_path": str(EXAMPLE_INVENTORY),
            "placeholder_only": True, "correlation_id": "pb-corr-1"})
        self.assertTrue(result["valid"], result["errors"])
        self.assertIn("COMMIT;", result["sql"])
        self.assertEqual(result["correlation_id"], "pb-corr-1")

    def test_validate_step_rejects_invalid_inventory_without_sql(self):  # TC-001-02
        result = run_python_step(self.pb, "validate", {
            "repo_root": str(ROOT), "inventory_path": str(INVENTORY_FIXTURES / "invalid_missing_room.yaml"),
            "placeholder_only": True, "correlation_id": ""})
        self.assertFalse(result["valid"])
        self.assertIsNone(result["sql"])
        self.assertTrue(any("leak_kitchen_01" in e for e in result["errors"]))
        self.assertTrue(result["correlation_id"])  # generated when not supplied

    def test_validate_step_reports_unreadable_file(self):
        result = run_python_step(self.pb, "validate", {
            "repo_root": str(ROOT), "inventory_path": str(ROOT / "config" / "does-not-exist.yaml"),
            "placeholder_only": True})
        self.assertFalse(result["valid"])
        self.assertIsNone(result["sql"])


class HealthSweepPlaybookTests(unittest.TestCase):
    def setUp(self):
        self.pb = load_playbook("device_health_sweep.yaml")

    def test_evaluate_step_raises_alert_for_missing_heartbeat(self):  # TC-001-06
        inv = load_example()
        event = load_event("sensor_heartbeat_missing.json")
        devices = []
        for d in inv["devices"]:
            last_seen = event["payload"]["last_seen_at"] if d["device_id"] == event["device_id"] \
                else "2026-12-09T03:59:00Z"
            devices.append({"device_id": d["device_id"], "device_type": d["device_type"],
                            "room_id": d["room_id"], "vlan": d.get("vlan"),
                            "safety_critical": d["safety_critical"], "monitored": d.get("monitored", True),
                            "heartbeat_window_minutes": None, "cloud_dependency": d.get("cloud_dependency"),
                            "last_seen_at": last_seen, "battery_pct": 80, "cloud_reachable": None})
        state = {"devices": devices,
                 "links": [{"from_node": l["from"], "to_node": l["to"], "medium": l["medium"]}
                           for l in inv["network_links"]],
                 "health": [{"device_id": d["device_id"], "status": "online"} for d in inv["devices"]],
                 "open_alerts": [], "open_tasks": []}
        result = run_python_step(self.pb, "evaluate", {
            "repo_root": str(ROOT), "state": state, "now": event["ts"], "correlation_id": "sweep-pb",
            "policy": inv["health_policy"], "unreachable_clouds": []})
        self.assertEqual(result["alert_count"], 1)
        self.assertEqual(result["critical"], ["leak_kitchen_01"])
        self.assertIn("INSERT INTO iot.alert", result["sql"])
        self.assertIn("leak_kitchen_01", result["message"])

    def test_evaluate_step_accepts_rows_shape(self):
        # NoETL postgres results may arrive as a list of rows; the step accepts [ {devices: ..., ...} ] too.
        result = run_python_step(self.pb, "evaluate", {
            "repo_root": str(ROOT), "now": "2026-12-09T04:00:00Z", "correlation_id": "sweep-empty",
            "state": [{"devices": [], "links": [], "health": [], "open_alerts": [], "open_tasks": []}]})
        self.assertEqual(result["alert_count"], 0)
        self.assertIn("COMMIT;", result["sql"])


class IngestPlaybookTests(unittest.TestCase):
    def test_missing_heartbeat_does_not_refresh_last_seen(self):  # TC-001-22
        pb = yaml.safe_load((ROOT / "playbooks" / "ingest" / "device_event_ingest.yaml").read_text("utf-8"))
        event = load_event("sensor_heartbeat_missing.json")
        result = run_python_step(pb, "normalize", event)
        self.assertFalse(result["seen"])
        ok = run_python_step(pb, "normalize", load_event("sensor_heartbeat_ok.json"))
        self.assertTrue(ok["seen"])


if __name__ == "__main__":
    unittest.main()
