# Implementation Plan: Water Leak Safety

**Branch**: `006-water-leak-safety` | **Date**: 2026-12-09 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `/specs/006-water-leak-safety/spec.md`

## Summary

Leak sensors close the main water valve through an HA-local automation, independently of NoETL. NoETL subscribes to `iot.events.leak.*` on `IOT_EVENTS` (`subscriptions/leak_safety.yaml`) and runs `playbooks/safety/water_leak_response.yaml`. The playbook confirms the valve state, opens or correlates the `safety_incident`, notifies staff and enforces ack-before-reopen. Freeze protection uses temperature readings plus the HVAC floor from 002. Sensor health comes from `playbooks/inventory/device_health_sweep.yaml`.

## Technical Context

**Language/Version**: NoETL playbook DSL `noetl.io/v2`. Python 3.11 for inline steps and tests.

**Primary Dependencies**: Home Assistant, Zigbee2MQTT, NATS JetStream with the MQTT gateway, `noetl subscribe`, a motorized valve (DRAFT: Moen Flo / Zooz / Dome), and a weather API (DRAFT).

**Storage**: Postgres `iot.safety_incident`, `iot.reading`, `iot.event`, plus EHDB.

**Testing**: `tests/check_repo.py`, `noetl run --runtime local --set ...` with fixtures, integration on a NATS + HA test instance, and drills.

**Target Platform**: On-prem edge box on a UPS.

**Project Type**: Automation playbooks plus config.

**Performance Goals**: Local valve close ≤ 10 s. Incident ≤ 5 s after NATS. Alert ≤ 30 s.

**Constraints**: Must work offline. Reopen only after a human ack. Heartbeat loss must not close the valve.

**Scale/Scope**: About 15–25 leak sensors, 1 main valve, 4–8 freeze sensors.

## Constitution Check

| Principle | Status | Note |
|-----------|--------|------|
| I Safety-First | Pass | The HA-local close is the primary path, and reopening requires a human ack. |
| II Local-First | Pass | Everything runs on the edge box. The weather API is optional. |
| III Guest Privacy | Pass | Only room and zone ids are used, with no guest data. |
| IV Least Privilege & Secrets | Pass | Aliases `ha_token`, `pg_iot`, `nats_iot` and `notify_sms` resolve via `gsm://`. |
| V Observable Everything | Pass | Detection, close, confirm, ack and reopen are each written to EHDB with a correlation id. |
| VI NoETL Playbooks | Pass | Response, freeze and health logic live in playbooks. |
| VII Test-First | Pass | TC-006-* and the drills come before enablement. |

## Sequence

```mermaid
sequenceDiagram
  participant S as Leak sensor
  participant HA as Home Assistant
  participant V as Main valve
  participant N as NATS IOT_EVENTS
  participant P as water_leak_response
  participant DB as Postgres/EHDB
  participant O as Owner/Staff
  S->>HA: water_leak=true
  HA->>V: close (local automation)
  HA->>N: iot.events.leak.DEVICE_ID
  N->>P: noetl subscribe dispatch
  P->>DB: open safety_incident (correlation_id)
  P->>HA: GET valve state
  alt closed within 60 s
    P->>O: alert room/zone + runbook link
  else not closed
    P->>O: VALVE STUCK - close manual shutoff
  end
  O->>P: ack + reopen request
  P->>HA: open valve (only if acked & dry)
  P->>DB: audit reopen
```

## Project Structure

### Documentation (this feature)

```text
specs/006-water-leak-safety/
├── spec.md
├── plan.md
├── research.md          # TODO: valve model, well/pressure tank, freeze thresholds
├── data-model.md        # TODO
├── quickstart.md        # TODO
└── tasks.md
```

### Source Code (repository root)

```text
playbooks/safety/water_leak_response.yaml
playbooks/inventory/device_health_sweep.yaml
playbooks/hvac/apply_room_preferences.yaml   # freeze heat floor hook (002)
subscriptions/leak_safety.yaml
db/schema.sql
tests/
├── acceptance/006-water-leak-safety.md
├── fixtures/events/water_leak_detected.json
├── fixtures/events/sensor_heartbeat_missing.json
├── integration/
└── drills/
```

**Structure Decision**: The single repo root uses playbooks/, subscriptions/, db/ and tests/. There is no service code.

## Complexity Tracking

No violations.
