---

description: "Task list for 001-device-inventory-topology"
---

# Tasks: Device Inventory & Network Topology

**Input**: Design documents from `/specs/001-device-inventory-topology/`

**Prerequisites**: plan.md, spec.md, data-model.md

**Tests**: Required by Constitution VII. Test tasks come first in every story and MUST fail before implementation
(they did: the first `unittest` run had every test module erroring on the missing `iot.inventory` package).

**Organization**: Tasks are grouped by user story (US1 inventory load + validation, US2 topology + segmentation,
US3 health sweep). `[X]` = done in this change; open tasks carry a short note on what blocks them.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies)
- **[Story]**: US1–US3 from spec.md

## Path Conventions

Single repo root: `iot/inventory/` (pure-Python core, stdlib + PyYAML, Python 3.11+), `playbooks/`, `config/`, `db/`,
`tests/` (`tests/unit/` = L0+ automated tests, `tests/acceptance/` = TC tables, `tests/fixtures/` = inputs).

## Phase 1: Setup (Shared Infrastructure)

- [X] T001 Create the package skeleton `iot/__init__.py`, `iot/inventory/` (stdlib + PyYAML only; importable by NoETL python steps from a repo checkout) and record the structure decision in plan.md
- [X] T002 [P] Add the unit-test harness `tests/unit/__init__.py` and `tests/unit/_support.py` (repo path, fixture loading, runtime-only "real-looking" values substituted for `@@TOKENS@@`)
- [X] T003 [P] Extend config/devices.example.yaml: rooms incl. `guest-wing-hall`, 4 zones, 4 VLANs (mgmt/iot/cameras/guest, guest isolated), `vlan_routes`, `credentials` (alias → `gsm://<GCP_PROJECT>/...`), `cloud_services`, `health_policy`, infrastructure devices (edge box, firewall, switches, APs, coordinators, IO module) and child→parent `network_links` — placeholders only

---

## Phase 2: Foundational (Blocking Prerequisites)

- [X] T004 Write specs/001-device-inventory-topology/data-model.md (inventory YAML format, entities, statuses, tables, event kinds)
- [X] T005 Extend db/schema.sql: device columns (`trunk_vlans`, `install_date`, `cloud_dependency`, `monitored`, `heartbeat_window_minutes`, `power_source`, `attributes`), `network_link.vlans/source`, new `device_room_history`, `device_health`, `alert`, `maintenance_task` with partial unique indexes for idempotent upserts
- [X] T006 [P] Shared vocabulary and placeholder/secret rules in iot/inventory/rules.py
- [X] T007 [P] tests/check_repo.py: accept all RFC 5737 ranges (192.0.2.x, 198.51.100.x, 203.0.113.x) and validate config/devices.example.yaml with the inventory validator + topology (no violations)

**Checkpoint**: Format, schema and rules agreed; stories can proceed.

---

## Phase 3: User Story 1 - Register every device with room/zone (Priority: P1) 🎯 MVP

**Goal**: Validate the inventory (all-or-nothing) and upsert it into `iot` with history and audit events.

**Independent Test**: `python3 -m iot.inventory validate config/devices.example.yaml` → OK;
`python3 -m iot.inventory sql config/devices.example.yaml` prints one transaction; invalid fixtures are rejected.

### Tests for User Story 1 ⚠️

- [X] T008 [P] [US1] TC-001-01..03, -10..-13, -17, -19, -20 in tests/acceptance/001-device-inventory-topology.md
- [X] T009 [P] [US1] Inventory fixtures in tests/fixtures/inventory/: `valid_minimal`, `invalid_missing_room`, `invalid_literal_secret`, `invalid_duplicate_id`, `invalid_duplicate_mac`, `invalid_real_network_data` (tokens), `invalid_camera_in_guest_room`
- [X] T010 [P] [US1] tests/unit/test_inventory_validate.py (required fields, unique ids/MACs, secrets, placeholder-only data, references, edge mode, all-or-nothing)
- [X] T011 [P] [US1] tests/unit/test_sql.py inventory part (single transaction, upsert by id, conditional change events, room history, quoting, determinism)
- [X] T012 [US1] tests/unit/test_playbooks.py: execute the `validate` python step of inventory_load.yaml in-process (accept/reject/unreadable file)

