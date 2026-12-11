"""US1 — inventory load + validation (spec 001: US1-AS1/AS2, FR-001/FR-002/FR-003, edge cases, SC-004).

Maps to tests/acceptance/001-device-inventory-topology.md TC-001-01, -02, -10..-13, -20.
"""
from __future__ import annotations

import unittest

from ._support import (EXAMPLE_INVENTORY, INVENTORY_FIXTURES, REAL_LOOKING_IP, REAL_LOOKING_MAC,
                       REAL_LOOKING_PUBLIC_IP, clone, device, load_example, load_fixture, messages)

from iot.inventory import (InventoryValidationError, load_inventory, load_validated_inventory,
                           prepare_inventory_load, validate_inventory)


class ValidInventoryTests(unittest.TestCase):
    def test_example_inventory_is_valid(self):  # TC-001-01 precondition
        result = validate_inventory(load_example())
        self.assertTrue(result.ok, messages(result.errors))
        self.assertEqual(result.warnings, [], messages(result.warnings))

    def test_minimal_fixture_is_valid(self):
        result = validate_inventory(load_fixture("valid_minimal.yaml"))
        self.assertTrue(result.ok, messages(result.errors))

    def test_load_validated_inventory_from_path(self):
        inv = load_validated_inventory(EXAMPLE_INVENTORY)
        self.assertIn("edge-box", {d["device_id"] for d in inv["devices"]})

    def test_example_covers_rooms_zones_four_vlans_and_links(self):
        inv = load_example()
        self.assertEqual({v["name"] for v in inv["vlans"]}, {"mgmt", "iot", "cameras", "guest"})
        self.assertGreaterEqual(len(inv["rooms"]), 5)
        self.assertGreaterEqual(len(inv["zones"]), 4)
        self.assertGreaterEqual(len(inv["network_links"]), len(inv["devices"]) - 1)

    def test_placeholder_forms_are_accepted(self):
        inv = load_fixture("valid_minimal.yaml")
        device(inv, "lock_room1_01")["ip"] = "10.0.X.Y"
        device(inv, "ap-1")["ip"] = "198.51.100.7"
        device(inv, "edge-box")["ip"] = "203.0.113.9"
        device(inv, "lock_room1_01")["mac"] = "<LOCK_MAC>"
        device(inv, "lock_room1_01")["credential_alias"] = "gsm://<GCP_PROJECT>/iot-lock-api"
        result = validate_inventory(inv)
        self.assertTrue(result.ok, messages(result.errors))

    def test_validation_does_not_mutate_input(self):
        inv = load_fixture("valid_minimal.yaml")
        before = clone(inv)
        validate_inventory(inv)
        self.assertEqual(inv, before)


