# Acceptance Tests: 001-device-inventory-topology

**Spec**: [specs/001-device-inventory-topology/spec.md](../../specs/001-device-inventory-topology/spec.md)
· **Tasks**: [tasks.md](../../specs/001-device-inventory-topology/tasks.md)
· **Data model**: [data-model.md](../../specs/001-device-inventory-topology/data-model.md)

Levels (see [tests/README.md](../README.md)): **L0+** = automated unit tests in `tests/unit/` (stdlib `unittest`,
no DB/network): `python3 -m unittest discover -s tests -p 'test_*.py'`. **L1** = playbook run against a Postgres
test DB on the edge-box staging stack (`noetl run ... --runtime local`), still open (tasks.md T031–T033).

Fixtures: inventories in `tests/fixtures/inventory/`, events in `tests/fixtures/events/`. Inventories with
"real-looking" network data use `@@TOKENS@@` substituted at test time, so no real-looking value is ever committed.

## Test cases

| ID | Spec ref | Preconditions | Simulated input | Expected result | Safety-critical | Automated (L0+) | L1 |
|----|----------|---------------|-----------------|-----------------|-----------------|-----------------|----|
| TC-001-01 | US1-AS1, FR-001, FR-008 | Empty `iot` schema | `config/devices.example.yaml` | All devices in `iot.device` with room/zone/VLAN/alias; zones, rooms, links upserted; `inventory_load` event with correlation id | No | `test_inventory_validate` (valid), `test_sql.InventorySqlTests`, `test_playbooks.test_validate_step_accepts_example` | Open (T031) |
| TC-001-02 | US1-AS2, FR-002 | Empty schema | `invalid_missing_room.yaml`, `invalid_literal_secret.yaml` | Load rejected; errors name every offending entry (`devices[2] 'leak_kitchen_01'`, `'lock_room1_01'`, `'hvac_room1_01'`); secret values never echoed; no SQL generated → zero rows written; only an `inventory_load_rejected` event | No | `RejectionTests.test_missing_room_*`, `test_literal_secret_*`, `AllOrNothingTests`, `test_playbooks.test_validate_step_rejects_*` | Open (T031) |
| TC-001-03 | US1-AS3, FR-003 | Example inventory loaded | Same device id with `room_id: room-2` instead of `room-1` | Row updated (upsert by `device_id`); `room_change` event (from/to room, correlation id) captured **before** the overwrite; room history row closed/opened | No | `test_sql.test_room_change_is_recorded_with_history` | Open (T032) |
| TC-001-04 | US2-AS1, FR-004 | Example inventory + links | Topology generation | Every device has a path to `edge-box` and exactly one VLAN (own or inherited from its coordinator/IO module) | No | `test_topology.ExampleTopologyTests`, `test_device_must_have_exactly_one_vlan` | n/a (pure) |
| TC-001-05 | US2-AS2, FR-005 | Inventory valid | Safety-critical device on `guest` VLAN (`violation_guest_vlan_devices.yaml`; lock moved to guest on the example) | `SAFETY_CRITICAL_ON_GUEST_VLAN` (critical); load still allowed, violation logged as `segmentation_violation` event, staff notified | Yes | `SegmentationTests.test_safety_critical_*`, `test_sql.test_segmentation_violations_are_logged` | Open (T031) |
| TC-001-06 | US3-AS1, FR-006, FR-007 | Leak sensor online | `sensor_heartbeat_missing.json` (last seen 30 min ago) + sweep | Device `offline`; critical `device_offline` alert (not duplicated if already open); `health_transition` event with the alert's correlation id; staff notified | Yes | `OfflineTests.test_safety_critical_leak_*`, `test_already_open_alert_*`, `test_playbooks.test_evaluate_step_*` | Open (T033) |
| TC-001-07 | US3-AS2, FR-006 | Sensor online | `sensor_battery_low.json` (`battery_pct: 15`) | Device `degraded`; one `replace_battery` maintenance task; no offline alert | No | `DegradedTests` | Open (T033) |
| TC-001-08 | US3-AS3, FR-006 | Device `offline` with open alert | `sensor_heartbeat_ok.json` | Device `online`; alert auto-resolved (`resolution = auto`), transition logged | Yes | `RecoveryTests` | Open (T033) |
| TC-001-09 | Edge: cloud outage | Cloud-dependent device online | `cloud_unreachable.json` or `unreachable_clouds=[...]` | State `cloud-unreachable`, not `offline`; no offline alert | No | `EdgeCaseTests.test_cloud_*` | Open (T033) |
| TC-001-10 | Edge: duplicate id, FR-002 | — | `invalid_duplicate_id.yaml` | Rejected: `devices[3] 'leak_kitchen_01': duplicate device_id (first defined at devices[2])` | No | `test_duplicate_device_id_is_rejected` | n/a |
| TC-001-11 | Edge: duplicate MAC, FR-002 | — | `invalid_duplicate_mac.yaml` (case differs) | Rejected naming `'energy_main_01'` and the colliding `'hvac_room1_01'` | No | `test_duplicate_mac_placeholder_is_rejected` | n/a |
| TC-001-12 | Edge: real network data, SC-004 | — | `invalid_real_network_data.yaml` (real-looking IP, MAC, camera URL host) | Rejected in placeholder (git) mode without echoing values; accepted with `--edge` (edge-box config only) | No | `test_real_looking_network_data_*`, `test_real_network_data_is_accepted_in_edge_mode`, `test_real_ssid_*` | n/a |
| TC-001-13 | FR-002 references | — | Unknown protocol / VLAN / zone / cloud / link endpoint; non-boolean `safety_critical`; IP device without VLAN; ≠1 edge box | Rejected, each error naming the entry | No | `test_invalid_references_are_rejected`, `test_ip_device_requires_vlan`, `test_exactly_one_edge_box` | n/a |
| TC-001-14 | US2-AS2, FR-005 | Inventory valid | Camera on `guest` VLAN | `CAMERA_ON_GUEST_VLAN` (critical) | Yes | `test_safety_critical_and_camera_on_guest_vlan_are_flagged` | n/a |
| TC-001-15 | FR-005 | Inventory valid | `violation_guest_reaches_mgmt.yaml` (`guest → iot → mgmt` routes, guest not isolated) | `GUEST_REACHES_VLAN` for iot and mgmt with the route chain; `GUEST_NOT_ISOLATED` | Yes | `test_guest_vlan_reaching_mgmt_is_flagged`, `test_guest_bridged_*` | n/a |
| TC-001-16 | Edge: coordinator offline | Example inventory online | `coordinator_heartbeat_missing.json` | Coordinator `offline`; Zigbee children `unreachable-via-parent` (via `zigbee-coordinator`), no per-child alerts; coordinator alert escalated to critical listing affected safety-critical sensors | Yes | `test_children_of_offline_coordinator_*` | Open (T033) |
| TC-001-17 | FR-003, FR-008 idempotency | Example loaded once | Same file loaded again | Single transaction; no new `device_added`/`room_change`/`device_updated` events (all conditional); only a new `inventory_load` audit event | No | `test_single_transaction`, `test_change_events_are_conditional_*`, `test_deterministic` (SQL shape) | Open (T032: run twice, count events) |
| TC-001-18 | FR-009 | Example inventory | `python3 -m iot.inventory topology ... [--format json]` | Mermaid flowchart grouped by VLAN with every device, links labelled by medium/VLAN, safety/violation/health classes; JSON is deterministic | No | `MermaidTests`, `test_topology_is_json_serialisable_and_deterministic`, `test_cli` | n/a |
| TC-001-19 | Edge: device moved | Device in `room-1` | Reload with `room-2`, then `room-1` again | `iot.device_room_history` keeps both assignments (one open row per device) | No | `test_room_change_is_recorded_with_history` (SQL shape) | Open (T032) |
| TC-001-20 | Constitution III | — | `invalid_camera_in_guest_room.yaml` | Rejected: no cameras/audio capture devices in guest rooms | Yes | `test_camera_in_guest_room_is_rejected` | n/a |
| TC-001-21 | FR-007 window per class | Example inventory | Leak 16 min, safety valve 16 min, motion 30 min stale; policy override | Leak/valve `offline` (15 min), motion `online` (60 min); override changes the outcome | Yes | `test_heartbeat_window_is_per_type_and_configurable` | n/a |
| TC-001-22 | FR-006 data integrity | Leak sensor last seen 03:30 | Ingest `sensor_heartbeat_missing.json` (watchdog report) | `last_seen_at` is **not** refreshed by a "missing" heartbeat; `last_state` merges instead of replacing | Yes | `test_playbooks.IngestPlaybookTests` | Open (T033) |

## Recorded runs

Safety-critical TCs need a recorded L1 run (date, result, correlation id) before the feature is enabled
(tests/README.md rules). None recorded yet.

| TC | Date | Result | Correlation id | Notes |
|----|------|--------|----------------|-------|
| — | — | — | — | — |
