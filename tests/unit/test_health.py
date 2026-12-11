"""US3 — device health sweep (spec 001: US3-AS1/AS2/AS3, FR-006/FR-007/FR-008, edge cases).

Maps to TC-001-06..-09, -16, -21.
"""
from __future__ import annotations

import unittest
from datetime import timedelta

from ._support import load_event, load_example, utc

from iot.inventory import HealthPolicy, evaluate_health, observations_from_events, sweep_from_db_state

NOW = utc("2026-12-09T04:00:00Z")
BATTERY = {"leak_kitchen_01", "motion_common_01", "window_room1_01", "lock_room1_01"}


def healthy_observations(inv, now=NOW):
    obs = {}
    for d in inv["devices"]:
        o = {"last_seen_at": (now - timedelta(minutes=1)).isoformat()}
        if d["device_id"] in BATTERY:
            o["battery_pct"] = 90
        obs[d["device_id"]] = o
    return obs


class HealthTestCase(unittest.TestCase):
    def setUp(self):
        self.inv = load_example()
        self.obs = healthy_observations(self.inv)
        self.baseline = evaluate_health(self.inv, self.obs, NOW, correlation_id="sweep-0")
        self.previous = {k: v["status"] for k, v in self.baseline["states"].items()}

    def sweep(self, obs=None, now=NOW, **kw):
        kw.setdefault("previous", self.previous)
        kw.setdefault("correlation_id", "sweep-1")
        return evaluate_health(self.inv, obs if obs is not None else self.obs, now, **kw)

    def status(self, result, device_id):
        return result["states"][device_id]["status"]


class BaselineTests(HealthTestCase):
    def test_all_monitored_devices_online(self):
        for device_id, state in self.baseline["states"].items():
            self.assertIn(state["status"], {"online", "unmonitored"}, device_id)
        self.assertEqual(self.baseline["alerts_raise"], [])
        self.assertEqual(self.status(self.baseline, "core-switch"), "unmonitored")
        self.assertEqual(self.baseline["summary"]["severity"], "ok")

    def test_first_sweep_records_transitions_from_unknown(self):
        self.assertTrue(all(t["from"] == "unknown" for t in self.baseline["transitions"]))

    def test_steady_state_has_no_transitions(self):
        self.assertEqual(self.sweep()["transitions"], [])


class OfflineTests(HealthTestCase):
    def test_safety_critical_leak_sensor_goes_offline_and_alerts(self):  # TC-001-06 / US3-AS1
        event = load_event("sensor_heartbeat_missing.json")
        self.obs.update(observations_from_events([event]))
        result = self.sweep(now=utc(event["ts"]))
        self.assertEqual(self.status(result, "leak_kitchen_01"), "offline")
        alerts = [a for a in result["alerts_raise"] if a["device_id"] == "leak_kitchen_01"]
        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0]["kind"], "device_offline")
        self.assertEqual(alerts[0]["severity"], "critical")
        t = next(t for t in result["transitions"] if t["device_id"] == "leak_kitchen_01")
        self.assertEqual((t["from"], t["to"]), ("online", "offline"))
        self.assertEqual(t["correlation_id"], alerts[0]["correlation_id"])
        self.assertTrue(t["correlation_id"].startswith("sweep-1"))
        self.assertIn("leak_kitchen_01", result["summary"]["critical"])

    def test_already_open_alert_is_not_raised_twice(self):
        self.obs["leak_kitchen_01"]["last_seen_at"] = (NOW - timedelta(minutes=30)).isoformat()
        result = self.sweep(open_alerts=[("leak_kitchen_01", "device_offline")])
        self.assertEqual(result["alerts_raise"], [])

    def test_heartbeat_window_is_per_type_and_configurable(self):  # TC-001-21 / FR-007
        self.obs["leak_kitchen_01"]["last_seen_at"] = (NOW - timedelta(minutes=16)).isoformat()
        self.obs["motion_common_01"]["last_seen_at"] = (NOW - timedelta(minutes=30)).isoformat()
        self.obs["valve_water_main_01"]["last_seen_at"] = (NOW - timedelta(minutes=16)).isoformat()
        result = self.sweep()
        self.assertEqual(self.status(result, "leak_kitchen_01"), "offline")       # 15 min (by type)
        self.assertEqual(self.status(result, "valve_water_main_01"), "offline")   # 15 min (safety default)
        self.assertEqual(self.status(result, "motion_common_01"), "online")       # 60 min default
        self.assertEqual(result["states"]["leak_kitchen_01"]["window_minutes"], 15)
        relaxed = HealthPolicy.from_mapping({"window_minutes_by_type": {"water_leak": 30}})
        self.assertEqual(self.status(self.sweep(policy=relaxed), "leak_kitchen_01"), "online")

    def test_non_safety_offline_device_raises_warning(self):
        self.obs["motion_common_01"]["last_seen_at"] = (NOW - timedelta(minutes=90)).isoformat()
        alert = next(a for a in self.sweep()["alerts_raise"] if a["device_id"] == "motion_common_01")
        self.assertEqual(alert["severity"], "warning")

    def test_never_seen_device_is_offline(self):
        del self.obs["propane_utility_01"]
        result = self.sweep()
        self.assertEqual(self.status(result, "propane_utility_01"), "offline")
        self.assertIn("never seen", " ".join(result["states"]["propane_utility_01"]["reasons"]))

    def test_edge_box_is_online_while_sweep_runs(self):
        del self.obs["edge-box"]
        self.assertEqual(self.status(self.sweep(), "edge-box"), "online")


