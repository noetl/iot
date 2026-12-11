"""US2 — network topology + segmentation (spec 001: US2-AS1/AS2, FR-004, FR-005, FR-009).

Maps to TC-001-04, -05, -14, -15, -18.
"""
from __future__ import annotations

import json
import unittest

from ._support import device, load_example, load_fixture

from iot.inventory import build_topology, render_mermaid
from iot.inventory.rules import VLAN_NAMES


def codes(topo, node=None):
    return {v["code"] for v in topo["violations"] if node is None or v.get("node") == node}


class ExampleTopologyTests(unittest.TestCase):
    def setUp(self):
        self.inv = load_example()
        self.topo = build_topology(self.inv)
        self.nodes = {n["id"]: n for n in self.topo["nodes"]}

    def test_every_device_has_path_to_edge_box(self):  # TC-001-04 / US2-AS1
        self.assertEqual(self.topo["edge_box"], "edge-box")
        for d in self.inv["devices"]:
            n = self.nodes[d["device_id"]]
            self.assertTrue(n["reachable"], d["device_id"])
            self.assertEqual(n["path"][0], d["device_id"])
            self.assertEqual(n["path"][-1], "edge-box")

    def test_every_device_has_exactly_one_vlan(self):  # TC-001-04 / US2-AS1
        for d in self.inv["devices"]:
            vlan = self.nodes[d["device_id"]]["vlan"]
            self.assertIsInstance(vlan, str, d["device_id"])
            self.assertIn(vlan, VLAN_NAMES)

    def test_radio_devices_inherit_vlan_and_parent_from_coordinator(self):
        leak = self.nodes["leak_kitchen_01"]
        self.assertEqual(leak["parent"], "zigbee-coordinator")
        self.assertEqual(leak["vlan"], "iot")
        self.assertTrue(leak["vlan_inherited"])
        self.assertEqual(self.nodes["cam_exterior_01"]["vlan"], "cameras")

    def test_example_has_no_violations_or_warnings(self):
        self.assertEqual(self.topo["violations"], [])
        self.assertEqual(self.topo["warnings"], [])
        self.assertTrue(self.topo["ok"])

    def test_zone_is_derived_from_room(self):
        self.assertEqual(self.nodes["hvac_room1_01"]["zone_id"], "guest-wing")

    def test_cloud_services_are_nodes_but_not_on_lan_paths(self):
        cloud = self.nodes["mrcool-cloud"]
        self.assertEqual(cloud["kind"], "cloud")
        for n in self.topo["nodes"]:
            if n["kind"] == "device":
                self.assertNotIn("mrcool-cloud", n["path"])

    def test_topology_is_json_serialisable_and_deterministic(self):  # FR-009
        self.assertEqual(json.dumps(self.topo, sort_keys=True),
                         json.dumps(build_topology(load_example()), sort_keys=True))


class SegmentationTests(unittest.TestCase):
    def test_safety_critical_and_camera_on_guest_vlan_are_flagged(self):  # TC-001-05 / TC-001-14 / US2-AS2
        topo = build_topology(load_fixture("violation_guest_vlan_devices.yaml"))
        self.assertIn("SAFETY_CRITICAL_ON_GUEST_VLAN", codes(topo, "leak_guest_01"))
        self.assertIn("CAMERA_ON_GUEST_VLAN", codes(topo, "cam_exterior_01"))
        self.assertFalse(topo["ok"])
        self.assertTrue(all(v["severity"] == "critical" for v in topo["violations"]))

    def test_safety_critical_lock_moved_to_guest_vlan_is_flagged(self):  # TC-001-05 on the example
        inv = load_example()
        device(inv, "lock_room1_01")["vlan"] = "guest"
        for link in inv["network_links"]:
            if link["from"] == "lock_room1_01":
                link["vlan"] = "guest"
        self.assertIn("SAFETY_CRITICAL_ON_GUEST_VLAN", codes(build_topology(inv), "lock_room1_01"))

    def test_guest_vlan_reaching_mgmt_is_flagged(self):  # TC-001-15 / FR-005
        topo = build_topology(load_fixture("violation_guest_reaches_mgmt.yaml"))
        reach = {v["vlan"] for v in topo["violations"] if v["code"] == "GUEST_REACHES_VLAN"}
        self.assertEqual(reach, {"iot", "mgmt"})
        self.assertIn("GUEST_NOT_ISOLATED", codes(topo))
        mgmt = next(v for v in topo["violations"] if v.get("vlan") == "mgmt")
        self.assertIn("guest -> iot -> mgmt", mgmt["message"])

    def test_guest_bridged_by_non_switching_device_is_flagged(self):
        inv = load_example()
        device(inv, "edge-box")["trunk_vlans"] = ["mgmt", "iot", "cameras", "guest"]
        self.assertIn("GUEST_BRIDGED", codes(build_topology(inv), "edge-box"))

    def test_device_without_path_to_edge_is_flagged(self):
        inv = load_example()
        inv["network_links"] = [l for l in inv["network_links"] if l["from"] != "energy_main_01"]
        self.assertIn("NO_PATH_TO_EDGE", codes(build_topology(inv), "energy_main_01"))

    def test_orphan_radio_device_has_no_vlan(self):
        inv = load_example()
        inv["network_links"] = [l for l in inv["network_links"] if l["from"] != "window_room1_01"]
        self.assertEqual(codes(build_topology(inv), "window_room1_01"), {"NO_PATH_TO_EDGE", "NO_VLAN"})

    def test_uplink_not_carrying_device_vlan_is_a_warning(self):
        inv = load_example()
        for link in inv["network_links"]:
            if link["from"] == "hvac_room1_01":
                link["vlan"] = "mgmt"
        topo = build_topology(inv)
        self.assertIn("LINK_VLAN_MISMATCH", {w["code"] for w in topo["warnings"]})
        self.assertTrue(topo["ok"])  # warnings do not fail the topology

    def test_camera_off_cameras_vlan_is_a_warning(self):
        inv = load_example()
        device(inv, "cam_exterior_01")["vlan"] = "iot"
        for link in inv["network_links"]:
            if link["from"] == "cam_exterior_01":
                link["vlan"] = "iot"
        self.assertIn("CAMERA_NOT_ON_CAMERAS_VLAN", {w["code"] for w in build_topology(inv)["warnings"]})


class MermaidTests(unittest.TestCase):  # TC-001-18 / FR-009
    def test_mermaid_contains_every_node_and_vlan(self):
        inv = load_example()
        text = render_mermaid(build_topology(inv))
        self.assertTrue(text.startswith("flowchart"))
        for name in ("mgmt", "iot", "cameras", "guest"):
            self.assertIn(f"VLAN {name}", text)
        for d in inv["devices"]:
            self.assertIn(d["device_id"], text)
        self.assertIn("-->", text)
        self.assertNotIn("subgraph end", text)

    def test_mermaid_marks_violations_and_health(self):
        topo = build_topology(load_fixture("violation_guest_vlan_devices.yaml"))
        text = render_mermaid(topo, health={"leak_guest_01": "offline"})
        self.assertIn("classDef violation", text)
        self.assertRegex(text, r"class [^\n]*leak_guest_01[^\n]* violation")
        self.assertRegex(text, r"class [^\n]*leak_guest_01[^\n]* offline")

    def test_mermaid_ids_are_safe(self):
        text = render_mermaid(build_topology(load_example()))
        self.assertNotIn("edge-box[", text)  # hyphenated ids are sanitised
        self.assertIn("n_edge_box[", text)
        self.assertIn('n_lock_room1_01["', text)


if __name__ == "__main__":
    unittest.main()
