# Implementation Plan: MRCOOL Mini-Split HVAC Telemetry & Control

**Branch**: `002-mrcool-hvac` | **Date**: 2026-12-09 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `/specs/002-mrcool-hvac/spec.md`

## Summary

Bring MRCOOL mini-splits into Home Assistant (local path preferred), bridge HA state changes to MQTT → NATS `IOT_EVENTS` (`iot.events.hvac.<device_id>`), ingest with `device_event_ingest`, and control via `playbooks/hvac/apply_room_preferences.yaml` calling the HA REST API (`climate.set_temperature`, `climate.set_hvac_mode`) with bounds, confirmation and audit.

## Technical Context

**Language/Version**: NoETL playbook DSL `noetl.io/v2`, Python 3.11 in `python` steps, SQL

**Primary Dependencies**: Home Assistant climate entities; MRCOOL integration DRAFT [NEEDS CLARIFICATION: cloud custom component vs. local ESPHome vs. IR blaster]; NATS MQTT gateway; noetl cli 9.x

**Storage**: Postgres `iot.reading`, `iot.device`, `iot.preference`; EHDB for command audit

**Testing**: `noetl run --runtime local --set room_id=room-1 --set setpoint_c=21` against a mocked HA endpoint; fixture `tests/fixtures/events/hvac_telemetry.json`; HA test instance for integration

**Target Platform**: Edge box (Linux) with HA and noetl worker

**Project Type**: Playbook/config repository

**Performance Goals**: Command issued < 5 s after request; confirmation ≤ 2 min

**Constraints**: Must work with internet down if local integration chosen; bounded setpoints

**Scale/Scope**: ~10 indoor units [NEEDS CLARIFICATION]

## Constitution Check

| Principle | Status | Note |
|-----------|--------|------|
| I Safety-First | Pass | Setpoint clamps; freeze alarm; HVAC standby on window-open |
| II Local-First | Partial | Local control requires HA local integration; cloud-only path flagged as risk |
| III Guest Privacy | Pass | Only room-level comfort data; preferences linked to stay id, not identity |
| IV Least Privilege & Secrets | Pass | `ha_token`, `mrcool_api` aliases via gsm:// |
| V Observable Everything | Pass | Commands and confirmations logged with correlation id |
| VI Playbooks as Automation | Pass | Control through `apply_room_preferences` playbook |
| VII Test-First | Pass | TC-002-xx with mocked HA before real units |

## Architecture

```mermaid
sequenceDiagram
    participant U as MRCOOL unit
    participant HA as Home Assistant
    participant N as NATS IOT_EVENTS
    participant S as noetl subscribe
    participant P as apply_room_preferences
    participant DB as Postgres + EHDB
    U->>HA: state (WiFi / local, DRAFT)
    HA->>N: MQTT iot/events/hvac/DEVICE_ID
    N->>S: pull message
    S->>DB: device_event_ingest (reading + state)
    Note over P: triggered by check-in, schedule or staff
    P->>DB: read room preference + bounds
    P->>HA: POST /api/services/climate/set_temperature
    HA->>U: apply setpoint
    U->>HA: new state
    HA->>N: telemetry confirms setpoint
    P->>DB: audit command + confirmation
```

## Project Structure

### Documentation (this feature)

```text
specs/002-mrcool-hvac/
├── spec.md
├── plan.md
├── research.md        # TODO: MRCOOL integration options
└── tasks.md           # TODO
```

### Source Code (repository root)

```text
playbooks/hvac/apply_room_preferences.yaml
playbooks/ingest/device_event_ingest.yaml
subscriptions/iot_events.yaml
db/schema.sql                          # iot.reading, iot.preference
config/devices.example.yaml            # hvac units per room
tests/fixtures/events/hvac_telemetry.json
tests/acceptance/002-mrcool-hvac.md
```

**Structure Decision**: Reuse shared ingest; HVAC-specific logic only in `playbooks/hvac/`.

## Complexity Tracking

| Violation | Why Needed | Simpler Alternative Rejected Because |
|-----------|------------|-------------------------------------|
| Possible cloud-only control (II) | Some MRCOOL models may lack a local API | No alternative yet; tracked as [NEEDS CLARIFICATION], freeze alarm still local |
