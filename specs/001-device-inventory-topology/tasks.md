---

description: "Task list for 001-device-inventory-topology"
---

# Tasks: Device Inventory & Network Topology

**Input**: Design documents from `/specs/001-device-inventory-topology/`

**Prerequisites**: plan.md, spec.md, data-model.md

**Tests**: Required by Constitution VII. Test tasks come first in every story. The playbook-native suite
(`tests/playbooks/spec001_suite.yaml`) was written against the fixtures and acceptance TCs first; its first run
failed (missing playbooks, then rhai/runtime errors) before the playbooks were completed.

**Organization**: Tasks are grouped by user story (US1 inventory load + validation, US2 topology + segmentation,
US3 health sweep). `[X]` = done; open tasks carry a short note on what blocks them.

**Implementation approach (owner direction, 2026-12-11)**: "why we have python staff there ? We need to use noetl
playbooks - in local run mode in the beginning." Spec 001 is implemented directly as NoETL playbooks that run with
`noetl run --runtime local` (noetl CLI >= 9.19): logic in `kind: rhai`, glue in `kind: shell` + `yq`, composition with
`kind: playbook`. The earlier pure-Python package `iot/inventory/` and its `tests/unit/` suite were removed; its rules
and test cases were ported to the playbooks and the suite (see "Superseded" below).

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies)
- **[Story]**: US1–US3 from spec.md

## Path Conventions

`playbooks/inventory/` (spec 001 playbooks), `playbooks/ingest/`, `config/`, `db/`, `tests/` (`tests/playbooks/` +
`tests/run_local.sh` = automated playbook tests, `tests/check_repo.py` = static checks, `tests/acceptance/` = TC
tables, `tests/fixtures/` = inputs). Local output: `.noetl/out/` and `.noetl/test/` (git-ignored).

## Phase 1: Setup (Shared Infrastructure)

- [X] T001 Structure decision recorded in plan.md: playbooks + rhai + `noetl run --runtime local`, no Python package (replaces the former `iot/inventory/` skeleton)
- [X] T002 [P] Test harness: `tests/playbooks/spec001_suite.yaml` (kind: playbook + rhai asserts, per-case report) and `tests/run_local.sh` (bash; `noetl dsl validate --strict` + suite; PASS/FAIL per case; non-zero exit on failure); `.noetl/` git-ignored; runtime-only "real-looking" values substituted for `@@TOKENS@@` by the suite's `prep` step
- [X] T003 [P] config/devices.example.yaml: rooms, 4 zones, 4 VLANs (guest isolated), `vlan_routes`, `credentials` (alias → `gsm://<GCP_PROJECT>/...`), `cloud_services`, `health_policy`, infrastructure devices and child→parent `network_links` — placeholders only

---

## Phase 2: Foundational (Blocking Prerequisites)

- [X] T004 specs/001-device-inventory-topology/data-model.md (inventory YAML format, entities, statuses, tables, event kinds, playbook results)
- [X] T005 db/schema.sql: device columns, `network_link.vlans/source`, `device_room_history`, `device_health`, `alert`, `maintenance_task` with partial unique indexes for idempotent upserts (unchanged by the playbook port; nothing was missing)
- [X] T006 [P] Vocabulary and placeholder/secret rules — now in the rhai of playbooks/inventory/inventory_validate.yaml (hand-written matchers; pure rhai has no regex)
- [X] T007 [P] tests/check_repo.py: RFC 5737 ranges, static sanity of config/devices.example.yaml, sub-playbook paths exist, no spec 001 Python package / `tests/unit/` / `kind: python` in playbooks/inventory and playbooks/ingest. Inventory validation itself is NOT in check_repo (it lives in the playbooks)

**Checkpoint**: Format, schema and rules agreed; stories can proceed.

---

## Phase 3: User Story 1 - Register every device with room/zone (Priority: P1) 🎯 MVP

**Goal**: Validate the inventory (all-or-nothing) and generate the transactional upsert with history and audit events.

**Independent Test**: `noetl run playbooks/inventory/inventory_load.yaml --runtime local --set inventory=config/devices.example.yaml`
→ `.noetl/out/inventory_load.sql` (one transaction); invalid fixtures fail the run with value-free errors and no SQL.

### Tests for User Story 1 ⚠️

- [X] T008 [P] [US1] TC-001-01..03, -10..-13, -17, -19, -20, -23 in tests/acceptance/001-device-inventory-topology.md
- [X] T009 [P] [US1] Inventory fixtures: `valid_minimal`, `invalid_missing_room`, `invalid_literal_secret`, `invalid_secret_keys` (camelCase/short keys, unknown section), `invalid_duplicate_id`, `invalid_duplicate_mac`, `invalid_references`, `invalid_real_network_data` (tokens), `invalid_camera_in_guest_room`
- [X] T010 [P] [US1] Suite cases `load-*`, `reject-*`, `accept-real-network-data-edge-mode`, `correlation-id-sanitized-and-sql-escaped` (required fields, unique ids/MACs, secrets, placeholder-only data, references, edge mode, all-or-nothing incl. "no SQL file written")
- [X] T011 [P] [US1] Suite SQL-shape cases (single transaction, upsert by id, conditional change events, room history, deactivation, quoting, determinism)

### Implementation for User Story 1

- [X] T013 [US1] playbooks/inventory/inventory_validate.yaml: shell(yq) → rhai; errors name `section[i] 'id'` and never echo values that are not plain ids; `mode: git|edge`
- [X] T014 [US1] playbooks/inventory/inventory_load.yaml `plan` (rhai): zones, rooms, devices by `device_id`, room-change events + history before overwrite, deactivate (never delete) missing devices incl. closing their history/alerts/tasks, replace declared links, violation + alert + load events; no SQL when invalid; correlation id sanitized
- [X] T015 [US1] inventory_load.yaml flow: topology_check (→ validate) → plan → sql_text + write_sql (`kind: sink`, `.noetl/out/inventory_load.sql`) → reject (fails the run when invalid) / apply (`kind: postgres`, `auth: pg_iot`, only `apply=true`) → notify (HA, only `apply=true` with critical violations)
- [ ] T016a [US1] `inventory_load_rejected` audit event in the DB on rejection. *Open: the local path only fails the run; writing the audit row needs the DB apply path (T031).*
- [ ] T017 [US1] research.md: Home Assistant device-registry export → inventory draft. *Open: needs a running HA instance and owner input; real device data is issue #18.*

**Checkpoint**: US1 works locally without a database (validation + SQL file); DB execution is T031/T032.

---

## Phase 4: User Story 2 - Network topology map with VLANs (Priority: P1)

**Goal**: Path to the edge box and exactly one VLAN per device; segmentation violations flagged; dashboard view.

**Independent Test**: `noetl run playbooks/inventory/topology_check.yaml --runtime local --set inventory=config/devices.example.yaml`
→ `.noetl/out/topology.mmd` + `topology.json`.

### Tests for User Story 2 ⚠️

- [X] T018 [P] [US2] TC-001-04, -05, -14, -15, -18 in the acceptance table
- [X] T019 [P] [US2] Fixtures `violation_guest_vlan_devices.yaml` and `violation_guest_reaches_mgmt.yaml`
- [X] T020 [P] [US2] Suite cases `topology-path-and-one-vlan`, `topology-mermaid-json-files`, `guest-vlan-reaches-mgmt`, `guest-vlan-safety-critical-alerts-not-blocks`

### Implementation for User Story 2

