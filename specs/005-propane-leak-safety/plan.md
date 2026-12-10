# Implementation Plan: Propane Leak Safety

**Branch**: `005-propane-leak-safety` | **Date**: 2026-12-09 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `/specs/005-propane-leak-safety/spec.md`

## Summary

The plan has two layers. The first is a hardware/HA-local layer: the detector closes the gas valve through an interlock, with an HA automation as backup. The second is a NoETL orchestration layer: detector events flow over MQTT into the NATS stream `IOT_EVENTS`, and `noetl subscribe` (`subscriptions/propane_safety.yaml`, to add in T007) runs `playbooks/safety/propane_leak_response.yaml`. That playbook verifies the valve state, records the `safety_incident` in Postgres and EHDB, notifies people with evacuate/911-first wording, commands ventilation, and enforces the "never auto-reopen" rule.

## Technical Context

**Language/Version**: NoETL playbook DSL `noetl.io/v2` (server 4.x / cli 9.x). Python 3.11 for inline `python` steps and tests.

**Primary Dependencies**: Home Assistant (REST API), Zigbee2MQTT or Z-Wave JS, NATS JetStream with the MQTT gateway, `noetl subscribe`, a notification provider (alias `notify_sms`; DRAFT).

**Storage**: Postgres schema `iot` (`safety_incident`, `event`, `device`) plus EHDB event log.

**Testing**: `tests/check_repo.py` (lint), `noetl run --runtime local --set ...` with fixtures, integration against NATS and an HA test instance, and failure drills.

**Target Platform**: On-prem edge box (Linux mini PC, DRAFT MS-A2 class) on a UPS.

**Project Type**: Automation playbooks plus config (no standalone service).

**Performance Goals**: Valve close ≤ 5 s (local path). Incident opened ≤ 5 s after the event reaches NATS. First notification ≤ 30 s.

**Constraints**: Safety must work with NoETL, NATS or the internet down. The system must never auto-open gas. Devices tagged `ignition_risk` must not be switched in the leak zone.

**Scale/Scope**: About 4–8 propane detectors, 1–2 shutoff valves, 1 site.

## Constitution Check

| Principle | Status | Note |
|-----------|--------|------|
| I Safety-First | Pass | Hardware interlock and HA-local close come first. The system never auto-reopens. Human ack and manual reset are required. |
| II Local-First | Pass | The whole path runs on the edge box. Cloud is used only for SMS delivery, with a local siren as fallback. |
| III Guest Privacy | Pass | Tablet guidance holds no PII, and notifications contain room ids only. |
| IV Least Privilege & Secrets | Pass | `ha_token`, `notify_sms`, `pg_iot` and `nats_iot` resolve via `gsm://<GCP_PROJECT>/iot-*`. The HA token is scoped to the valve and notify services. |
| V Observable Everything | Pass | Every step writes to EHDB with `correlation_id = incident id`. |
| VI NoETL Playbooks | Pass | Orchestration lives in the versioned playbook. The HA-local automation is documented and exported to `config/ha/` (DRAFT). |
| VII Test-First | Pass | The acceptance table and all 6 drills are written before the playbook is enabled on real devices. |

## Architecture

```mermaid
flowchart LR
  DET[Propane detector] -- interlock wire --> VLV[Gas shutoff valve]
  DET -- Zigbee/Z-Wave --> HA[Home Assistant]
  HA -- local automation: close --> VLV
  HA -- MQTT --> NATS[(NATS JetStream IOT_EVENTS)]
  NATS --> SUB[noetl subscribe propane_safety]
  SUB --> PB[propane_leak_response.yaml]
  PB -- verify / no-open guard --> HA
  PB --> PG[(Postgres iot.safety_incident)]
  PB --> EHDB[(EHDB event log)]
  PB --> NOTIFY[SMS / push / siren]
  PB --> WIN[Window actuators via 007]
```

## Project Structure

### Documentation (this feature)

```text
specs/005-propane-leak-safety/
├── spec.md
├── plan.md
├── research.md          # TODO: detector/valve models, supplier test policy
├── data-model.md        # TODO
├── quickstart.md        # TODO
└── tasks.md
```

### Source Code (repository root)

```text
playbooks/safety/propane_leak_response.yaml
playbooks/ingest/device_event_ingest.yaml
subscriptions/propane_safety.yaml   # to add (T007); sibling of leak_safety.yaml (water)
config/devices.example.yaml
config/credentials.example.md
db/schema.sql
tests/
├── acceptance/005-propane-leak-safety.md
├── fixtures/events/propane_ppm_high.json
├── fixtures/events/sensor_heartbeat_missing.json
├── integration/          # NATS + HA test instance
└── drills/               # failure drill scripts and runbooks
```

**Structure Decision**: There is no application code. The feature consists of playbooks, subscriptions, the SQL schema and test assets at the repo root, following the repo layout in README.md.

## Complexity Tracking

No violations.
