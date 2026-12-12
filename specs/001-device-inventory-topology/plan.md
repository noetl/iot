# Implementation Plan: Device Inventory & Network Topology

**Branch**: `001-device-inventory-topology` | **Date**: 2026-12-09 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `/specs/001-device-inventory-topology/spec.md`

## Summary

Single source of truth for devices, rooms, zones and network links. Inventory YAML (placeholders in git, real values on the edge box only) is validated and upserted into Postgres schema `iot` by a NoETL playbook; a scheduled `device_health_sweep` playbook derives health from heartbeat events on NATS `IOT_EVENTS` and alerts on silent safety-critical devices. Topology is rendered as a graph from `iot.network_link`.

## Technical Context

**Language/Version**: NoETL playbook DSL (`noetl.io/v2`) only — logic in `kind: rhai` steps (pure rhai: no regex,
clock or I/O; JSON via `parse_json`/`to_json`), glue in `kind: shell` (mikefarah `yq` v4 turns YAML/JSON files into
JSON; only small, charset-checked paths are rendered into a command), `kind: sink` writes output files (SQL, JSON,
Mermaid never pass through a shell argument: Linux caps one at 128 KiB), `kind: playbook` for composition, SQL
(PostgreSQL 16) generated as text. No
Python package (owner direction 2026-12-11: "use noetl playbooks — in local run mode in the beginning").

**Primary Dependencies**: noetl CLI >= 9.19 (`noetl run --runtime local`, `noetl dsl validate --strict`,
`noetl subscribe`), yq v4, NATS JetStream, Home Assistant (device registry export, DRAFT), PyYAML for the static
repo checks only

**Storage**: PostgreSQL `iot` schema (device, room, zone, network_link, event, device_room_history, device_health,
alert, maintenance_task); EHDB event log for audit. Locally, SQL is written to `.noetl/out/*.sql` (git-ignored) and
only executed by the `apply` branch (`kind: postgres`, `auth: pg_iot`, `apply=true`) on the edge box.

**Testing**: `tests/check_repo.py` (static: schema/lint/secrets, no spec 001 Python), `bash tests/run_local.sh`
(`noetl dsl validate --strict` + `tests/playbooks/spec001_suite.yaml`, playbook-native assertions in rhai against
fixtures, no DB/network), acceptance cases in `tests/acceptance/001-device-inventory-topology.md`

**Target Platform**: On-prem edge box (Linux mini PC) [NEEDS CLARIFICATION: exact hardware]

**Project Type**: Playbook/config repository (automation + data model)

**Performance Goals**: Inventory load of ~200 devices < 30 s; health sweep every 5 min < 10 s

**Constraints**: Works with internet down; no real network data or secrets in git

**Scale/Scope**: ~50–200 devices, ~10 rooms, 4 VLANs