- [X] T021 [US2] playbooks/inventory/topology_check.yaml (rhai): BFS from the edge box, VLAN inheritance behind coordinators, violations `NO_PATH_TO_EDGE`, `NO_VLAN`, `SAFETY_CRITICAL_ON_GUEST_VLAN`, `CAMERA_ON_GUEST_VLAN`, `GUEST_BRIDGED`, `GUEST_NOT_ISOLATED`, `GUEST_REACHES_VLAN`; warnings `LINK_VLAN_MISMATCH`, `CAMERA_NOT_ON_CAMERAS_VLAN`; critical violations → `alerts`, `blocking: false`
- [X] T022 [US2] Mermaid (VLAN subgraphs, safety/violation classes) + JSON written to `<out_dir>/topology.{mmd,json}`
- [X] T023 [US2] Segmentation violations logged as `segmentation_violation` events + open `iot.alert` rows in the load SQL (FR-005 + FR-008)
- [ ] T022a [US2] Health-status overlay classes in the Mermaid output (the old renderer had them). *Open: needs a sweep result as input; small follow-up.*
- [ ] T024 [US2] Expose inventory + topology to the dashboard (FR-009, spec 014). *Open: depends on the 014 gateway/gui design.*
- [ ] T025 [US2] Auto-discovery (LLDP/ARP/Zigbee network map) feeding `network_link.source = 'discovered'`. *Open: [NEEDS CLARIFICATION] in spec assumptions; later enhancement.*

**Checkpoint**: US1 + US2 work independently.

---

## Phase 5: User Story 3 - Device health status (Priority: P2)

**Goal**: online / degraded / offline / cloud-unreachable (+ unreachable-via-parent, unmonitored); alerts for silent
safety-critical devices; battery tasks; auto-resolve.

**Independent Test**: `noetl run playbooks/inventory/device_health_sweep.yaml --runtime local --set inventory=tests/fixtures/inventory/health_small.yaml --set events_dir=tests/fixtures/events --set now=2026-12-09T04:15:00Z`

### Tests for User Story 3 ⚠️

- [X] T026 [P] [US3] TC-001-06..-09, -16, -21, -22, -24, -25 in the acceptance table
- [X] T027 [P] [US3] Event fixtures `sensor_heartbeat_ok`, `sensor_battery_low`, `coordinator_heartbeat_missing`, `cloud_unreachable`, `sensor_heartbeat_missing`, plus `coordinator_heartbeat_ok`, `hvac_heartbeat_ok`, `leak_heartbeat_25min_ago`, `window_heartbeat_25min_ago`, `motion_battery_ok`, `new_device_heartbeat_ok`; inventories `health_small.yaml`, `health_new_device.yaml` (grace period, T043)
- [X] T028 [P] [US3] Suite cases `health-*`, `sweep-wrapper-local`, `ingest-*`

### Implementation for User Story 3

- [X] T029 [US3] playbooks/inventory/health_evaluate.yaml (rhai): policy = defaults (15/60/20, owner 2026-12-10) < inventory `health_policy` < workload overrides; event folding (missing heartbeat is not a sign of life); statuses, transitions, alert raise (critical if safety-critical or safety-critical children) / auto-resolve, battery tasks, sweep SQL to `<out_dir>/health_sweep.sql`
- [X] T030 [US3] playbooks/inventory/device_health_sweep.yaml (wrapper, apply/notify guarded) and playbooks/ingest/device_event_ingest.yaml `normalize` ported from `kind: python` to rhai (local-runnable; DB steps only with `apply=true`), keeping the missing-heartbeat / cloud_reachable rule
- [ ] T031 [US1] L1-DB: `inventory_load.yaml --set apply=true` against a Postgres 16 test DB on the staging edge box (TC-001-01/02/05). *Open: needs the staging stack; no DB connections in this change.*
- [ ] T032 [US1] L1-DB: load the example twice and with a moved device; assert event counts and `device_room_history` (TC-001-03/17/19). *Open: same as T031.*
- [ ] T033 [US3] L1-DB: ingest + sweep with `apply=true`, HA notify mocked; record runs for safety-critical TCs (TC-001-06..09/16/22). *Open: same as T031.*
- [ ] T034 [US3] Schedule the sweep every 5 min (SC-002: window + 5 min). *Open: confirm the NoETL scheduling mechanism (`kind: Subscription` timer / `noetl subscribe`).*
- [X] T035 [US3] Owner decision on heartbeat windows per device class (FR-007). *Decided 2026-12-10: 15 min safety-critical, 60 min otherwise, configurable — implemented as the defaults.*
- [ ] T036 [US3] Feed `unreachable_clouds` from the spec 010 WAN/cloud probe. *Open: depends on 010.*

**Checkpoint**: All user stories pass locally (`bash tests/run_local.sh`: 42/42 after review round 3, 53/53 with the new-device grace period cases, 64/64 after review round 4, 2026-12-11); DB runs pending.

---

## Phase 6: Polish & Cross-Cutting Concerns

- [X] T037 [P] Docs: README (how to run with noetl >= 9.19), tests/README.md, plan.md, data-model.md, acceptance table
- [ ] T038 Run `/speckit-analyze` for cross-artifact consistency. *Open: next spec-kit step.*
- [ ] T039 Apply db/schema.sql to a scratch PostgreSQL 16 DB on staging. *Open: not run here (no DB connections).*
- [ ] T040 Real inventory `config/devices.yaml` on the edge box. *Out of scope: issue #18.*

---

## Superseded (Python package removed 2026-12-11)

The former tasks T001/T002 (package + unittest harness), T006 (rules.py), T010–T012 (unit tests), T013/T014
(validate.py/sql.py), T016 (`python3 -m iot.inventory` CLI), T020 (test_topology.py), T021/T022 (topology.py),
T028/T029 (test_health.py/health.py) were implemented in Python and are superseded by the playbook tasks above. The
review fixes of that round are preserved in the playbooks and covered by suite cases:

- [X] R1 Secret field names incl. camelCase/short forms (`wifiPassword`, `adminPw`, `apiToken`, `wifi_passphrase`, `doorPin`, `psk`, `wpa`, `*credential*` except `credential_alias`); no false positives for `ping_ms`/`spin_rate`/`bypass_mode` → `reject-secret-keys-camel-unknown-section`
- [X] R2 Unknown top-level sections are warned and still scanned → same case
- [X] R3 Correlation ids must match `[A-Za-z0-9_.:-]{1,128}`; empty/unsafe ids are replaced by a derived id (pure rhai has no uuid/random: `load-`/`sweep-`/`ingest-` + sha256 prefix) → `correlation-id-sanitized-and-sql-escaped`, `ingest-sign-of-life-clears-cloud-flag`
- [X] R4 Missing heartbeat: `last_seen_at` untouched, `cloud_reachable` merged; other events clear a stale flag → `health-watchdog-missing-does-not-refresh`, `ingest-*`
- [X] R5 Full-match id/alias/gsm/MAC checks (hand-written matchers, no trailing-newline acceptance)
- [X] R6 Messages quote a value only when it is a plain identifier → `reject-duplicate-mac`, `reject-real-network-data-git-mode`
- [X] R7 Mapping keys are scanned for real network data and token shapes
- [X] R10 Deactivation closes history rows, resolves alerts, cancels tasks in the same transaction → `load-deactivate-never-delete`
- [X] R11 db/schema.sql upgrade path (`ADD COLUMN IF NOT EXISTS`) — unchanged

### Review round 3 (playbook version, 2026-12-11)

