"""SQL generation for the inventory load (US1-AS1/AS3, FR-003, FR-008) and the health sweep (US3, FR-008).

No database is used: these tests check structure, quoting, determinism and transactional wrapping of the generated
SQL. Execution against PostgreSQL 16 is an L1 test on the edge box staging stack (tasks.md T032).
Maps to TC-001-01, -03, -17, -19.
"""
from __future__ import annotations

import re
import unittest
from datetime import timedelta

from ._support import device, load_example, load_fixture, utc

from iot.inventory import (build_topology, evaluate_health, health_sweep_sql, inventory_upsert_sql,
                           prepare_inventory_load, sql_literal)

NOW = utc("2026-12-09T04:00:00Z")


def statements(sql: str) -> list[str]:
    body = "\n".join(l for l in sql.splitlines() if not l.lstrip().startswith("--"))
    return [s.strip() for s in body.split(";\n") if s.strip()]


class LiteralTests(unittest.TestCase):
    def test_literals(self):
        self.assertEqual(sql_literal(None), "NULL")
        self.assertEqual(sql_literal(True), "TRUE")
        self.assertEqual(sql_literal(7), "7")
        self.assertEqual(sql_literal("O'Brien"), "'O''Brien'")
        with self.assertRaises(ValueError):
            sql_literal("bad\x00value")


class InventorySqlTests(unittest.TestCase):
    def setUp(self):
        self.inv = load_example()
        self.sql = inventory_upsert_sql(self.inv, "corr-load-1")

    def test_single_transaction(self):  # all-or-nothing
        stmts = statements(self.sql)
        self.assertEqual(stmts[0], "BEGIN")
        self.assertEqual(stmts[-1].rstrip(";"), "COMMIT")
        self.assertEqual(len(re.findall(r"^BEGIN;$", self.sql, re.M)), 1)
        self.assertEqual(len(re.findall(r"^COMMIT;$", self.sql, re.M)), 1)

    def test_upsert_by_device_id_for_every_device(self):  # TC-001-01 / TC-001-03
        self.assertEqual(self.sql.count("ON CONFLICT (device_id) DO UPDATE"), len(self.inv["devices"]))
        for d in self.inv["devices"]:
            self.assertIn(sql_literal(d["device_id"]), self.sql)

    def test_zones_rooms_and_links_are_written(self):
        self.assertIn("INSERT INTO iot.zone", self.sql)
        self.assertIn("ON CONFLICT (zone_id) DO UPDATE", self.sql)
        self.assertIn("ON CONFLICT (room_id) DO UPDATE", self.sql)
        self.assertIn("DELETE FROM iot.network_link WHERE source = 'inventory'", self.sql)
        self.assertEqual(self.sql.count("'inventory')"), len(self.inv["network_links"]))

    def test_load_event_and_correlation_id(self):  # FR-008
        self.assertIn("'inventory_load'", self.sql)
        self.assertGreater(self.sql.count("'corr-load-1'"), len(self.inv["devices"]))

    def test_room_change_is_recorded_with_history(self):  # TC-001-03 / TC-001-19 / FR-003
        device(self.inv, "lock_room1_01")["room_id"] = "room-2"
        sql = inventory_upsert_sql(self.inv, "corr-move")
        block = sql[sql.index("-- device 'lock_room1_01'"):]
        block = block[:block.index("-- device '", 5)]
        self.assertIn("'room_change'", block)
        self.assertIn("d.room_id IS DISTINCT FROM 'room-2'", block)
        self.assertIn("UPDATE iot.device_room_history SET valid_to", block)
        self.assertIn("INSERT INTO iot.device_room_history", block)
        # the event is captured before the device row is overwritten
        self.assertLess(block.index("'room_change'"), block.index("INSERT INTO iot.device ("))

    def test_change_events_are_conditional_so_reloads_are_idempotent(self):  # TC-001-17
        for kind in ("device_added", "room_change", "device_updated"):
            for stmt in statements(self.sql):
                if f"'{kind}'" in stmt:
                    self.assertRegex(stmt, r"WHERE", f"{kind} event must be conditional")

    def test_devices_missing_from_file_are_deactivated_not_deleted(self):
        self.assertIn("SET active = false", self.sql)
        self.assertNotIn("DELETE FROM iot.device", self.sql)

    def test_deterministic(self):
        self.assertEqual(self.sql, inventory_upsert_sql(load_example(), "corr-load-1"))

    def test_quotes_are_escaped(self):
        device(self.inv, "hvac_room1_01")["vendor"] = "O'Cool"
        self.assertIn("'O''Cool'", inventory_upsert_sql(self.inv, "c"))

    def test_placeholder_network_values_become_null_typed_columns(self):
        device(self.inv, "hvac_room1_01")["ip"] = "10.0.X.Y"
        sql = inventory_upsert_sql(self.inv, "c")
        self.assertNotIn("'10.0.X.Y'::inet", sql)
        self.assertIn("'192.0.2.34'::inet", sql)
        self.assertIn("'aa:bb:cc:00:00:01'::macaddr", sql)

    def test_no_secret_material_in_sql(self):
        self.assertNotIn("gsm://", self.sql)  # aliases only; references stay in the credential store
        self.assertIn("'mrcool_api'", self.sql)

    def test_segmentation_violations_are_logged(self):  # FR-005 + FR-008
        inv = load_fixture("violation_guest_vlan_devices.yaml")
        sql = inventory_upsert_sql(inv, "c", topology=build_topology(inv))
        self.assertEqual(sql.count("'segmentation_violation'"), 2)

    def test_prepare_counts(self):
        plan = prepare_inventory_load(self.inv, correlation_id="c")
        self.assertEqual(plan["counts"], {"zones": 4, "rooms": 7, "devices": len(self.inv["devices"]),
                                          "network_links": len(self.inv["network_links"]), "violations": 0})
        self.assertEqual(plan["correlation_id"], "c")