### Implementation for User Story 1

- [X] T013 [US1] iot/inventory/validate.py: `validate_inventory`, `load_validated_inventory`, errors naming `section[i] 'id'`, never echoing secret/real values
- [X] T014 [US1] iot/inventory/sql.py: `inventory_upsert_sql` (zones, rooms, devices by `device_id`, room-change events + history before overwrite, deactivate missing devices, replace declared links, violation + load events) and `prepare_inventory_load` (no SQL when invalid)
- [X] T015 [US1] playbooks/inventory/inventory_load.yaml (DRAFT): validate → apply (one transaction) / reject (audit event only) → notify on critical segmentation violations
- [X] T016 [US1] CLI `python3 -m iot.inventory validate|sql` (iot/inventory/cli.py, `--edge` for the real config on the edge box)
- [ ] T017 [US1] research.md: Home Assistant device-registry export → inventory draft. *Open: needs a running HA instance and owner input; real device data is issue #18.*

**Checkpoint**: US1 works without a database (validation + SQL); L1 execution is T031/T032.

---

## Phase 4: User Story 2 - Network topology map with VLANs (Priority: P1)

**Goal**: Path to the edge box and exactly one VLAN per device; segmentation violations flagged; dashboard view.

**Independent Test**: `python3 -m iot.inventory topology config/devices.example.yaml` (Mermaid) / `--format json`.

### Tests for User Story 2 ⚠️

- [X] T018 [P] [US2] TC-001-04, -05, -14, -15, -18 in the acceptance table
- [X] T019 [P] [US2] Fixtures `violation_guest_vlan_devices.yaml` (safety-critical + camera on guest) and `violation_guest_reaches_mgmt.yaml` (guest → iot → mgmt, not isolated)
- [X] T020 [P] [US2] tests/unit/test_topology.py (paths, VLAN inheritance, violations, warnings, Mermaid)

### Implementation for User Story 2

- [X] T021 [US2] iot/inventory/topology.py `build_topology`: BFS from the edge box, VLAN inheritance behind coordinators, violations `NO_PATH_TO_EDGE`, `NO_VLAN`, `SAFETY_CRITICAL_ON_GUEST_VLAN`, `CAMERA_ON_GUEST_VLAN`, `GUEST_BRIDGED`, `GUEST_NOT_ISOLATED`, `GUEST_REACHES_VLAN`; warnings `LINK_VLAN_MISMATCH`, `CAMERA_NOT_ON_CAMERAS_VLAN`
- [X] T022 [US2] `render_mermaid` (VLAN subgraphs, safety/violation/health classes) + CLI `topology`
- [X] T023 [US2] Log segmentation violations as `segmentation_violation` events during inventory load (FR-005 + FR-008)
- [ ] T024 [US2] Expose inventory + topology to the dashboard (FR-009, spec 014): gateway view over `iot.device`/`iot.network_link` or the JSON from `build_topology`. *Open: depends on the 014 gateway/gui design.*
- [ ] T025 [US2] Auto-discovery (LLDP/ARP/Zigbee network map) feeding `network_link.source = 'discovered'`. *Open: [NEEDS CLARIFICATION] in spec assumptions; later enhancement.*

**Checkpoint**: US1 + US2 work independently.

---

## Phase 5: User Story 3 - Device health status (Priority: P2)

**Goal**: online / degraded / offline / cloud-unreachable (+ unreachable-via-parent, unmonitored); alerts for silent
safety-critical devices; battery tasks; auto-resolve.

**Independent Test**: `python3 -m iot.inventory health config/devices.example.yaml --observations obs.json --now ...`

### Tests for User Story 3 ⚠️

