# Implementation Plan: Device Inventory & Network Topology

**Branch**: `001-device-inventory-topology` | **Date**: 2026-12-09 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `/specs/001-device-inventory-topology/spec.md`

## Summary

Single source of truth for devices, rooms, zones and network links. Inventory YAML (placeholders in git, real values on the edge box only) is validated and upserted into Postgres schema `iot` by a NoETL playbook; a scheduled `device_health_sweep` playbook derives health from heartbeat events on NATS `IOT_EVENTS` and alerts on silent safety-critical devices. Topology is rendered as a graph from `iot.network_link`.

## Technical Context

**Language/Version**: NoETL playbook DSL (`noetl.io/v2`), Python 3.11 in `python` tool steps, SQL (PostgreSQL 16)

**Primary Dependencies**: noetl cli 9.x (`noetl run`, `noetl subscribe`), NATS JetStream, Home Assistant (device registry export, DRAFT), PyYAML for repo checks

**Storage**: PostgreSQL `iot` schema (device, room, zone, network_link, event); EHDB event log for audit

**Testing**: `tests/check_repo.py` (schema/lint), `noetl run --runtime local --set ...` playbook tests with fixtures, acceptance cases in `tests/acceptance/001-device-inventory-topology.md`

**Target Platform**: On-prem edge box (Linux mini PC) [NEEDS CLARIFICATION: exact hardware]

**Project Type**: Playbook/config repository (automation + data model)

**Performance Goals**: Inventory load of ~200 devices < 30 s; health sweep every 5 min < 10 s

**Constraints**: Works with internet down; no real network data or secrets in git

**Scale/Scope**: ~50–200 devices, ~10 rooms, 4 VLANs

## Constitution Check

| Principle | Status | Note |
|-----------|--------|------|
| I Safety-First | Pass | Safety class per device; offline safety-critical devices alert (FR-007) |
| II Local-First | Pass | Postgres/NATS/noetl on edge box; cloud-unreachable is a distinct state |
| III Guest Privacy | Pass | No guest data in this feature; cameras only mapped, never in guest rooms |
| IV Least Privilege & Secrets | Pass | Only credential aliases (`gsm://<GCP_PROJECT>/iot-...`) stored; validator rejects literals |
| V Observable Everything | Pass | Every change/health transition → EHDB with correlation id |
| VI Playbooks as Automation | Pass | Load and sweep are versioned playbooks |
| VII Test-First | Pass | Acceptance TCs + heartbeat-missing fixture before implementation |

## Architecture

```mermaid
flowchart LR
    Y["config/devices.yaml (edge only)"] --> L["playbook: inventory load (DRAFT)"]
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
├── research.md        # TODO: HA registry export, auto-discovery options
├── data-model.md      # TODO
└── tasks.md           # TODO (/speckit-tasks)
```

### Source Code (repository root)

```text
config/devices.example.yaml           # inventory template (placeholders)
db/schema.sql                         # iot.device, room, zone, network_link, event
playbooks/ingest/device_event_ingest.yaml
playbooks/inventory/device_health_sweep.yaml
subscriptions/iot_events.yaml
tests/check_repo.py
tests/acceptance/001-device-inventory-topology.md
tests/fixtures/events/sensor_heartbeat_missing.json
```

**Structure Decision**: No application code; inventory is YAML + SQL + playbooks. An inventory-load playbook (`playbooks/inventory/inventory_load.yaml`) is to be added in tasks.

## Complexity Tracking

No violations.