class DegradedTests(HealthTestCase):
    def test_low_battery_marks_degraded_with_replace_battery_task(self):  # TC-001-07 / US3-AS2
        self.obs.update(observations_from_events([load_event("sensor_battery_low.json")]))
        result = self.sweep()
        self.assertEqual(self.status(result, "motion_common_01"), "degraded")
        tasks = [t for t in result["tasks_open"] if t["device_id"] == "motion_common_01"]
        self.assertEqual([t["kind"] for t in tasks], ["replace_battery"])
        self.assertEqual(result["alerts_raise"], [])

    def test_battery_task_not_duplicated_and_resolved_after_replacement(self):
        self.obs["motion_common_01"]["battery_pct"] = 15
        open_tasks = [("motion_common_01", "replace_battery")]
        self.assertEqual(self.sweep(open_tasks=open_tasks)["tasks_open"], [])
        self.obs["motion_common_01"]["battery_pct"] = 100
        result = self.sweep(open_tasks=open_tasks)
        self.assertEqual([t["device_id"] for t in result["tasks_resolve"]], ["motion_common_01"])


class RecoveryTests(HealthTestCase):
    def test_offline_device_recovers_and_alert_auto_resolves(self):  # TC-001-08 / US3-AS3
        previous = dict(self.previous, leak_kitchen_01="offline")
        event = load_event("sensor_heartbeat_ok.json")
        self.obs.update(observations_from_events([event]))
        result = self.sweep(now=utc(event["ts"]), previous=previous,
                            open_alerts=[{"device_id": "leak_kitchen_01", "kind": "device_offline"}])
        self.assertEqual(self.status(result, "leak_kitchen_01"), "online")
        self.assertEqual([(a["device_id"], a["kind"]) for a in result["alerts_resolve"]],
                         [("leak_kitchen_01", "device_offline")])
        t = next(t for t in result["transitions"] if t["device_id"] == "leak_kitchen_01")
        self.assertEqual((t["from"], t["to"]), ("offline", "online"))


class EdgeCaseTests(HealthTestCase):
    def test_cloud_only_device_is_cloud_unreachable_not_offline(self):  # TC-001-09
        self.obs.update(observations_from_events([load_event("cloud_unreachable.json")]))
        result = self.sweep()
        self.assertEqual(self.status(result, "hvac_room1_01"), "cloud-unreachable")
        self.assertEqual([a for a in result["alerts_raise"] if a["device_id"] == "hvac_room1_01"], [])

    def test_unreachable_cloud_list_marks_dependants(self):  # TC-001-09
        self.obs["lock_room1_01"]["last_seen_at"] = (NOW - timedelta(hours=2)).isoformat()
        result = self.sweep(unreachable_clouds=["lock-vendor-cloud"])
        self.assertEqual(self.status(result, "lock_room1_01"), "cloud-unreachable")

    def test_children_of_offline_coordinator_are_unreachable_via_parent(self):  # TC-001-16
        coord = load_event("coordinator_heartbeat_missing.json")
        self.obs.update(observations_from_events([coord]))
        for child in ("leak_kitchen_01", "motion_common_01", "window_room1_01"):
            self.obs[child]["last_seen_at"] = (NOW - timedelta(hours=1)).isoformat()
        result = self.sweep(now=utc(coord["ts"]))
        self.assertEqual(self.status(result, "zigbee-coordinator"), "offline")
        for child in ("leak_kitchen_01", "motion_common_01", "window_room1_01"):
            self.assertEqual(self.status(result, child), "unreachable-via-parent", child)
            self.assertEqual(result["states"][child]["via"], "zigbee-coordinator")
        self.assertEqual([a["device_id"] for a in result["alerts_raise"]], ["zigbee-coordinator"])
        alert = result["alerts_raise"][0]
        self.assertEqual(alert["severity"], "critical")  # a safety-critical leak sensor is behind it
        self.assertIn("leak_kitchen_01", alert["details"]["affected_safety_critical"])

    def test_unmonitored_infrastructure_does_not_hide_children(self):
        self.assertEqual(self.status(self.baseline, "core-switch"), "unmonitored")
        self.assertEqual(self.status(self.baseline, "hvac_room1_01"), "online")


class DbStateTests(HealthTestCase):
    def test_sweep_from_db_rows_matches_in_memory_sweep(self):  # playbook path
        self.obs.update(observations_from_events([load_event("sensor_heartbeat_missing.json")]))
        devices = []
        for d in self.inv["devices"]:
            o = self.obs.get(d["device_id"], {})
            devices.append({
                "device_id": d["device_id"], "device_type": d["device_type"], "room_id": d["room_id"],
                "vlan": d.get("vlan"), "safety_critical": d["safety_critical"],
                "monitored": d.get("monitored", True), "heartbeat_window_minutes": None,
                "cloud_dependency": d.get("cloud_dependency"), "last_seen_at": o.get("last_seen_at"),
                "battery_pct": o.get("battery_pct"), "cloud_reachable": o.get("cloud_reachable"),
            })
        state = {
            "devices": devices,
            "links": [{"from_node": l["from"], "to_node": l["to"], "medium": l["medium"]}
                      for l in self.inv["network_links"]],
            "health": [{"device_id": k, "status": v} for k, v in self.previous.items()],
            "open_alerts": [], "open_tasks": [],
        }
        policy = HealthPolicy.from_mapping(self.inv["health_policy"])
        from_db = sweep_from_db_state(state, NOW, policy=policy, correlation_id="sweep-1")
        in_mem = self.sweep()
        self.assertEqual({k: v["status"] for k, v in from_db["states"].items()},
                         {k: v["status"] for k, v in in_mem["states"].items()})
        self.assertEqual(from_db["alerts_raise"], in_mem["alerts_raise"])


if __name__ == "__main__":
    unittest.main()
