# Acceptance Tests: 001-device-inventory-topology

**Spec**: [specs/001-device-inventory-topology/spec.md](../../specs/001-device-inventory-topology/spec.md)
· **Tasks**: [tasks.md](../../specs/001-device-inventory-topology/tasks.md)
· **Data model**: [data-model.md](../../specs/001-device-inventory-topology/data-model.md)

Levels (see [tests/README.md](../README.md)): **L1-local** = automated, playbook-native: the spec 001 playbooks run
with `noetl run --runtime local` (noetl CLI >= 9.19) against fixtures, no DB/network/Python —
`bash tests/run_local.sh` runs `tests/playbooks/spec001_suite.yaml`; the column lists the suite case id(s).
**L1-DB** = the same playbooks with `apply=true` against a Postgres test DB on the edge-box staging stack, still open
(tasks.md T031–T033): locally the SQL is only generated and its shape asserted.

Fixtures: inventories in `tests/fixtures/inventory/`, events in `tests/fixtures/events/`. Inventories with
"real-looking" network data use `@@TOKENS@@` substituted at test time (suite `prep` step), so no real-looking value is
ever committed.

## Test cases

| ID | Spec ref | Preconditions | Simulated input | Expected result | Safety-critical | Automated (L1-local suite case) | L1-DB |
|----|----------|---------------|-----------------|-----------------|-----------------|---------------------------------|-------|
| TC-001-01 | US1-AS1, FR-001, FR-008 | Empty `iot` schema | `config/devices.example.yaml` | All devices in `iot.device` with room/zone/VLAN/alias; zones, rooms, links upserted; `inventory_load` event with correlation id | No | `load-example-valid`, `load-minimal-valid` (SQL generated, not executed) | Open (T031) |
| TC-001-02 | US1-AS2, FR-002 | Empty schema | `invalid_missing_room.yaml`, `invalid_literal_secret.yaml`, `invalid_secret_keys.yaml`, `invalid_routes_policy_control.yaml`; inventory path with shell metacharacters | Load rejected; errors name every offending entry (`devices[2] 'leak_kitchen_01'`, `'lock_room1_01'`, `'hvac_room1_01'`, camelCase/short/run-together `*pass`/radio-key secret keys, unknown section, `vlan_routes`, `health_policy`, control characters); secret values never echoed; no SQL generated → zero rows written; with `fail_on_invalid=true` the run exits non-zero; an unsafe path never reaches a shell | No | `reject-missing-room`, `reject-literal-secret`, `reject-secret-keys-camel-unknown-section`, `reject-secret-keys-run-together-pass-and-radio-keys`, `reject-secrets-in-routes-and-health-policy`, `reject-control-characters`, `inventory-path-shell-metacharacters-rejected`, `fail-on-invalid-exits-nonzero-writes-nothing` | Open (T031: `inventory_load_rejected` audit event not implemented locally) |
| TC-001-03 | US1-AS3, FR-003 | Example inventory loaded | Same device id with `room_id: room-2` instead of `room-1` | Row updated (upsert by `device_id`); `room_change` event (from/to room, correlation id) captured **before** the overwrite; room history row closed/opened | No | `load-room-change-history` (SQL shape) | Open (T032) |
| TC-001-04 | US2-AS1, FR-004 | Example inventory + links | Topology generation | Every device has a path to `edge-box` and exactly one VLAN (own or inherited from its coordinator/IO module) | No | `topology-path-and-one-vlan` | n/a (pure) |
| TC-001-05 | US2-AS2, FR-005 | Inventory valid | Safety-critical device on `guest` VLAN (`violation_guest_vlan_devices.yaml`) | `SAFETY_CRITICAL_ON_GUEST_VLAN` (critical); load still allowed (owner 2026-12-10), violation logged as `segmentation_violation` event + open `iot.alert`, staff notified (apply path); open segmentation alerts whose violation is gone are auto-resolved on the next load | Yes | `guest-vlan-safety-critical-alerts-not-blocks`, `segmentation-alerts-auto-resolved-when-gone` | Open (T031) |
| TC-001-06 | US3-AS1, FR-006, FR-007 | Leak sensor online | Leak last heartbeat 25 min ago (`leak_heartbeat_25min_ago.json`) + sweep | Device `offline`; critical `device_offline` alert (not duplicated if already open); `health_transition` event with the alert's correlation id; staff notified (apply path) | Yes | `health-offline-safety-critical-15min`, `health-open-alert-not-duplicated` | Open (T033) |
| TC-001-07 | US3-AS2, FR-006 | Sensor online | `sensor_battery_low.json` (`battery_pct: 15`) | Device `degraded`; one `replace_battery` maintenance task; no offline alert | No | `health-degraded-battery-task`, `sweep-wrapper-local` | Open (T033) |
| TC-001-08 | US3-AS3, FR-006 | Device `offline` with open alert | `sensor_heartbeat_ok.json` | Device `online`; alert auto-resolved (`resolution = auto`), transition logged; battery task auto-closed | Yes | `health-recovery-auto-resolve` | Open (T033) |
| TC-001-09 | Edge: cloud outage | Cloud-dependent device online | `cloud_unreachable.json` or `unreachable_clouds=mrcool-cloud` | State `cloud-unreachable`, not `offline`; no offline alert; a later real heartbeat without the flag returns it to `online` | No | `health-cloud-unreachable-not-offline`, `health-cloud-unreachable-from-list`, `health-sign-of-life-clears-cloud-unreachable` | Open (T033) |
| TC-001-10 | Edge: duplicate id, FR-002 | — | `invalid_duplicate_id.yaml` | Rejected: `devices[3] 'leak_kitchen_01': duplicate device_id (first defined at devices[2])` | No | `reject-duplicate-id` | n/a |
| TC-001-11 | Edge: duplicate MAC, FR-002 | — | `invalid_duplicate_mac.yaml` (case differs) | Rejected naming `'energy_main_01'` and the colliding `'hvac_room1_01'`, MAC not echoed | No | `reject-duplicate-mac` | n/a |
| TC-001-12 | Edge: real network data, SC-004 | — | `invalid_real_network_data.yaml` (real-looking IP, MAC, camera URL host) | Rejected in `mode=git` without echoing values (no SQL/topology files); accepted with `mode=edge` (edge-box config only) | No | `reject-real-network-data-git-mode`, `accept-real-network-data-edge-mode` | n/a |
| TC-001-13 | FR-002 references | — | `invalid_references.yaml`: unknown zone / protocol / VLAN / cloud / link endpoint; non-boolean `safety_critical`; IP device without VLAN; ≠1 edge box | Rejected, each error naming the entry | No | `reject-bad-references` | n/a |
| TC-001-14 | US2-AS2, FR-005 | Inventory valid | Camera on `guest` VLAN | `CAMERA_ON_GUEST_VLAN` (critical, alerts, does not block) | Yes | `guest-vlan-safety-critical-alerts-not-blocks` | n/a |
| TC-001-15 | FR-005 | Inventory valid | `violation_guest_reaches_mgmt.yaml` (`guest → iot → mgmt` routes, guest not isolated) | `GUEST_REACHES_VLAN` for iot and mgmt with the route chain; `GUEST_NOT_ISOLATED`; not blocking | Yes | `guest-vlan-reaches-mgmt` | n/a |
| TC-001-16 | Edge: coordinator offline | Inventory online | `coordinator_heartbeat_missing.json` | Coordinator `offline`; Zigbee children `unreachable-via-parent` (via `zigbee-coordinator`), no per-child alerts; coordinator alert escalated to critical listing affected safety-critical sensors | Yes | `health-unreachable-via-parent` | Open (T033) |
| TC-001-17 | FR-003, FR-008 idempotency | Example loaded once | Same file loaded again | Single transaction; no new `device_added`/`room_change`/`device_updated` events (all conditional); deterministic SQL; only a new `inventory_load` audit event; a ~60-device inventory (>128 KiB SQL) is written completely without any shell argument over 100 KiB | No | `load-sql-single-tx-idempotent` (SQL shape + determinism), `load-large-inventory-sql-not-via-argv`, `no-shell-argument-over-100KiB` | Open (T032: run twice, count events) |
| TC-001-18 | FR-009 | Example inventory | `noetl run playbooks/inventory/topology_check.yaml --runtime local` | Mermaid flowchart grouped by VLAN with every device, links labelled by medium/VLAN, safety/violation classes; `.noetl/out/topology.{mmd,json}` written | No | `topology-mermaid-json-files` | n/a |
| TC-001-19 | Edge: device moved | Device in `room-1` | Reload with `room-2`, then `room-1` again | `iot.device_room_history` keeps both assignments (one open row per device) | No | `load-room-change-history` (SQL shape) | Open (T032) |
| TC-001-20 | Constitution III | — | `invalid_camera_in_guest_room.yaml` | Rejected (blocks the load, owner 2026-12-10): no cameras/audio capture devices in guest rooms; no SQL written | Yes | `reject-camera-in-guest-room-blocks` | n/a |
| TC-001-21 | FR-007 window per class | Health inventory | Leak and window contact both 25 min stale; `default_window_minutes=20` override | Leak `offline` (15 min, safety-critical), window `online` (60 min); override makes the window `offline` | Yes | `health-offline-safety-critical-15min`, `health-window-configurable` | n/a |
| TC-001-22 | FR-006 data integrity | Leak sensor last seen 03:30 | `sensor_heartbeat_missing.json` (watchdog report) through the sweep and through `device_event_ingest` normalize | `last_seen_at` is **not** refreshed by a "missing" heartbeat (only `cloud_reachable` merged); a real heartbeat clears a stale cloud flag | Yes | `health-watchdog-missing-does-not-refresh`, `ingest-watchdog-missing-not-seen`, `ingest-sign-of-life-clears-cloud-flag` | Open (T033) |
| TC-001-23 | FR-008 audit safety | — | `correlation_id` with SQL metacharacters; zone name with an apostrophe | Unsafe correlation id replaced by a derived id matching `^[A-Za-z0-9_.:-]{1,128}$` (never echoed); literals SQL-escaped | No | `correlation-id-sanitized-and-sql-escaped` | n/a |
| TC-001-24 | FR-006 | Health inventory | All heartbeats fresh; `gateway-fw` `monitored: false` | All monitored devices `online`; `gateway-fw` `unmonitored`; no alerts | No | `health-online-and-unmonitored` | n/a |

## Recorded runs

Safety-critical TCs need a recorded L1-DB run (date, result, correlation id) before the feature is enabled
(tests/README.md rules). None recorded yet. L1-local: `bash tests/run_local.sh` passes 32/32 cases (2026-12-11,
noetl 9.19.0) — this is not a substitute for the DB run.

| TC | Date | Result | Correlation id | Notes |
|----|------|--------|----------------|-------|
| — | — | — | — | — |