- [X] R12 (P2) Large SQL/JSON/Mermaid never goes through a shell argument (Linux: 128 KiB per argument). Output files are written by `kind: sink` (writes the previous step's result verbatim; `sql_text`/`mermaid_text` rhai steps return the text), with `out_dir` made absolute (`cwd` + `paths` steps, sink resolves relative paths against the playbook dir). check_repo flags `{{ step.sql|data|mermaid|result }}` inside any shell command → `load-large-inventory-sql-not-via-argv` (60 generated devices, 216 KB SQL), `no-shell-argument-over-100KiB` (argv probe in front of `bash` in a child `noetl run`: largest argument 380 bytes, was 215 627)
- [X] R13 (P2) Secret keys: run-together `*pass` tokens (`adminpass`, `wifipass`, `rootPass`; not `bypass`/`compass`) and radio key material (`network_key`, `encryption_key`, `install_code`, `link_key`); same rule in check_repo → `reject-secret-keys-run-together-pass-and-radio-keys` (no false positives for `ping_target`, `spinner`, `compass`, `passive`, `bypass_mode`)
- [X] R14 Control characters in any inventory key/string are rejected → `reject-control-characters`
- [X] R15 Shell-bound paths (`inventory`, `events_dir`, `event_files`) and `out_dir` limited to `[A-Za-z0-9_./-]` in rhai before any shell step → `inventory-path-shell-metacharacters-rejected`
- [X] R16 `vlan_routes` and `health_policy` scanned for secrets / real network data → `reject-secrets-in-routes-and-health-policy`
- [X] R17 Always-true assertion removed; `fail-on-invalid-exits-nonzero-writes-nothing` (child `noetl run`, exit 1, nothing written) and `health-sign-of-life-clears-cloud-unreachable` added
- [X] R18 Open `segmentation_violation` alerts whose (node, code) is no longer violated are auto-resolved (event + update) before the current set is raised → `segmentation-alerts-auto-resolved-when-gone`
- [X] R19 Ingest SQL literals are built and quote-escaped in rhai (`normalize.sql.*`) instead of `'{{ x | tojson }}'` → `ingest-sql-literals-escaped-in-rhai`

### Review round 4 (Codex on PR #23, 2026-12-11)

- [X] R20 (P1) Apply gate: `inventory_load` (`load_paths`) and `device_health_sweep` (`gate`) refuse `apply=true` before anything runs (exit 1, nothing written) unless `mode=edge`, the inventory is not `config/devices.example.yaml` / an `*example*` file / under `tests/` or `fixtures/`, `confirm_apply=apply-to-edge-db`, and for the sweep the events are not fixtures and `now` is empty (system clock, `date -u`; the sweep's `now` default is now empty) → `apply-refused-for-example-fixture-or-unconfirmed`, `sweep-apply-refused-for-fixtures-or-fixed-time`, `apply-gate-open-only-for-edge-inputs`
- [X] R21 (P2) check_repo uses the validator's secret-key vocabulary (`is_secret_key` covers psk, pin, lock_code, wifi_key, bearer, `*pass`, radio keys, …) and flags ANY non-placeholder value under such a key regardless of length; scans IPv6 (only 2001:db8::/32, ::1, :: allowed); a built-in self-test pins it. `invalid_literal_secret.yaml` now uses `<DUMMY_CREDENTIAL>` / `<DUMMY_PSK>` (still rejected: secret-named keys reject any value, aliases must be declared) → `reject-literal-secret`, check_repo self-test
- [X] R22 (P2) Topology links are directed (`from` child → `to` parent); validation rejects a parent for the edge box, multiple parents and cycles (`invalid_topology_direction.yaml`, TC-001-26) → `topology-directed-tree-enforced`
- [X] R23 (P2) Controlled `device_type` vocabulary + `captures_video` / `captures_audio` capability booleans; the guest-room capture ban uses type OR capability → `reject-capture-via-unknown-type-or-capability`
- [X] R24 (P2) `last_seen_at` only moves forward (a later watchdog report with an older `last_seen_at` cannot roll back a heartbeat) → `health-later-watchdog-keeps-newer-heartbeat`
- [X] R25 (P2) An open `device_offline` alert is superseded whenever the status is no longer `offline` (`unreachable-via-parent`, `cloud-unreachable`, `unmonitored`), resolution `superseded: <status> ...` → `health-offline-alert-superseded-by-parent-or-cloud`
- [X] R26 (P2) Window/battery workload overrides validated like the policy (positive finite minutes, battery in (0, 100], value not echoed); `health_policy.low_battery_pct` also limited to (0, 100] → `health-overrides-validated`
- [X] R27 (P2) Alert identity `(device_id, kind, alert_key)` (schema: `alert_key` column + `alert_open_key_uniq`, old index dropped); segmentation `alert_key` = code (`:<vlan>` for network-wide); `alert_raised` / `alert_resolved` only via `INSERT/UPDATE … RETURNING` → `segmentation-alert-per-code-raised-event-only-on-insert`
- [X] R28 (P2) `out_dir` must be a relative path under `.noetl/` (no absolute path, no `.`/`..` segment) in inventory_load, topology_check, health_evaluate → `out-dir-confined-to-noetl-dir`
- [X] R29 (P3) IPv6 device addresses rejected in both modes until supported; edge-mode `ip` is strict IPv4, the same rule inventory_load stores → `ipv6-rejected-until-supported`

### Review round 5 (Codex re-review on PR #23, 2026-12-11)

- [X] R30 (P1) Ingest persistence restored without a message-controlled switch: `subscriptions/iot_events.yaml` dispatches `playbooks/ingest/device_event_ingest_subscribe.yaml` (DRAFT), which binds the message fields and calls `device_event_ingest.yaml` with `apply: "true"`, `pg_auth: pg_iot`, `now: ""` hard-coded (sub-playbook `args` override payload keys — verified on noetl 9.20.0 local runtime); a direct `noetl run` of the ingest stays normalize-only (default `apply: "false"`) → `ingest-subscription-wrapper-forces-apply` (TC-001-29). Distributed/subscription behaviour unverified (T033)
- [X] R31 (P2) T044 implemented (DRAFT): sweep apply reads previous health, open alerts (with severity) / tasks, the latest observation per device (`iot.device`) and `device_added` registration times in one guarded `kind: postgres` read step (`read_state`, only when the apply gate is open; never runs in tests); the SQL upserts and escalates already-open offline alerts (severity only up, `alert_escalated` event, `alert_raised` only on insert), resolves/supersedes for every non-offline device via `UPDATE … RETURNING`, writes `health_transition` only when the stored status differs, `task_opened` only on insert; index `event_device_added_idx` → `health-db-observations-latest-per-device`, `health-open-alert-upserted-and-escalated`, `health-sql-idempotent-against-db-state` (TC-001-31)
- [X] R32 (P2) Owner decision D5 enforced: `cloud_dependency` only MRCOOL `hvac` → `mrcool-cloud` and `lock` → `lock-vendor-cloud`; anything else is a validation error → `cloud-dependency-only-mrcool-hvac-and-locks` (TC-001-28, `invalid_cloud_dependency.yaml`)
- [X] R33 (P2) Strict RFC 3339 parsing (dates/ranges/offsets/fractions) in ingest and health; events folded by parsed epoch (stable); events/observations > 300 s after `now` or unparseable are ignored (sweep, counted) / rejected (ingest, not applied); `now` must be RFC 3339; ingest `last_seen_at` = `GREATEST(last_seen_at, LEAST(ts, now()))` → `health-events-ordered-by-epoch-not-string`, `health-future-and-invalid-timestamps-ignored`, `ingest-rfc3339-and-future-skew` (TC-001-30)
- [X] R34 (P2) Canonical paths: shared `playbooks/inventory/path_guard.yaml` resolves symlinks (longest existing ancestor + missing tail, works for paths that do not exist yet); the apply source must be a regular file directly in the real `config/`, not an `*example*` name and not a byte copy of a fixture; `out_dir` must resolve under the real `.noetl/` (symlinked `.noetl`, `out_dir` link or output file refused) → `apply-source-canonical-not-lexical`, `out-dir-canonical-symlinks-cannot-escape`, `apply-gate-open-only-for-edge-inputs` (TC-001-27)
- [X] R35 (P2) Bounded local event input: newest `max_event_files` (1000) files, at most `max_events` (10000) events (1..100000, validated), counts in `event_input`; `sort` with a comparator instead of the O(n²) insertion; a sweep apply refuses event files and uses the DB's latest observation per device → `health-event-input-bounded`
- [X] R36 (P2) Directed topology: only infrastructure types may be parents (an end device as parent = reversed link); every device's parent chain must end at the edge box (disconnected components, unlinked devices rejected) → `topology-chain-must-end-at-edge-box` (TC-001-26b, `invalid_topology_disconnected.yaml`)
- [X] R37 (P2) check_repo secret guard parses YAML/JSON structurally and recurses into secret-named keys (block scalars, lists, maps); generic `credential` only at the NoETL auth-alias location (`workflow[].tool.auth.credential`); line-mode block-scalar detection for other text files; self-test extended (60 samples)
- [X] R38 (P3) Docs: README health-policy paragraph (`window_minutes_by_type` override as a JSON map, now implemented → `health-window-by-type-override`), data-model.md observations section and inputs table made consistent (DB read step vs workload `observations`)

### Review round 6 (Codex round 3 on PR #23, 2026-12-11)

- [X] R39 (P1) Propane safety dispatch uses only trusted thresholds: `device_event_ingest.yaml` workload `propane_warn_ppm: 500` / `propane_critical_ppm: 1000` (same as `propane_leak_response.yaml`, validated: positive finite, warn ≤ critical, else the run fails loudly); event `alarm_ppm` / `critical_ppm` / `threshold` fields are ignored and a message cannot override the workload values (the subscription wrapper does not forward them; the child's own defaults win). ppm ≥ critical → critical, ≥ warn → warning, both dispatch the propane response with `{ppm}` + the trusted thresholds. Safety payloads are type-checked: a `propane` / `leak` event with a non-object payload, missing / non-finite / negative / numeric-string `ppm`, or missing / non-boolean `water_leak` is a malformed safety event → not valid, severity critical, `rejected` event (critical) + one open critical `malformed_safety_event` alert per device and kind with `details.count` (DRAFT SQL, apply path unverified: T033) → `ingest-propane-trusted-threshold-ignores-event-alarm`, `ingest-malformed-safety-event-rejected-critical-alert`, `ingest-non-safety-unchanged-and-plain-rejects-stay-warning`, `ingest-thresholds-not-from-message-and-config-validated` (TC-001-32/33)
- [X] R40 (P2) Effective VLAN = the device's uplink access-link `vlan`, else its own `vlan`, else the parent's (`vlan_source`); guest-VLAN safety/camera checks use it. Validation rejects (blocking) an own `vlan` contradicting the uplink's access `vlan`, a trunk `vlans` list unless both link ends are edge_box / router / switch / access_point, and a link with both `vlan` and `vlans`. Owner decision D4 kept: a safety-critical device on the guest VLAN alerts without blocking; a camera in a guest room blocks → `topology-effective-vlan-from-access-link-alerts`, `reject-vlan-contradicting-access-link-and-end-device-trunk` (TC-001-34; `violation_link_vlan_guest.yaml`, `invalid_link_vlan_contradiction.yaml`)
- [X] R41 (P2) check_repo: collections embedded anywhere on a line of non-YAML text (JSON in markdown, comments, fixtures) are extracted (balanced, quotes respected), parsed and every leaf under a secret-named key must be a placeholder; an unparseable / unclosed embedded collection fails closed; `key: value` pairs are matched overlapping (keys inside a collection value) and after backticks. New SC-004 SSID rule (structural + line + block): any value under an SSID-named key (`ssid`, `wifi_ssid`, `ssid_guest`, `wifiSsid`, …) must be `<...>`, `${...}`, `{{ ... }}`, `example-…` / `placeholder-…` / `dummy-…` or `REDACTED`. The self-test pins the review's exact probes (an `api_key` list and a nested `token` map holding a non-placeholder string, embedded in non-YAML text, and a real-looking SSID, structured and text) — assembled in tests/check_repo.py, not repeated here — plus allowed placeholders (88 samples)
- [X] R42 (P3) `install_date` must be a real calendar date (month lengths + leap years, the same rules as the RFC 3339 parser) → `install-date-real-calendar-date` (TC-001-35, `invalid_install_date.yaml`: 2026-02-31, 2026-04-31, 2025-02-29 rejected; 2028-02-29, 2026-12-31 accepted)
- [X] R43 (P3) data-model.md no longer lists `inventory_load_rejected` as written: marked planned / not implemented (T016a stays open)
- [ ] T046 Dedicated propane subscription (`iot.events.propane.>` sibling of `subscriptions/leak_safety.yaml`, spec 005) so propane handling does not depend on the ingest's secondary dispatch path. *Open: out of scope for spec 001 (spec 005).*
- [ ] T047 Align `inventory_validate.yaml`'s SSID rule (git mode: `<PLACEHOLDER>` only) with check_repo's shared SSID placeholder set if example-/REDACTED-style SSIDs are wanted in inventories. *Open: inventories stay stricter for now.*

### Review round 7 (Codex round 4 on PR #23, 2026-12-11 — last extra pass, owner-approved; no further rounds)

- [X] R44 (P1) Safety actuation separated from event-time validation in `device_event_ingest.yaml`: a valid alarm payload (propane `ppm` ≥ trusted 500 → warning / ≥ 1000 → critical, or `water_leak: true`) from a well-formed device id is dispatched (`dispatch: true`) even when `ts` is not RFC 3339 or is > 300 s in the future; only the `iot.device` state update is rejected (`valid: false`, no bad `last_seen_at` / event time stored, `alarm_rejected: true`), logged as a critical `rejected` event + one open critical `safety_event_rejected` alert per device and kind (`details.count`, `details.dispatched`). With `apply=true` the response now runs FIRST (before any DB write), then `upsert_state` (valid) or `reject`. Kept: trusted thresholds only (event `alarm_ppm` etc. ignored), malformed payloads rejected critical without dispatch — also when the timestamp is bad too; a below-warn reading with a bad `ts` stays a warning rejection; a valid alarm with a malformed device id is rejected critical with the alert but cannot be dispatched → `ingest-safety-alarm-dispatched-despite-bad-timestamp` (propane 750 / 1250 and leak, each with an invalid and a future `ts`), `ingest-bad-payload-and-bad-timestamp-rejected-critical-no-dispatch`, `ingest-bad-timestamp-non-alarm-or-bad-device-id`, `ingest-apply-routing-dispatch-first-then-state-or-reject` (a copy of the playbook with only the postgres / playbook tools stubbed, run with `apply=true`; asserts `executed_steps`) (TC-001-38)
- [X] R45 (P2) Device-level `trunk_vlans` only on infrastructure (`edge_box`, `router`, `switch`, `access_point` — the INFRA_TYPES set used for link `vlans`); a non-empty list on any other device is a validation error (empty list allowed). `topology_check` counts the effective (link / own / inherited) VLAN in the defensive `GUEST_BRIDGED` analysis. data-model.md `trunk_vlans` row reconciled → `reject-device-trunk-vlans-on-end-devices` (TC-001-36, `invalid_device_trunk_vlans.yaml`: safety-critical Zigbee leak sensor with `trunk_vlans: [guest]` and a camera with `[cameras, guest]` rejected; edge box / switch / AP trunks valid)
- [X] R46 (P2) Secret / SSID scans through multi-line collections. `tests/check_repo.py` follows multi-line values statefully in non-YAML text: a whole-line `key:` followed by a sequence at the SAME indentation (`api_key:` / `- …`, valid YAML), an indented block, or a flow collection opening on that or the next line and closing lines later; and keys inside a line (JSON / flow text) whose collection does not close on the line or whose value starts the next line (collection or quoted scalar). The secret / SSID context is kept through nested lists / maps; unclosed or unparseable values fail closed. Self-test: the review's multi-line `api_key`, nested `token` and `wifi_ssid` probes (YAML-ish and JSON, same and deeper indentation) as reject cases plus placeholder / prose allow cases (113 samples, was 88). `inventory_validate.yaml` checks SSID-named keys recursively in git mode (every leaf in lists / maps must be `<PLACEHOLDER>`; numbers / booleans rejected), edge mode unchanged → `reject-real-ssid-inside-collections-git-mode` (TC-001-37, `ssid_collections.yaml`; the real-looking variant is generated by the suite's `prep` into `.noetl/test/`)
- [X] R47 (P3) `install_date` year must be 0001–9999 (PostgreSQL `date` has no year 0000) → `install-date-year-0001-to-9999` (TC-001-35: `0000-01-01` rejected, `0001-01-01` accepted)

### Review round 8 (Codex round 5 on PR #23, 2026-12-11 — owner option 1: fix in PR #23, safety-response refactor deferred to #22)

- [X] R48 (P1, in-scope part) Dispatch-failure resilience in `device_event_ingest.yaml`. **Investigation (noetl 9.20.0, source tag `v9.20.0` + live probes):** the runtime cannot catch a failing child playbook. A `kind: playbook` child that throws makes the calling step fail and aborts the whole parent run (probe: parent exit 1, later steps never run); a child that ends with status `error` is turned into an error by `child_result()` (`sub-playbook … ended with status error`); step `spec.on_error` is "not applied by the local runtime (nor by the server: no runtime reads it)" and fails `--strict`; tool `spec.policy` is refused locally; `final_step` and fan-out branches are skipped after an error. **Design:** `dispatch_safety` is now a shell step that starts the response in its OWN `${NOETL:-noetl} run playbooks/safety/<kind>_response.yaml --runtime local --payload '<json>' --json` process (path = one of two constants relative to the working directory; the single shell-quoted JSON argument is built in `normalize` from validated values only: device id, correlation id, the validated reading, the trusted 500 / 1000 thresholds). The shell step always exits 0 and prints `NOETL_DISPATCH_RC=<exit code>` + the child's JSON envelope. A new rhai step `dispatch_check` classifies the outcome: ok only if exit code 0, envelope `status: ok` and a final result that is not an error (`status` error / failed / failure / fail, `ok: false`, or a non-empty `error`). Otherwise `record_dispatch_failure` (postgres) writes one critical `safety_dispatch_failed` event + one open critical `safety_dispatch_failed` alert per device and kind (`details.count` incremented, `reason`, `rc`, `response`, `state_applied`; the child's error text is never stored), and the run STILL continues to `upsert_state` (valid ts) or `reject` (invalid / future ts: critical `rejected` event + `safety_event_rejected` alert). Kept: response before any DB write, dispatch independent of timestamp validity, trusted thresholds only, malformed payloads rejected critical without dispatch. The subscription wrapper needed no change (it still only binds fields and hard-codes apply / pg_auth / now). Tests: `nested4` copies the playbook with only its postgres steps stubbed next to response stubs and runs the REAL dispatch / check steps per variant → `ingest-apply-routing-dispatch-first-then-state-or-reject` (updated routes), `ingest-safety-dispatch-ok-no-failure-record-trusted-args` (stub ok: no `safety_dispatch_failed`, stub received `{ppm: 750}` + 500 / 1000 although the event carried `alarm_ppm` / `warn_ppm`), `ingest-safety-dispatch-failure-still-persists-and-alerts` (stub throws / returns `{status: error, ok: false}` / is missing: run exits 0, `record_dispatch_failure` then `upsert_state` for a valid leak alarm and then `reject` for propane alarms with an invalid and a future ts), `ingest-safety-dispatch-real-unrefactored-response-recorded` (the unchanged response playbooks, which cannot load: recorded, not aborted; runs only while they cannot load, so no HTTP is ever attempted) (TC-001-41). *DRAFT: the shell boundary needs the `noetl` CLI on the worker / edge box and runs the response with the local runtime; no timeout on the response process yet (T049); the apply path is still unverified against a database (T033).*
- [X] R49 (P2) Mapping keys under secret / SSID contexts are data. `tests/check_repo.py`: `ssid_leaves_ok` / `secret_leaves_ok` check every key (any depth, structured YAML / JSON, embedded flow collections, multi-line text blocks and JSON); a key passes only as a placeholder or one of the documented metadata names (below SSID keys VLAN names, radio bands, structural names; below secret keys `value` / `ref` / `type` / …) or in the declared alias map `credentials: {<alias_id>: gsm://...}`. Two existing allow samples that nested a non-placeholder key `inner` under `token` now use `value` (the `inner` form is a reject sample). `inventory_validate.yaml` (git mode): SSID map keys must be `<PLACEHOLDER>`, a declared VLAN name, a radio band id or a structural name; edge mode unchanged; secret-named fields were already rejected whenever non-empty. Self-test: the review's probes (`ssid_map: {<real SSID>: "<IOT_SSID>"}`, an `api_keys` map whose key is a short non-placeholder string) structured + text, nested, multi-line, numeric keys, plus placeholder-key / metadata / alias-map allow samples (181 self-test samples with R50, was 113) → `reject-real-ssid-map-keys-git-mode` (TC-001-39, `ssid_map_keys.yaml`; real-looking variant generated by `prep`)
- [X] R50 (P2) IPv4 guard parses dotted quads by hand (`tests/check_repo.py` + `inventory_validate.yaml` git mode): every valid address is rejected except RFC 5737, loopback 127/8 and (check_repo) 0.0.0.0, so CGNAT 100.64/10 (which `ipaddress` classifies as neither private nor global), multicast and reserved ranges are caught; any leading-zero octet form is rejected as non-canonical, also for documentation addresses (and no longer a placeholder `ip`); an address ending a sentence is caught. Still allowed: versions / dates with fewer parts, 5+-part numbers, octets > 255, and a `v`/`V` version token (`v1.0.0.1`, which both scanners used to flag). Self-test: CGNAT both ends + inside, the neighbours just below / above, leading-zero forms, multicast; allow samples for versions, dates, identifiers → `reject-cgnat-and-leading-zero-ipv4-git-mode` (TC-001-40, `ipv4_guard.yaml`: 6 devices × (`ip` + free-text `notes`) = 12 errors, none for the version-strings device, no value echoed)
- [X] R51 (P3) data-model.md: `rejected` events are critical for malformed safety events AND for valid alarms whose state update was rejected (invalid / future ts, malformed device id); new `safety_dispatch_failed` event / alert documented; note that the response playbooks are unchanged from main, not yet noetl 9.20 compatible, refactor deferred to #22 (T048); map-key and IPv4 rules documented. Acceptance TC-001-39..41 added.
- [ ] T048 Refactor `playbooks/safety/water_leak_response.yaml` and `propane_leak_response.yaml` for noetl 9.20.0 (strict validation: structured HTTP `auth`, replace the `kind: python` steps with rhai), add them to `tests/run_local.sh` strict validation and test the real child with mocked adapters. *Open: deferred by the owner to a separate PR under #22. Until then every real ingest dispatch is recorded as `safety_dispatch_failed`; the HA-local / hardware interlocks remain the primary shutoff.*
- [X] T049 Bound the response process started by `dispatch_safety` (timeout → `safety_dispatch_failed` with reason timeout). *Closed in review round 9 (R52): portable watchdog (perl `fork` / `setpgrp` / `alarm`, or a bash monitor-mode fallback — no GNU `timeout`), trusted `dispatch_timeout_s` (default 60, integer 1..600), whole process group terminated, rc 124 / reason `timed out`, output capped at 262144 bytes, persistence continues.*

### Review round 9 (Codex round 6 on PR #23, 2026-12-11 — owner "go" for all 7 findings; safety-response refactor still deferred to #22)

- [X] R52 (P1, T049) Bounded safety-response subprocess in `device_event_ingest.yaml`. `dispatch_safety` runs `${NOETL:-noetl} run … --json` in its own process group with stdout in a temporary file (no pipe a stray grandchild could hold open). Watchdog: perl (`fork`, `setpgrp`, `alarm`; SIGTERM to the group at `dispatch_timeout_s`, SIGKILL 1 s later) — present on macOS and Linux — else (or with `NOETL_IOT_DISPATCH_WATCHDOG=sh`, used by the tests) bash monitor mode + a background sleep that kills the group. GNU `timeout` is not used. `dispatch_timeout_s` is a trusted workload value (default 60, integer 1..600, number or digit string; anything else stops the run loudly) and is not forwarded by the subscription wrapper (a hostile message `dispatch_timeout_s: 99999` leaves 60). At most 262144 bytes of output are passed on; larger output is flagged `truncated` and never parsed (fails closed). The step prints `NOETL_DISPATCH_RC` + `NOETL_DISPATCH_FLAGS` (none / timeout / truncated / nocapture); a timeout is rc 124, reason "safety response timed out after N s (process group terminated)" → `safety_dispatch_failed`, then the event / state or critical rejection is persisted. Tests (TC-001-43): `ingest-safety-dispatch-timeout-kills-group-and-persists` (stub shell step records its PID and sleeps 30 s; `dispatch_timeout_s=1`; perl watchdog for a valid leak alarm and a bad-ts propane alarm, sh watchdog for the leak alarm: run exits 0 in < 15 s, rc 124, the recorded PID is gone, failure + state / rejection in one transaction; a fast stub with `dispatch_timeout_s=5` is unaffected), `ingest-safety-dispatch-output-bounded` (400 KB stub result → `truncated`, failure recorded), `ingest-dispatch-timeout-config-trusted-and-validated` (0, 601, abc, -5, 1.5 rejected; 600 accepted; default 60; message cannot override).
- [X] R53 (P1) Strict response-status allowlist in `dispatch_check`: success ONLY with exit code 0, no timeout / truncation, envelope status `ok`, and — when `final_result` is a map — `status` absent or in {ok, success, succeeded, completed, closed, dispatched} (case-insensitive, a string), `ok` absent or exactly `true`, `error` absent / empty / false. Anything else is `safety_dispatch_failed` with reason code `status_not_allowed` / `ok_false` / `error_set` (the child's own status / error text is never stored). Test (TC-001-44) `ingest-safety-response-status-allowlist`: warning, partial, valve_unverified, degraded, unknown, a numeric status, `ok: false` alone and `error` alone each fail independently; `status: Closed`, `status: dispatched` + `ok: true`, absent status, `ok: true` + empty error succeed.
- [X] R54 (P2) Atomic persistence: `record_dispatch_failure` is gone. After a dispatch, `dispatch_check` builds ONE transaction (`BEGIN;` failure event + alert when not ok, then the event + `iot.device` update (valid ts) or the critical rejection, `COMMIT;`) and the single postgres step `persist_dispatch` runs it; `upsert_state` (`normalize.sql.state_tx`) and `reject` (`normalize.sql.reject`) are each one transaction too. `details.state_applied` / `persisted` / `same_transaction` describe what that same transaction does. Tests (TC-001-42, no Postgres: rendered SQL): `ingest-each-path-one-transaction` (the real playbook has exactly three postgres steps, each running one pre-rendered transaction; `dispatch_check` routes only to `persist_dispatch`; state / reject / malformed transactions have exactly one BEGIN / COMMIT), `ingest-safety-dispatch-failure-one-transaction-with-event` (fail / nonok / missing: exactly one BEGIN / COMMIT pair, failure SQL first, then the state update or the rejection inside it, truthful `state_applied`), `ingest-safety-dispatch-ok-no-failure-record-trusted-args` and the routing case updated (`dispatch_safety` → `dispatch_check` → `persist_dispatch`). *DRAFT: rollback behaviour still to be shown against a real database (T033).*
- [X] R55 (P1) Guest-room capture bypass: `inventory_validate.yaml` recognises capture EVIDENCE from capture-specific fields at any depth (stream / rtsp / rtmp / hls / mjpeg / webrtc / onvif / snapshot / video / audio / camera URLs, `camera_*` / `video_*` / `audio_*` / `rtsp_*` / `stream_*` / `snapshot_*` / `mic_*` / `microphone_*` / `recording_*` keys and URL suffixes, `fov_tags`, `privacy_masks`, `recording(s)`, `microphone`, an `rtsp://` / `rtmp://` value) besides the type and `captures_*` flags, and rejects capture-specific fields on a device not declared capture-capable. Owner decisions kept: a guest-room camera blocks the load, a guest-VLAN safety device only alerts. Tests (TC-001-45): `reject-guest-room-motion-with-stream-url-probe` (the exact Codex probe, `invalid_capture_probe.yaml`: 2 errors, nothing written), `reject-capture-fields-undeclared-or-in-guest-room` (`invalid_capture_fields.yaml`: 14 errors incl. nested, rtsp value, multiple fields, a common-room undeclared field; a camera with stream / fov / masks in a common room, a doorbell camera outside and a plain motion sensor in a guest room stay valid).
- [X] R56 (P2) Path-specific map-key exceptions (`tests/check_repo.py` + `inventory_validate.yaml`): VLAN names only as direct keys of `ssid_by_vlan` (runtime: declared VLANs), band ids only under `ssid_by_band`, credential metadata names only inside a reference object (`ref` / `value` = gsm:// / `{{ }}` / `${VAR}`), alias ids only in the `credentials:` alias map; every other key below an SSID / secret key must be a placeholder (`staff` and structural names such as `primary` are no longer exceptions). Fixtures `ssid_collections.yaml` / `ssid_map_keys.yaml` adjusted (VLAN-name keys moved under ssid_by_vlan, no `primary` key). Tests (TC-001-46): `reject-ssid-map-keys-outside-their-declared-field` (`ssid_context_keys.yaml` + run-time variant: VLAN name under `ssid_map` and under `ssid_by_band`, band under `ssid_by_vlan`, `primary` below a band, an undeclared VLAN → 5 errors in git mode, 0 as committed, edge mode accepted) and check_repo self-tests (the exact Codex probes — the VLAN name guest as an ssid_map key, `name` as an api_keys key — in flow / block / multi-line JSON, structured and text; allowed counterparts).
- [X] R57 (P2) Timestamps: the RFC 3339 parsers in `device_event_ingest.yaml` and `health_evaluate.yaml` require years 0001–9999 as written AND after UTC normalisation (bounds -62135596800000 / 253402300799999 ms), and every emitted timestamp has a zero-padded 4-digit year. A valid safety alarm with a year-0000 `ts` is still dispatched (only its state update is rejected). Tests (TC-001-47): `ingest-timestamp-years-0001-9999-zero-padded` (0000, 0001 with / without an offset landing on or crossing 0001-01-01, 9999-12-31T23:59:59.999Z parses, a -00:01 offset crossing 9999-12-31, year 0999 with offset → `'0999-06-01T10:00:00.250Z'::timestamptz`), `health-timestamp-years-0001-9999-zero-padded` (observations: 3 bad, 0999 / 0001 padded in states and SQL; `now` = year 0000 or crossing 0001 stops the run).
- [X] R58 (P2) New-device grace vs a prior never-seen `offline`: "seen before" = durable evidence only (observation time, `ever_seen: true` or any stored `last_seen_at`; previous `online` / `degraded`), no longer a previous `offline` status or an open offline alert. `device_health_sweep.yaml` `read_state` now also supplies `ever_seen` (= `last_seen_at IS NOT NULL`). Tests (TC-001-25b): `grace-prior-never-seen-offline-returns-to-grace` (previous offline + open alert, no last_seen_at, installed today → `unmonitored`, `in_grace`, the never-seen alert superseded in the SQL, no alert upsert), `grace-seen-device-gone-silent-still-offline` (DB last_seen_at 02:00 → offline + alert; `ever_seen: true` without a time → offline, "grace not applied (device was seen before …)"; the sweep's read_state supplies `ever_seen`).
- [X] R59 Docs: data-model.md (capture evidence, path-specific key exceptions, timestamp years, grace evidence, dispatch timeout / allowlist / single transaction), acceptance TC-001-25b, 39, 41..47, tests/README.md, README.md. L1-local: 108 cases pass.

### Review round 10 (Codex round 7 on PR #23, 2026-12-11 — owner "yes" for all 5 findings; safety-response refactor still deferred to #22)

- [X] R60 (P1) Guest-room capture bypass via a bare container: `inventory_validate.yaml` treats a BARE capture container (`camera(s)`, `video(s)`, `audio`, `microphone(s)`, `mic(s)`, `stream(s)`, `rtsp`, `rtmp`, `webcam(s)`, `cctv`, `nvr`, `dvr`, `snapshot(s)`, `onvif`, `intercom`, `doorbell_camera`, `ip_camera`, `livestream`, `live_view`, `hls`, `mjpeg`, `webrtc`, `footage`, `*_camera(s)` / `*_microphone(s)` / `*_mic` / `*_webcam`) at any depth in maps and lists as capture evidence when it holds something (non-empty map / list / string, `true`, a number; null / false / "" / [] / {} are not evidence). Keys normalised (camelCase → snake_case, `-` → `_`, case-insensitive) and matched as whole names / prefixes / suffixes, never substrings; new prefixes `webcam_` / `cctv_` / `nvr_` / `dvr_` / `onvif_` / `intercom_` / `rtmp_` / `doorbell_camera_` …; a VLAN name as a direct key of a `*vlan*` map (`ssid_by_vlan.cameras`) is a network name (contents still scanned). Tests (TC-001-48): `reject-guest-room-motion-with-camera-container-probe` (the exact Codex probe `camera: {url: <CAMERA_STREAM_URL>}`: 2 errors, topology `valid: false` / `blocking: true`, nothing written), `reject-capture-containers-any-depth` (19 errors: nested list, deeper nesting, `video` / `Microphone` / `audio` / `streams` / `stream` / `cctv` / `rtsp` / `doorbell-camera` containers, `vlan_map.cameras.camera`, an undeclared `webcam` in a common room; a camera with camera / microphone containers in a common room is valid).
- [X] R61 (P2) Shell-fallback watchdog orphan: every termination (timeout or output overflow) is now SIGTERM to the process group, 1 s grace, then SIGKILL to the group ALWAYS — also when the top-level process already exited on SIGTERM — in both the perl and the sh fallback (the old sh fallback cancelled its watchdog before the KILL). Test (TC-001-50) `ingest-safety-dispatch-timeout-kills-term-ignoring-descendants`: the leader exits on TERM, a grandchild traps TERM; with both watchdogs the grandchild's PID is gone, rc 124, failure + state in one transaction.
- [X] R62 (P2) 256 KiB cap enforced WHILE capturing: the child's stdout is a pipe into a bounded copier (perl `select` loop / `head -c 262145` in the sh fallback) that stores at most 262145 bytes; on overflow the process group is terminated at once (flag `truncated` → `safety_dispatch_failed`, never parsed). The exit code comes from the child itself (perl `waitpid`; sh: a status file written by the pipeline's first element), never from the copier; the timeout still applies to a child that stops writing and hangs. Test (TC-001-51) `ingest-safety-dispatch-output-capped-while-streaming`: the response process replaced by a fake writer (64 MiB then never exits; 4 MiB then ignores TERM and hangs), perl and sh: largest capture file seen = 262145 bytes, `truncated` (not a timeout) in < 12 s with `dispatch_timeout_s=20`, writer gone, temp files removed, event persisted (before the fix: 4 MiB / 64 MiB on disk and a 20 s timeout).
- [X] R63 (P2) Recording false positive: `recording_*` is no longer blanket capture evidence. Media recording keys still are (`recording_*` / `*_recording(s)` with a media token — url, uri, stream, video, audio, clip, footage, camera, rtsp, snapshot, mic, microphone, media; `record_video` / `record_audio`; url / uri / media-named keys below a bare `recording(s)` map); generic settings (`recording_interval_seconds`, `recording_mode`, `recording_retention_days`, `recordings.interval_seconds`) are not evidence on a non-capture device and are allowed on a capture device. Tests (TC-001-49): `guest-room-motion-recording-interval-valid` (the exact Codex probe and `valid_capture_lookalikes.yaml`: 0 errors), `reject-media-recording-keys-in-guest-room` (recording_url, video_recording, settings.audio_recording, recording.url, recording_stream_path → 11 errors; a camera with recording settings in a common room is valid).
- [X] R64 (P2) `device_health_sweep.yaml`: `sweep.valid == false` routes to the throwing step `reject_invalid` (exit 1, matching README) — before `apply` / `notify`, no database write, no output file (health_evaluate writes nothing for an invalid inventory); the message lists the validation errors (entry + field, never a value; ≤ 50, each ≤ 300 characters). Test (TC-001-52) `sweep-invalid-inventory-exits-nonzero-writes-nothing`: `invalid_missing_room.yaml` and `invalid_literal_secret.yaml` → non-zero exit, `inventory rejected (nothing evaluated, written or applied)`, `wifi_psk` named but its value not echoed, no `apply` step, out_dir not created.
- [X] R65 Docs: data-model.md (capture containers / recording narrowing / VLAN-key exception, streaming output cap and always-KILL), acceptance TC-001-48..52, tests/README.md, README.md. L1-local: 115 cases pass.

### Review round 11 (Codex round 8 on PR #23, 2026-12-11 — owner approved the explicit device schema; safety-response refactor still deferred to #22)

- [X] R66 (P1) Explicit device schema: `inventory_validate.yaml` validates every device against an allowlist of fields (data-model.md "Device schema" table) instead of hunting for capture-shaped keys; unknown fields are rejected (`unknown field '<k>'`, value never echoed). Capture fields (`stream_url`, `snapshot_url`, `fov_tags`, `privacy_masks`, `retention_days`, `record_audio`, `record_video`) are allowed only on capture devices and are blocked in guest rooms; Wi-Fi / SSID fields only on `access_point` / `router`; `attributes` is a flat map of scalars (≤ 64 keys, snake_case keys, no URLs, ≤ 256 chars; guest rooms: a fixed key allowlist); `audio_alarm` is a plain boolean, not capture evidence. The capture-evidence scan stays as defence in depth (adds `capture`, `media_capture`, `media`, `recorder` containers; `recording.codec/path/file`). Existing fixtures migrated to schema fields / `attributes` (error counts: fields 14→19, containers 19→29, recording 11→16, probes 2→3). Tests (TC-001-53): `reject-guest-room-capture-semantic-container-probes` (the 4 Codex probes → 12 errors, blocking), `reject-unknown-device-fields-and-mistyped-schema-fields` (12 errors), `schema-every-committed-valid-inventory-still-validates` (15 files, 0 errors).
- [X] R67 (P1) ARG_MAX in safety dispatch: `device_event_ingest.yaml` bounds the inbound payload at 65536 serialized bytes (an oversized valid leak / propane keeps only the validated field and is marked `payload_truncated`; oversized malformed safety events → critical rejection; other oversized events → warning rejection), and dispatches only a minimal `safety_payload` (`{water_leak: true}` / `{ppm}`) + trusted 500 / 1000 thresholds, with an asserted ≤ 1024-character dispatch argument that fails closed. Deviation: noetl 9.20 offers no stdin / temp-file handoff into a child workload (`-i` is not merged into the workload, `--payload @file` is refused, the shell tool has no env / stdin), so the bounded argv is used. Tests (TC-001-54): `ingest-oversized-safety-event-minimal-dispatch-payload`, `ingest-oversized-alarm-dispatched-with-minimal-payload-and-persisted` (> 300 KiB leak and propane via a wrapper playbook).
- [X] R68 (P1) Response result shape: `dispatch_check` fails closed on a non-object final result (`result_not_object`) and on an object with neither `status` nor `ok` (`no_ok_status`), checked after `status_not_allowed` / `ok_false` / `error_set`. Test (TC-001-57) `ingest-safety-response-non-object-result-fails-closed`: string / array / number / bool / null / `{}` / `{valve: closed}` → `safety_dispatch_failed`; `{status: ok}`, `{ok: true}`, `{status: Closed}` → success.
- [X] R69 (P2) URL query / fragment credentials: `inventory_validate.yaml` (git and edge mode) and `tests/check_repo.py` reject a literal value in a secret-named query or fragment parameter (`token`, `access_token`, `api_key`, `sig`, `X-Amz-Signature`, `Client-Secret`, `sid`, percent-encoded names, `;` separators …); placeholders (`<…>`, `${…}`, template braces, gsm://, REDACTED, example- / placeholder- / dummy-, empty) are allowed; values are never echoed. Tests (TC-001-55): `reject-url-query-and-fragment-credentials` (9 errors in git and edge mode) + check_repo self-tests.
- [X] R70 (P3) Git-mode IPv6: `inventory_validate.yaml` mirrors check_repo.py — any real-looking IPv6 address (incl. `::ffff:` mapped, bracketed with a port, zone ids) is rejected in git mode; 2001:db8::/32, `::`, `::1`, MACs, times, ratios and `std::` paths are allowed; edge mode unchanged. Test (TC-001-56) `reject-raw-ipv6-in-attributes-git-mode` (6 errors git, 0 edge) + check_repo self-tests.
- [X] R71 Docs: data-model.md (device schema table, migration note, URL query secrets, IPv6, result-shape allowlist, bounded dispatch input), acceptance TC-001-53..57, tests/README.md, README.md. L1-local: 123 cases pass.

### Open DRAFT notes

- [X] T041 (was: python-step input rendering) Obsolete: no python steps; structured inputs are JSON strings parsed in rhai.
- [ ] T042 Where the heartbeat policy lives for the DB-backed sweep: the playbooks use the inventory `health_policy` (overridable per run); the DB has no policy table. *Open: decide whether the load stores it.*
- [X] T043 A newly added device has no heartbeat, so its first sweep reports it `offline` ("never seen") and raises a burst of alerts. *Decided 2026-12-11 (D9): tunable grace period `health_policy.new_device_grace_minutes` (0 disables; proposed default 1440 = 24 h). Never-seen devices inside it are `unmonitored` with a "new device" reason, no offline alert; registration time = `install_date` 00:00 UTC, else the `registered_at` sweep input; unknown = no grace; never applied once the device was seen.* → `grace-*` suite cases (TC-001-25). Follow-up: feed `registered_at` from the `device_added` event once the DB-backed sweep inputs exist (T044).
- [X] T044 DB-backed sweep inputs: guarded `kind: postgres` `read_state` step in `device_health_sweep.yaml` (apply only) returns previous statuses, open alerts/tasks, latest observation per device and `registered_at` from `device_added` as one JSON object mapped onto the health inputs (R31). *DRAFT: the query and the result shape of `kind: postgres` are not yet run against a database — verify with T033 on staging.*
- [ ] T045 DRAFT — before the first `apply=true` run: confirm how the noetl template engine renders the pre-escaped SQL literals into `kind: postgres` commands (no autoescape / HTML-escaping of `'`, `"`, `<`, `&`), for `inventory_load` (`{{ plan.sql }}`), `device_health_sweep` and `device_event_ingest` (`{{ normalize.sql.* }}`, which replaced `'{{ x | tojson }}'`, whose single-quote handling was never confirmed). Prefer bound parameters if `kind: postgres` in the target runtime supports them. *Open: needs the staging DB (T031/T033).*

---

## Owner decisions (2026-12-10, PR #23 open questions)

Recorded in spec.md → Clarifications. All five are implemented in the playbooks and covered by suite cases.

- [X] D1 Heartbeat windows: 15 min safety-critical (leak, propane, etc.), 60 min otherwise, configurable → `health-offline-safety-critical-15min`, `health-window-configurable`.
- [X] D2 Keep `unreachable-via-parent` and `unmonitored` health states → `health-unreachable-via-parent`, `health-online-and-unmonitored`.
- [X] D3 Devices removed from the inventory are deactivated, never deleted → `load-deactivate-never-delete`.
- [X] D4 Safety-critical device on the guest VLAN: alert, load not blocked → `guest-vlan-safety-critical-alerts-not-blocks`; camera in a guest room: load rejected → `reject-camera-in-guest-room-blocks`.
- [X] D5 Cloud-dependent devices: assume MRCOOL and the lock vendor only; revisit with the real inventory (#18, T040). Enforced by inventory_validate since review round 5 (R32).

## Owner direction (2026-12-11)

- [X] D6 Spec 001 as NoETL playbooks in local run mode, no Python package → this task list, plan.md.

## Owner decisions (2026-12-11, edge-case questions)

Recorded in spec.md → Clarifications (Session 2026-12-11). Numbered D7–D9 because D6 above is already taken.

- [X] D7 Derived correlation ids (`load-`/`sweep-`/`ingest-` + sha256 prefix) when none is passed in are fine → R3, `correlation-id-sanitized-and-sql-escaped`, `ingest-sign-of-life-clears-cloud-flag`.
- [X] D8 Real IPs/MACs in the git-ignored `.noetl/out/topology.json` in edge mode are fine (git mode still rejects them) → `accept-real-network-data-edge-mode`, `reject-real-network-data-git-mode`.
- [X] D9 New-device grace period is tunable in the health policy: `health_policy.new_device_grace_minutes` (0 disables; 1440 = 24 h is a proposed default, the owner gave no number) → T043; `grace-never-seen-new-device-not-offline`, `grace-registered-at-workload-input`, `grace-past-period-or-unknown-registration-offline`, `grace-expired-offline-as-usual`, `grace-zero-disables`, `grace-default-1440-when-absent`, `grace-first-heartbeat-normal-rules`, `grace-not-applied-after-device-was-seen`, `grace-never-hides-real-outage`, `grace-policy-validated`, `grace-workload-override-validated`.

## Dependencies & Execution Order

- Setup → Foundational → US1 → US2 → US3 → Polish. DB tasks (T031–T033, T039, T044) need the staging edge box.
- US2 reads the US1-validated inventory (topology_check calls inventory_validate); US3 uses the US2 topology paths
  (health_evaluate calls topology_check) and the ingest playbook for heartbeats.

## Implementation Strategy

MVP: validated inventory + transactional upsert SQL locally (done), then segmentation before any automation goes live
(SC-001), then DB runs on staging (T031–T033), schedule (T034), dashboard (T024).

## Notes

- No real network data or secrets anywhere; the validator playbook + check_repo enforce it (SC-004).
- The health sweep only classifies and notifies; it never actuates valves, locks or HVAC (Constitution I).