- [X] T026 [P] [US3] TC-001-06..-09, -16, -21, -22 in the acceptance table
- [X] T027 [P] [US3] Event fixtures `sensor_heartbeat_ok`, `sensor_battery_low`, `coordinator_heartbeat_missing`, `cloud_unreachable` (with the existing `sensor_heartbeat_missing`)
- [X] T028 [P] [US3] tests/unit/test_health.py + health part of test_sql.py + `evaluate` step of the sweep playbook + ingest `normalize` step

### Implementation for User Story 3

- [X] T029 [US3] iot/inventory/health.py: `HealthPolicy` (configurable windows), `evaluate_health`, `observations_from_events`, `sweep_from_db_state`; `health_sweep_sql` in sql.py
- [X] T030 [US3] Rewrite playbooks/inventory/device_health_sweep.yaml (DRAFT): read state → evaluate (iot.inventory) → record (one transaction) → notify; fix playbooks/ingest/device_event_ingest.yaml so a "missing" heartbeat does not refresh `last_seen_at` and `last_state` merges
- [ ] T031 [US1] L1: `noetl run playbooks/inventory/inventory_load.yaml --runtime local` against a Postgres 16 test DB on the staging edge box (TC-001-01/02/05). *Open: needs the staging stack; no DB connections in this change.*
- [ ] T032 [US1] L1: load the example twice and with a moved device; assert event counts and `device_room_history` (TC-001-03/17/19). *Open: same as T031.*
- [ ] T033 [US3] L1: sweep with fixtures via ingest + `noetl run ... --runtime local`, HA notify mocked; record runs for safety-critical TCs (TC-001-06..09/16/22). *Open: same as T031.*
- [ ] T034 [US3] Schedule the sweep every 5 min (SC-002: window + 5 min). *Open: confirm the NoETL scheduling mechanism.*
- [X] T035 [US3] Owner decision on heartbeat windows per device class (FR-007). *Decided 2026-12-10: 15 min for safety-critical devices (leak, propane, etc.), 60 min otherwise, all configurable — matches the implemented defaults; no code change.*
- [ ] T036 [US3] Feed `unreachable_clouds` from the spec 010 WAN/cloud probe. *Open: depends on 010.*

**Checkpoint**: All user stories work at L0+; L1 pending.

---

## Phase 6: Polish & Cross-Cutting Concerns

- [X] T037 [P] Docs: tests/README.md (unit level, fixtures, tokens), README (layout + local CLI), plan.md project structure
- [ ] T038 Run `/speckit-analyze` for cross-artifact consistency. *Open: next spec-kit step.*
- [ ] T039 Apply db/schema.sql to a scratch PostgreSQL 16 DB (`psql -f db/schema.sql`) on staging. *Open: not run here (no DB connections); reviewed by hand only.*
- [ ] T040 Real inventory `config/devices.yaml` on the edge box. *Out of scope: issue #18.*

---

## Phase 7: Independent review fixes (review verdict FAIL → fixed, tests first in tests/unit/test_review_fixes.py)

- [X] R1 (P1) Secret field names: `rules.SECRET_KEY` is searched anywhere in the camelCase→snake_case, lower-cased key (`wifiPassword`, `wifi_passphrase`, `adminPass`, `psk`, `wpa`, `doorPin`, `*credential*` except `credential_alias`, …); `tests/check_repo.py` matches prefixed/suffixed password/passphrase keys (e.g. wifi_password, wifiPassphrase) — FR-002, SC-004, Constitution IV
- [X] R2 (P2) Unknown top-level sections are still scanned for secrets and (git mode) real network data / non-placeholder SSIDs
- [X] R3 (P2) Correlation ids must match `[A-Za-z0-9_.:-]{1,128}`: `inventory_upsert_sql` / `health_sweep_sql` raise on anything else; `prepare_inventory_load`, `evaluate_health` and the three playbooks replace an empty/unsafe id with a fresh uuid. Ingest also validates `device_id` and `ts` before they reach SQL
- [X] R4 (P2) Ingest: a `status: missing` heartbeat no longer skips the UPDATE — `last_seen_at` is untouched but `cloud_reachable` is merged into `last_state`; any other event removes a stale `cloud_reachable` unless it reports one (`observations_from_events` follows the same rule)
- [X] R5 (P3) `\Z` instead of `$` in id/alias/gsm/placeholder/MAC patterns (no trailing-newline ids)
- [X] R6 (P3) Validation messages quote a value only when it is a well-formed identifier; IPs, subnets, MACs, URLs are never echoed (both modes)
- [X] R7 (P3) Mapping keys are scanned for real network data and token shapes
- [X] R10 (P3) Deactivating a device (missing from the file) also closes its open `device_room_history` row, resolves its open alerts (`resolution = 'deactivated'`, with `alert_resolved` events) and cancels its open maintenance tasks, in the same transaction
- [X] R11 (P3) db/schema.sql: `ALTER TABLE ... ADD COLUMN IF NOT EXISTS` for the spec 001 columns of `iot.device` and `iot.network_link` (upgrade path from the earlier draft)

