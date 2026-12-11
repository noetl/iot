# Test Strategy

Constitution VII (Test-First): acceptance scenarios → test cases here **before** implementation. Safety failure
drills are mandatory for safety-critical features (003, 005, 006, 007).

## Levels

| Level | What | How | Where |
|-------|------|-----|-------|
| L0 Schema / lint | YAML validity, playbook/subscription shape, `next` targets, spec sections, secret & real-data scan | `python3 tests/check_repo.py` (CI on every PR) | `tests/check_repo.py` |
| L0+ Unit (pure Python) | Decision logic behind playbooks (spec 001: inventory validation, topology, health, SQL generation) and in-process execution of playbook `python` steps — no NoETL, DB or network | `python3 -m unittest discover -s tests -p 'test_*.py'` (stdlib `unittest` + PyYAML; no pytest) | `tests/unit/` |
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
`water_leak_detected`, `propane_ppm_high`, `sensor_heartbeat_missing`, `sensor_heartbeat_ok`, `sensor_battery_low`,
`coordinator_heartbeat_missing`, `cloud_unreachable`, `motion_detected`, `hvac_telemetry`, `checkin_request`,
`window_contact_open`, `energy_reading`.

`tests/fixtures/inventory/` — spec 001 inventories: `valid_minimal`, `invalid_*` (missing room, literal secret,
duplicate id, duplicate MAC, real network data, camera in guest room) and `violation_*` (segmentation). Fixtures that
need "real-looking" IPs/MACs contain `@@REAL_LOOKING_*@@` tokens which `tests/unit/_support.py` replaces at runtime
with values assembled in code — so `tests/check_repo.py` never finds a real-looking value in git.

## Running locally

```bash
python3 tests/check_repo.py                               # L0, must print OK (also validates the example inventory)
python3 -m unittest discover -s tests -p 'test_*.py'      # L0+ unit tests
python3 -m iot.inventory validate config/devices.example.yaml
```

## Rules

- Never use real devices, real IPs or guest data in tests. Real-device tests happen only on site with the owner.
- Every safety-critical TC must have a recorded run (date, result, correlation id) before the feature is enabled.