class RejectionTests(unittest.TestCase):
    def assertRejected(self, inv, *needles, placeholder_only=True):
        result = validate_inventory(inv, placeholder_only=placeholder_only)
        self.assertFalse(result.ok, "expected the inventory to be rejected")
        text = messages(result.errors)
        for needle in needles:
            self.assertIn(needle, text)
        return text

    def test_missing_room_is_rejected_naming_entries(self):  # TC-001-02
        text = self.assertRejected(load_fixture("invalid_missing_room.yaml"),
                                   "'leak_kitchen_01'", "room_id", "'motion_attic_01'", "'attic'")
        self.assertIn("devices[2]", text)

    def test_literal_secret_is_rejected_without_echoing_it(self):  # TC-001-02
        text = self.assertRejected(load_fixture("invalid_literal_secret.yaml"),
                                   "'lock_room1_01'", "credential_alias", "'hvac_room1_01'", "wifi_psk")
        self.assertNotIn("Hunter2", text)
        self.assertNotIn("correct-horse", text)

    def test_secret_named_field_is_rejected(self):
        inv = load_fixture("valid_minimal.yaml")
        device(inv, "lock_room1_01")["pass" + "word"] = "<LOCK_PASSWORD>"
        self.assertRejected(inv, "'lock_room1_01'", "pass" + "word")

    def test_token_shaped_value_is_rejected_anywhere(self):
        inv = load_fixture("valid_minimal.yaml")
        device(inv, "motion_kitchen_01")["notes"] = "gh" + "p_" + "A1b2C3d4E5f6G7h8I9j0K1l2"
        self.assertRejected(inv, "'motion_kitchen_01'", "notes")

    def test_url_with_embedded_credentials_is_rejected_even_in_edge_mode(self):
        inv = load_fixture("valid_minimal.yaml")
        device(inv, "ap-1")["admin_url"] = "rtsp://" + "viewer" + ":" + "pw" + "@" + "<CAM_HOST>/s1"
        self.assertRejected(inv, "'ap-1'", "admin_url", placeholder_only=False)

    def test_credentials_map_must_hold_gsm_references(self):
        inv = load_fixture("valid_minimal.yaml")
        inv["credentials"]["lock_api"] = "not-a-gsm-reference"
        text = self.assertRejected(inv, "credentials", "lock_api", "gsm://<GCP_PROJECT>/")
        self.assertNotIn("not-a-gsm-reference", text)

    def test_real_gcp_project_only_allowed_in_edge_mode(self):
        inv = load_fixture("valid_minimal.yaml")
        inv["credentials"]["lock_api"] = "gsm://ranch-iot-prod/iot-lock-api"
        self.assertRejected(inv, "lock_api")
        self.assertTrue(validate_inventory(inv, placeholder_only=False).ok)

    def test_unknown_credential_alias_is_rejected(self):
        inv = load_fixture("valid_minimal.yaml")
        device(inv, "lock_room1_01")["credential_alias"] = "frigate_api"
        self.assertRejected(inv, "'lock_room1_01'", "credential_alias")

    def test_duplicate_device_id_is_rejected(self):  # TC-001-10
        self.assertRejected(load_fixture("invalid_duplicate_id.yaml"),
                            "devices[3] 'leak_kitchen_01'", "duplicate device_id", "devices[2]")

    def test_duplicate_mac_placeholder_is_rejected(self):  # TC-001-11
        self.assertRejected(load_fixture("invalid_duplicate_mac.yaml"),
                            "'energy_main_01'", "duplicate mac", "'hvac_room1_01'")

    def test_real_looking_network_data_is_rejected_in_git_mode(self):  # TC-001-12 / SC-004
        text = self.assertRejected(load_fixture("invalid_real_network_data.yaml"),
                                   "'hvac_room1_01'", "'energy_main_01'", "'cam_exterior_01'", "stream_url")
        for value in (REAL_LOOKING_IP, REAL_LOOKING_MAC, REAL_LOOKING_PUBLIC_IP):
            self.assertNotIn(value, text, "validator must not echo real network data")

    def test_real_network_data_is_accepted_in_edge_mode(self):  # TC-001-12
        result = validate_inventory(load_fixture("invalid_real_network_data.yaml"), placeholder_only=False)
        self.assertTrue(result.ok, messages(result.errors))

    def test_real_looking_ip_in_free_text_is_rejected(self):
        inv = load_fixture("valid_minimal.yaml")
        device(inv, "motion_kitchen_01")["notes"] = "moved from " + REAL_LOOKING_IP
        self.assertRejected(inv, "'motion_kitchen_01'", "notes")

    def test_real_ssid_is_rejected_in_git_mode(self):
        inv = load_fixture("valid_minimal.yaml")
        device(inv, "ap-1")["ssid_guest"] = "RanchGuestNet"
        self.assertRejected(inv, "'ap-1'", "ssid_guest")

    def test_invalid_references_are_rejected(self):  # TC-001-13
        inv = load_fixture("valid_minimal.yaml")
        device(inv, "motion_kitchen_01")["protocol"] = "carrier_pigeon"
        device(inv, "lock_room1_01")["vlan"] = "dmz"
        device(inv, "leak_kitchen_01")["safety_critical"] = "yes"
        device(inv, "lock_room1_01")["cloud_dependency"] = "unknown-cloud"
        inv["rooms"][0]["zone_id"] = "nowhere"
        inv["network_links"].append({"from": "leak_kitchen_01", "to": "ghost-hub", "medium": "zigbee"})
        self.assertRejected(inv, "carrier_pigeon", "'dmz'", "safety_critical", "unknown-cloud",
                            "'nowhere'", "'ghost-hub'")

    def test_device_must_have_exactly_one_vlan(self):  # TC-001-04 (validation side)
        inv = load_fixture("valid_minimal.yaml")
        device(inv, "lock_room1_01")["vlan"] = ["iot", "guest"]
        self.assertRejected(inv, "'lock_room1_01'", "exactly one VLAN")

    def test_ip_device_requires_vlan(self):
        inv = load_fixture("valid_minimal.yaml")
        del device(inv, "lock_room1_01")["vlan"]
        self.assertRejected(inv, "'lock_room1_01'", "vlan")

    def test_exactly_one_edge_box(self):
        inv = load_fixture("valid_minimal.yaml")
        device(inv, "edge-box")["device_type"] = "switch"
        self.assertRejected(inv, "edge_box")

    def test_camera_in_guest_room_is_rejected(self):  # TC-001-20, Constitution III
        self.assertRejected(load_fixture("invalid_camera_in_guest_room.yaml"), "'cam_room1_01'", "guest room")

    def test_top_level_must_be_a_mapping(self):
        result = validate_inventory(["not", "a", "mapping"])
        self.assertFalse(result.ok)


class AllOrNothingTests(unittest.TestCase):
    def test_load_validated_raises_with_all_issues(self):  # TC-001-02
        with self.assertRaises(InventoryValidationError) as ctx:
            load_validated_inventory(INVENTORY_FIXTURES / "invalid_missing_room.yaml")
        self.assertGreaterEqual(len(ctx.exception.issues), 2)
        self.assertIn("leak_kitchen_01", str(ctx.exception))

    def test_prepare_returns_no_sql_for_invalid_inventory(self):  # no partial writes
        plan = prepare_inventory_load(load_fixture("invalid_literal_secret.yaml"), correlation_id="corr-x")
        self.assertFalse(plan["valid"])
        self.assertIsNone(plan["sql"])
        self.assertTrue(plan["errors"])

    def test_prepare_returns_sql_for_valid_inventory(self):  # TC-001-01
        plan = prepare_inventory_load(load_example(), correlation_id="corr-ok")
        self.assertTrue(plan["valid"], plan["errors"])
        self.assertIn("corr-ok", plan["sql"])
        self.assertEqual(plan["counts"]["devices"], len(load_example()["devices"]))
        self.assertEqual(plan["violations"], [])

    def test_load_inventory_reads_yaml(self):
        self.assertEqual(load_inventory(EXAMPLE_INVENTORY)["version"], 1)


if __name__ == "__main__":
    unittest.main()