**Resolved decisions** (owner, 2026-12-10; see spec.md Clarifications): heartbeat windows 15 min safety-critical /
60 min otherwise (configurable); health states include `unreachable-via-parent` and `unmonitored`; removed devices
are deactivated, never deleted; safety-critical-on-guest-VLAN alerts staff without blocking the load, a camera in a
guest room rejects the load; cloud-dependent devices are assumed to be MRCOOL and the lock vendor only (revisit with
the real inventory, #18).
Owner, 2026-12-11: derived correlation ids (`load-`/`sweep-`/`ingest-` + sha256 prefix) are fine when none is
passed in; real IPs in the git-ignored `.noetl/out/topology.json` in edge mode are fine; the new-device grace period
(T043) is tunable: `health_policy.new_device_grace_minutes` (0 disables; proposed default 1440 = 24 h, no number
given by the owner). In-grace devices are `unmonitored` (no new status value, schema CHECK unchanged), registration
time = `install_date` 00:00 UTC, else the `registered_at` sweep input; unknown = no grace.

## Constitution Check

| Principle | Status | Note |
|-----------|--------|------|
| I Safety-First | Pass | Safety class per device; offline safety-critical devices alert after 15 min (FR-007) |
| II Local-First | Pass | Postgres/NATS/noetl on edge box; cloud-unreachable is a distinct state |
| III Guest Privacy | Pass | No guest data in this feature; cameras only mapped, never in guest rooms |
| IV Least Privilege & Secrets | Pass | Only credential aliases (`gsm://<GCP_PROJECT>/iot-...`) stored; validator rejects literals |
| V Observable Everything | Pass | Every change/health transition → EHDB with correlation id |
| VI Playbooks as Automation | Pass | Load and sweep are versioned playbooks |
| VII Test-First | Pass | Acceptance TCs + heartbeat-missing fixture before implementation |

## Architecture

```mermaid
flowchart LR
    Y["config/devices.yaml (edge only)"] --> L["playbook: inventory_load (validate, topology, SQL)"]
    L --> PG[("Postgres iot.device / room / zone / network_link")]
    HB["heartbeat events iot.events.heartbeat.*"] --> N["NATS IOT_EVENTS"]
    N --> S["noetl subscribe iot_events"]
    S --> I["device_event_ingest"]
    I --> PG
    CRON["schedule every 5 min"] --> H["device_health_sweep"]
    PG --> H
    H -->|"offline safety-critical"| A["alert staff (010)"]
    H --> E[("EHDB event log")]
    PG --> G["gateway / gui topology view (014)"]
```

## Project Structure

### Documentation (this feature)

```text
specs/001-device-inventory-topology/
├── spec.md
├── plan.md
├── research.md        # TODO: HA registry export, auto-discovery options (tasks.md T017, T025)
├── data-model.md      # inventory format, topology/health rules, tables
└── tasks.md           # test-first task list
```

### Source Code (repository root)

```text
config/devices.example.yaml           # inventory template (placeholders)
db/schema.sql                         # iot.device, room, zone, network_link, event, device_room_history,
                                      # device_health, alert, maintenance_task
playbooks/inventory/
├── inventory_validate.yaml           # FR-001/002: shell(yq) -> rhai validation (all-or-nothing, git/edge mode)
├── topology_check.yaml               # FR-004/005/009: playbook(validate) -> rhai graph/segmentation/Mermaid -> files
├── health_evaluate.yaml              # FR-006/007: playbook(topology) -> shell(yq events) -> rhai health + sweep SQL
├── inventory_load.yaml               # FR-003/008: playbook(topology) -> rhai upsert SQL -> file; reject; apply (pg)
└── device_health_sweep.yaml          # wrapper: playbook(health_evaluate) -> apply (pg) -> notify (HA), guarded
playbooks/ingest/device_event_ingest.yaml   # rhai normalize (local); postgres steps only with apply=true
subscriptions/iot_events.yaml
tests/check_repo.py                   # static checks only (no inventory validation logic)
tests/playbooks/spec001_suite.yaml    # playbook-native test suite (kind: playbook + rhai asserts)
tests/run_local.sh                    # dsl validate --strict + suite, PASS/FAIL per case
tests/acceptance/001-device-inventory-topology.md
tests/fixtures/inventory/*.yaml, tests/fixtures/events/*.json
```

**Structure Decision**: Spec 001 is implemented directly as NoETL playbooks that run with
`noetl run --runtime local` (no database, no network) and later unchanged on the edge box with `apply=true`.
Decision logic is pure rhai (deterministic, no host functions such as `timestamp`, so `now` is a workload input);
sub-playbooks are composed with `kind: playbook` + `return_result: true` + `result_step`, and results are passed
on as JSON strings through step `args` (`{{ step.data }}`) and parsed with `parse_json`. Generated SQL is one
BEGIN..COMMIT script; local mode writes it to `.noetl/out/`, the guarded `apply` step runs it with `kind: postgres`.

Local-runtime notes (noetl 9.19): `python` and `iterator` are not available locally; conditions support only
`==`, `!=`, `in`, `and`/`or`/`not` (no `>`/`<`); a shell step's stdout is `<step>.data` when it is a JSON object but
only `<step>.result` when it is a JSON array; rhai functions get arguments by value; a `kind: playbook` step's
result is not a rhai scope variable (pass it through `args`).

## Complexity Tracking

No violations.