### Open DRAFT notes from the review

- [ ] T041 (review P3 #8) DRAFT: `device_health_sweep.yaml` passes `state`, `policy`, `unreachable_clouds` as `"{{ ... }}"`. If NoETL renders them as Python-repr strings, `json.loads` fails and the sweep crashes without alerting. Confirm NoETL keeps native types for python-step inputs, otherwise switch to `| tojson`. *Open: needs the NoETL runtime (L1, with T033).*
- [ ] T042 (review P3 #9) DRAFT: the inventory `health_policy` is used only by the CLI; the sweep playbook's `workload.policy` is authoritative (documented in the playbook header). Decide whether the load should store the policy in the DB and `read_state` should read it, so the thresholds live in one place. *Open: T035 fixed the values (15/60), but where the policy lives is still undecided.*
- [ ] T043 (review P3 #12) DRAFT: a newly added device has no heartbeat, so its first sweep reports it `offline` ("never seen") and the first sweep after a load raises a burst of alerts (critical for safety-critical devices). Consider a grace period from the `device_added` event / `install_date`, or accept the burst as a commissioning check. *Open: owner decision.*

---

---

## Owner decisions (2026-12-10, PR #23 open questions)

Recorded in spec.md → Clarifications. Code, config and tests already matched all five; only docs/comments changed.

- [X] D1 Heartbeat windows: 15 min safety-critical (leak, propane, etc.), 60 min otherwise → T035.
- [X] D2 Keep `unreachable-via-parent` and `unmonitored` health states (T029).
- [X] D3 Devices removed from the inventory are deactivated, never deleted (T014, R10).
- [X] D4 Safety-critical device on the guest VLAN: alert, load not blocked (T015, T023); camera in a guest room: load rejected (T013, TC-001-20).
- [X] D5 Cloud-dependent devices: assume MRCOOL and the lock vendor only; revisit when the real inventory is filled in (#18, T040).

## Dependencies & Execution Order

### Phase Dependencies

- Setup → Foundational → US1 → US2 → US3 → Polish. L1 tasks (T031–T033, T039) need the staging edge box.

### User Story Dependencies

- US1: Foundational only.
- US2: the US1 inventory format (topology reads the validated inventory); violations are logged by the US1 load.
- US3: US2 topology (parent paths for unreachable-via-parent) and the ingest playbook for heartbeats.

### Within Each User Story

- Failing tests → core module → playbook → L1 run.

### Parallel Opportunities

- [P] test/fixture tasks within a story; US2 and US3 core work can proceed in parallel once T006 exists.

## Implementation Strategy

### MVP First

Phases 1–3 (validated inventory + transactional upsert), then US2 segmentation before any automation goes live
(SC-001).

### Incremental Delivery

US1 → US2 → US3 at L0+ (this change) → L1 on staging (T031–T033) → schedule (T034) → dashboard (T024).

## Notes

- No real network data or secrets anywhere; validator + check_repo enforce it (SC-004).
- The health sweep only classifies and notifies; it never actuates valves, locks or HVAC (Constitution I).
