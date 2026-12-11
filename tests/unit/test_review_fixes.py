"""Regression tests for the independent review of spec 001 (P1 #1, P2 #2-#4, P3 #5-#7, #10, #11).

Secret-looking keys/values are assembled at runtime so tests/check_repo.py never sees a literal `key: value` pair.
"""
from __future__ import annotations

import importlib.util
import re
import unittest

import yaml

from ._support import REAL_LOOKING_IP, REAL_LOOKING_MAC, ROOT, device, load_event, load_example, load_fixture, messages

from iot.inventory import (evaluate_health, health_sweep_sql, inventory_upsert_sql, observations_from_events,
                           prepare_inventory_load, sweep_from_db_state, validate_inventory)
from iot.inventory import rules as R

SAMPLE = "hunter" + "2hunter2"
SECRET_KEYS = ("wifiPassword", "wifi_passphrase", "adminPass", "wifi_password", "WifiPSK", "wpa2", "doorPin",
               "door_pin_code", "apiKey", "accessKey", "privateKey", "authToken", "clientSecret", "lockCode",
               "userCredential")
SAFE_KEYS = ("credential_alias", "ping_target", "spinner", "mapping", "passive", "bypass_mode", "compass_heading",
             "pinned")


def _load_check_repo():
    spec = importlib.util.spec_from_file_location("check_repo", ROOT / "tests" / "check_repo.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# --- P1 #1 -----------------------------------------------------------------------------------------------------
class SecretKeyTests(unittest.TestCase):
    def test_secret_key_matches_camel_case_and_passphrase(self):
        for key in SECRET_KEYS:
            self.assertTrue(R.is_secret_key(key), key)

    def test_secret_key_does_not_flag_ordinary_fields(self):
        for key in SAFE_KEYS:
            self.assertFalse(R.is_secret_key(key), key)

    def test_device_with_secret_fields_is_rejected_and_value_not_echoed(self):
        for key in SECRET_KEYS:
            inv = load_fixture("valid_minimal.yaml")
            device(inv, "lock_room1_01")[key] = SAMPLE
            result = validate_inventory(inv)
            self.assertFalse(result.ok, key)
            self.assertNotIn(SAMPLE, messages(result.errors))
            plan = prepare_inventory_load(inv)
            self.assertIsNone(plan["sql"], key)  # nothing reaches iot.device.attributes

    def test_check_repo_flags_camel_case_and_passphrase_lines(self):
        cr = _load_check_repo()
        for key in ("wifiPassword", "wifi_password", "wifi_passphrase", "adminPasscode"):
            line = key + ": " + SAMPLE
            hits = [m for m in cr.SECRET_KV.finditer(line)]
            self.assertTrue(hits, key)
            self.assertTrue(any(cr.is_password_key(m.group(1)) for m in hits), key)
        self.assertTrue(cr.PLACEHOLDER.match("<WIFI_PASSWORD>"))
        self.assertFalse([m for m in cr.SECRET_KV.finditer("wifiPassword: <WIFI_PASSWORD>")
                          if not cr.PLACEHOLDER.match(m.group(2))])


# --- P2 #2 / P3 #7 ------------------------------------------------------------------------------------------------
class UnknownSectionAndKeyScanTests(unittest.TestCase):
    def test_unknown_top_level_section_is_scanned_for_secrets(self):
        inv = load_fixture("valid_minimal.yaml")
        inv["wifi"] = {"pass" + "word": SAMPLE}
        result = validate_inventory(inv)
        self.assertFalse(result.ok)
        self.assertTrue(any(i.location == "wifi" for i in result.errors), messages(result.errors))
        self.assertNotIn(SAMPLE, messages(result.errors))

    def test_unknown_top_level_section_is_scanned_for_real_network_data(self):
        inv = load_fixture("valid_minimal.yaml")
        inv["wifi"] = {"ssid": "MyRealSSID", "gateway": REAL_LOOKING_IP}
        result = validate_inventory(inv)
        self.assertFalse(result.ok)
        text = messages(result.errors)
        self.assertNotIn("MyRealSSID", text)
        self.assertNotIn(REAL_LOOKING_IP, text)
        self.assertTrue(validate_inventory(inv, placeholder_only=False).ok)  # edge mode: real SSID/IP allowed

    def test_mapping_keys_are_scanned(self):
        for key in (REAL_LOOKING_IP, REAL_LOOKING_MAC):
            inv = load_fixture("valid_minimal.yaml")
            device(inv, "lock_room1_01")["notes"] = {key: "x"}
            result = validate_inventory(inv)
            self.assertFalse(result.ok, key)
            self.assertNotIn(key, messages(result.errors))
        inv = load_fixture("valid_minimal.yaml")
        device(inv, "lock_room1_01")["notes"] = {"ghp_" + "A" * 30: "x"}
        self.assertFalse(validate_inventory(inv, placeholder_only=False).ok)


# --- P2 #3 ----------------------------------------------------------------------------------------------------
class CorrelationIdTests(unittest.TestCase):
    EVIL = "x\nDROP TABLE iot.device; --"

    def test_correlation_id_rule(self):
        self.assertTrue(R.is_safe_correlation_id("test-corr-0104"))
        self.assertTrue(R.is_safe_correlation_id("6f1c:abc.def_1"))
        for bad in (self.EVIL, "", "a" * 129, "x'y", "ok\n", None, 7):
            self.assertFalse(R.is_safe_correlation_id(bad), repr(bad))

    def test_sql_generators_refuse_unsafe_correlation_id(self):
        inv = load_fixture("valid_minimal.yaml")
        with self.assertRaises(ValueError):
            inventory_upsert_sql(inv, self.EVIL)
        res = evaluate_health(inv, {}, "2026-12-09T04:00:00Z", correlation_id="ok-1")
        res["correlation_id"] = self.EVIL
        with self.assertRaises(ValueError):
            health_sweep_sql(res)

    def test_prepare_and_evaluate_replace_unsafe_correlation_id(self):
        inv = load_fixture("valid_minimal.yaml")
        plan = prepare_inventory_load(inv, correlation_id=self.EVIL)
        self.assertTrue(plan["valid"], plan["errors"])
        self.assertTrue(R.is_safe_correlation_id(plan["correlation_id"]))
        self.assertNotIn("DROP TABLE", plan["sql"])
        self.assertTrue(plan["sql"].splitlines()[1] == "BEGIN;")
        res = evaluate_health(inv, {}, "2026-12-09T04:00:00Z", correlation_id=self.EVIL)
        self.assertTrue(R.is_safe_correlation_id(res["correlation_id"]))
        self.assertNotIn("DROP TABLE", health_sweep_sql(res))

    def test_playbooks_sanitize_correlation_id(self):
        from .test_playbooks import load_playbook, run_python_step
        pb = load_playbook("inventory_load.yaml")
        result = run_python_step(pb, "validate", {
            "repo_root": str(ROOT), "inventory_path": str(ROOT / "config" / "devices.example.yaml"),
            "placeholder_only": True, "correlation_id": self.EVIL})
        self.assertTrue(result["valid"], result["errors"])
        self.assertNotIn("DROP TABLE", result["sql"] + result["reject_sql"])
        sweep = load_playbook("device_health_sweep.yaml")
        res = run_python_step(sweep, "evaluate", {
            "repo_root": str(ROOT), "now": "2026-12-09T04:00:00Z", "correlation_id": self.EVIL,
            "state": {"devices": [], "links": [], "health": [], "open_alerts": [], "open_tasks": []}})
        self.assertNotIn("DROP TABLE", res["sql"])
        ingest = yaml.safe_load((ROOT / "playbooks" / "ingest" / "device_event_ingest.yaml").read_text("utf-8"))
        ev = dict(load_event("sensor_heartbeat_ok.json"), correlation_id=self.EVIL)
        norm = run_python_step(ingest, "normalize", ev)
        self.assertTrue(R.is_safe_correlation_id(norm["correlation_id"]))


# --- P2 #4 ----------------------------------------------------------------------------------------------------
def _ingest():
    return yaml.safe_load((ROOT / "playbooks" / "ingest" / "device_event_ingest.yaml").read_text("utf-8"))


def apply_ingest(row: dict, norm: dict) -> dict:
    """In-memory model of the upsert_state UPDATE: last_seen_at only when seen; (last_state - remove) || patch."""
    row = dict(row)
    if norm["seen"]:
        ts = norm["ts"]
        row["last_seen_at"] = max(row["last_seen_at"], ts) if row.get("last_seen_at") else ts
    state = {k: v for k, v in (row.get("last_state") or {}).items() if k not in norm["state_remove"]}
    state.update(norm["state_patch"])
    row["last_state"] = state
    return row


class CloudReachabilityIngestTests(unittest.TestCase):
    def setUp(self):
        from .test_playbooks import run_python_step
        self.run_step = run_python_step
        self.pb = _ingest()

    def test_update_sql_is_not_skipped_for_missing_heartbeats(self):
        sql = next(s for s in self.pb["workflow"] if s["step"] == "upsert_state")["tool"]["command"]
        self.assertNotIn("AND FALSE", sql)
        self.assertNotIn("'TRUE' if normalize.seen else 'FALSE'", sql)
        self.assertIn("state_remove", sql)
        self.assertIn("state_patch", sql)

    def test_rendered_sql_for_missing_heartbeat(self):
        try:
            import jinja2
        except ImportError:  # pragma: no cover
            self.skipTest("jinja2 not available")
        norm = self.run_step(self.pb, "normalize", load_event("cloud_unreachable.json"))
        sql = next(s for s in self.pb["workflow"] if s["step"] == "upsert_state")["tool"]["command"]
        rendered = jinja2.Environment().from_string(sql).render(normalize=norm, workload={})
        self.assertIn("SET last_seen_at = last_seen_at", rendered)
        self.assertIn('"cloud_reachable":false', rendered.replace(" ", ""))

    def _row(self, dev):
        return {"device_id": dev, "last_seen_at": None, "last_state": {}}

    def _sweep(self, rows, now):
        inv = load_example()
        devices = []
        for d in inv["devices"]:
            row = rows.get(d["device_id"]) or {"last_seen_at": now, "last_state": {}}  # everyone else is fresh
            st = row["last_state"]
            devices.append({"device_id": d["device_id"], "device_type": d["device_type"], "room_id": d["room_id"],
                            "vlan": d.get("vlan"), "safety_critical": d["safety_critical"],
                            "monitored": d.get("monitored", True), "heartbeat_window_minutes": None,
                            "cloud_dependency": d.get("cloud_dependency"), "last_seen_at": row["last_seen_at"],
                            "battery_pct": 90, "cloud_reachable": st.get("cloud_reachable")})
        state = {"devices": devices, "links": [{"from_node": l["from"], "to_node": l["to"], "medium": l["medium"]}
                                               for l in inv["network_links"]],
                 "health": [], "open_alerts": [], "open_tasks": []}
        return sweep_from_db_state(state, now, policy=None, correlation_id="sweep-cloud")

    def test_cloud_outage_reaches_last_state_and_sweep(self):
        ev = load_event("cloud_unreachable.json")
        norm = self.run_step(self.pb, "normalize", ev)
        self.assertFalse(norm["seen"])
        row = apply_ingest({"device_id": ev["device_id"], "last_seen_at": "2026-12-09T02:00:00+00:00",
                            "last_state": {}}, norm)
        self.assertEqual(row["last_state"].get("cloud_reachable"), False)
        self.assertEqual(row["last_seen_at"], "2026-12-09T02:00:00+00:00")  # not refreshed
        self.assertNotIn("status", row["last_state"])  # "missing" is not device state
        res = self._sweep({ev["device_id"]: row}, ev["ts"])
        self.assertEqual(res["states"]["hvac_room1_01"]["status"], "cloud-unreachable")

    def test_normal_heartbeat_clears_cloud_flag(self):
        stale = {"device_id": "lock_room1_01", "last_seen_at": "2026-12-09T03:00:00+00:00",
                 "last_state": {"cloud_reachable": False, "battery_pct": 80}}
        ev = {"device_id": "lock_room1_01", "kind": "heartbeat", "ts": "2026-12-09T03:55:00+00:00",
              "correlation_id": "c-1", "payload": {"status": "ok", "battery_pct": 79}}
        row = apply_ingest(stale, self.run_step(self.pb, "normalize", ev))
        self.assertNotIn("cloud_reachable", row["last_state"])
        self.assertEqual(row["last_state"]["battery_pct"], 79)
        # and once it goes silent, the safety-critical lock is reported offline (not hidden as cloud-unreachable)
        res = self._sweep({"lock_room1_01": row}, "2026-12-09T05:00:00Z")
        self.assertEqual(res["states"]["lock_room1_01"]["status"], "offline")
        self.assertIn("lock_room1_01", {a["device_id"] for a in res["alerts_raise"]})

    def test_observations_clear_cloud_flag_on_normal_event(self):
        down = load_event("cloud_unreachable.json")
        up = {"device_id": "hvac_room1_01", "kind": "heartbeat", "ts": "2026-12-09T04:05:00Z",
              "payload": {"status": "ok"}}
        self.assertIs(observations_from_events([down])["hvac_room1_01"]["cloud_reachable"], False)
        self.assertNotIn("cloud_reachable", observations_from_events([down, up])["hvac_room1_01"])

    def test_ingest_rejects_unsafe_device_id_and_ts(self):
        ev = load_event("sensor_heartbeat_ok.json")
        self.assertFalse(self.run_step(self.pb, "normalize", dict(ev, device_id="x'; DROP"))["valid"])
        self.assertFalse(self.run_step(self.pb, "normalize", dict(ev, ts="now'); DROP"))["valid"])


# --- P3 #5 ----------------------------------------------------------------------------------------------------
class TrailingNewlineTests(unittest.TestCase):
    def test_patterns_reject_trailing_newline(self):
        self.assertFalse(R.ID_RE.match("lock_x\n"))
        self.assertFalse(R.ALIAS_NAME.match("alias\n"))
        self.assertFalse(R.GSM_PLACEHOLDER_REF.match("gsm://<GCP_PROJECT>/s\n"))
        self.assertFalse(R.GSM_REF.match("gsm://<GCP_PROJECT>/s\n"))
        self.assertFalse(R.TEN_ZERO_PLACEHOLDER.match("10.0.X.Y\n"))
        self.assertFalse(R.is_angle_placeholder("<X>\n"))
        self.assertFalse(R.PLACEHOLDER_MAC.match("aa:bb:cc:00:00:01\n"))

    def test_device_id_with_trailing_newline_is_rejected(self):
        inv = load_fixture("valid_minimal.yaml")
        device(inv, "lock_room1_01")["device_id"] = "lock_x\n"
        self.assertFalse(validate_inventory(inv).ok)


# --- P3 #6 ----------------------------------------------------------------------------------------------------
class NoEchoTests(unittest.TestCase):
    def test_invalid_references_do_not_echo_real_values(self):
        subnet = REAL_LOOKING_IP + "/24"
        inv = load_fixture("valid_minimal.yaml")
        d = device(inv, "lock_room1_01")
        d["room_id"] = REAL_LOOKING_IP
        d["vlan"] = subnet
        d["protocol"] = REAL_LOOKING_MAC
        d["cloud_dependency"] = REAL_LOOKING_IP
        inv["rooms"][0]["zone_id"] = REAL_LOOKING_IP
        inv["rooms"].append({"room_id": "extra", "zone_id": inv["zones"][0]["zone_id"], "kind": REAL_LOOKING_IP})
        inv["devices"].append(dict(d, device_id=REAL_LOOKING_IP, room_id=inv["rooms"][0]["room_id"], vlan="iot",
                                   protocol="zigbee", cloud_dependency=None))
        inv["network_links"].append({"from": REAL_LOOKING_MAC, "to": subnet, "medium": REAL_LOOKING_IP,
                                     "vlan": subnet})
        inv.setdefault("vlan_routes", []).append({"from": REAL_LOOKING_IP, "to": "internet"})
        inv["credentials"] = {REAL_LOOKING_IP: "gsm://<GCP_PROJECT>/x"}
        for mode in (True, False):
            result = validate_inventory(inv, placeholder_only=mode)
            self.assertFalse(result.ok)
            text = messages(result.errors + result.warnings)
            for value in (REAL_LOOKING_IP, subnet, REAL_LOOKING_MAC):
                self.assertNotIn(value, text, f"placeholder_only={mode}")

    def test_valid_identifiers_are_still_named(self):
        inv = load_fixture("valid_minimal.yaml")
        device(inv, "lock_room1_01")["room_id"] = "no_such_room"
        text = messages(validate_inventory(inv).errors)
        self.assertIn("'lock_room1_01'", text)
        self.assertIn("'no_such_room'", text)


# --- P3 #10 ---------------------------------------------------------------------------------------------------
class DeactivationTests(unittest.TestCase):
    def test_deactivation_closes_history_and_resolves_alerts_and_tasks(self):
        sql = inventory_upsert_sql(load_fixture("valid_minimal.yaml"), "corr-deact")
        body = sql[sql.index("-- devices no longer in the inventory file"):]
        body = body[:body.index("UPDATE iot.device SET active = false")]
        self.assertRegex(body, r"UPDATE iot\.device_room_history SET valid_to = now\(\)[\s\S]*valid_to IS NULL")
        self.assertRegex(body, r"UPDATE iot\.alert SET status = 'resolved'[\s\S]*resolution = 'deactivated'")
        self.assertRegex(body, r"UPDATE iot\.maintenance_task SET status = 'cancelled'[\s\S]*'deactivated'")
        self.assertIn("'alert_resolved'", body)
        self.assertLess(sql.index("UPDATE iot.device SET active = false"), sql.index("COMMIT;"))


# --- P3 #11 ---------------------------------------------------------------------------------------------------
class SchemaMigrationTests(unittest.TestCase):
    def test_new_columns_are_added_to_existing_tables(self):
        schema = (ROOT / "db" / "schema.sql").read_text(encoding="utf-8")
        added = {
            "iot.device": ("trunk_vlans", "install_date", "cloud_dependency", "monitored",
                           "heartbeat_window_minutes", "power_source", "attributes"),
            "iot.network_link": ("vlans", "source"),
        }
        for table, cols in added.items():
            for col in cols:
                self.assertRegex(schema, rf"ALTER TABLE {re.escape(table)}\s+ADD COLUMN IF NOT EXISTS {col}\b",
                                 f"{table}.{col}")
        # the index on network_link.source must come after the ALTER that creates the column
        self.assertLess(schema.index("ADD COLUMN IF NOT EXISTS source"), schema.index("network_link_source_idx"))


if __name__ == "__main__":
    unittest.main()
