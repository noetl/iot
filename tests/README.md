# Test Strategy

Constitution VII (Test-First): acceptance scenarios → test cases here **before** implementation. Safety failure
drills are mandatory for safety-critical features (003, 005, 006, 007).

## Levels

| Level | What | How | Where |
|-------|------|-----|-------|
| L0 Schema / lint | YAML validity, playbook/subscription shape, `next` targets, spec sections, secret & real-data scan | `python3 tests/check_repo.py` (CI on every PR) | `tests/check_repo.py` |
| L1 Playbook unit | Each playbook against simulated device events, Postgres test DB, HA mocked | `noetl run playbooks/safety/water_leak_response.yaml --runtime local --set ha_url=http://127.0.0.1:18123 --set payload='{"water_leak": true}'` | `tests/fixtures/events/*.json`, `tests/unit/` (DRAFT) |
| L2 Integration | Fixture published to NATS (`IOT_EVENTS`) → `noetl subscribe` → playbook → HA **test instance** + Postgres; assert DB rows, EHDB events, HA service calls | `nats pub iot.events.leak.leak_kitchen_01 "$(cat tests/fixtures/events/water_leak_detected.json)"` | `tests/integration/` (DRAFT) |
| L3 Acceptance | One table per spec; each TC maps to a spec scenario (USn-ASm) and FR | Manual + scripted on the edge box staging stack | `tests/acceptance/NNN-*.md` |
| L4 Safety drills | Fault injection on staging (and periodically on site, owner present) | Runbook-driven; results logged as incidents with `drill=true` | `tests/drills/` (DRAFT), wiki Safety-Runbook |

## Safety failure drills (required for 005/006, recommended for 003/007)

| Drill | Injection | Expected |
|-------|-----------|----------|
| Sensor offline | Stop sensor heartbeat (`sensor_heartbeat_missing.json`) | Health alert within the safety threshold (15 min); device marked degraded |
| Internet down | Block WAN on edge box | HA-local shutoff still closes valve; notifications queue and flush on recovery; locks keep working |
| NATS down | Stop NATS | HA-local automations still act; NoETL catches up from JetStream on restart, no lost events |
| False positive | Leak event then cleared within seconds | Valve still closes (fail-safe); incident shows "false positive" after human review; no auto re-open |
| Valve stuck | Mock valve stays `open` | Incident status `valve_unverified`; escalation to owner; guidance to close manual valve |
| Power loss | Cut edge box power (UPS test) | Valves fail closed/stay closed; system recovers; event gap recorded |

## Fixtures

`tests/fixtures/events/` — placeholder device ids only (see `config/devices.example.yaml`):
`water_leak_detected`, `propane_ppm_high`, `sensor_heartbeat_missing`, `motion_detected`, `hvac_telemetry`,
`checkin_request`, `window_contact_open`, `energy_reading`.

## Rules

- Never use real devices, real IPs or guest data in tests. Real-device tests happen only on site with the owner.
- Every safety-critical TC must have a recorded run (date, result, correlation id) before the feature is enabled.