class HealthSqlTests(unittest.TestCase):
    def setUp(self):
        inv = load_example()
        obs = {d["device_id"]: {"last_seen_at": (NOW - timedelta(minutes=1)).isoformat(), "battery_pct": 90}
               for d in inv["devices"]}
        obs["leak_kitchen_01"]["last_seen_at"] = (NOW - timedelta(minutes=30)).isoformat()
        obs["motion_common_01"]["battery_pct"] = 10
        previous = {d["device_id"]: "online" for d in inv["devices"]}
        self.result = evaluate_health(inv, obs, NOW, previous=previous, correlation_id="sweep-9",
                                      open_alerts=[("window_room1_01", "device_offline")])
        self.sql = health_sweep_sql(self.result)

    def test_transactional(self):
        stmts = statements(self.sql)
        self.assertEqual(stmts[0], "BEGIN")
        self.assertEqual(stmts[-1].rstrip(";"), "COMMIT")

    def test_health_state_upsert_for_every_device(self):
        self.assertIn("INSERT INTO iot.device_health", self.sql)
        self.assertIn("ON CONFLICT (device_id) DO UPDATE", self.sql)
        self.assertIn("'2026-12-09T04:00:00+00:00'::timestamptz", self.sql)

    def test_alert_raise_is_idempotent(self):  # TC-001-06
        self.assertIn("INSERT INTO iot.alert", self.sql)
        self.assertIn("ON CONFLICT (device_id, kind) WHERE status <> 'resolved' DO NOTHING", self.sql)
        self.assertIn("'alert_raised'", self.sql)
        self.assertIn("'sweep-9:leak_kitchen_01'", self.sql)

    def test_alert_auto_resolve(self):  # TC-001-08
        self.assertIn("UPDATE iot.alert SET status = 'resolved'", self.sql)
        self.assertIn("'alert_resolved'", self.sql)

    def test_battery_task(self):  # TC-001-07
        self.assertIn("INSERT INTO iot.maintenance_task", self.sql)
        self.assertIn("'replace_battery'", self.sql)

    def test_transition_events(self):  # FR-008
        self.assertEqual(self.sql.count("'health_transition'"), len(self.result["transitions"]))


if __name__ == "__main__":
    unittest.main()
