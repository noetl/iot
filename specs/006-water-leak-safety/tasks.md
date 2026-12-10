---

description: "Task list for 006-water-leak-safety"
---

# Tasks: Water Leak Safety

**Input**: Design documents from `/specs/006-water-leak-safety/`

**Prerequisites**: plan.md, spec.md

**Tests**: Required by Constitution VII. Test tasks come first in every story and MUST fail before implementation.

**Organization**: Tasks are grouped by user story.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies)
- **[Story]**: US1–US4 from spec.md

## Path Conventions

Single repo root: `playbooks/`, `subscriptions/`, `config/`, `db/`, `tests/`.

## Phase 1: Setup (Shared Infrastructure)

- [ ] T001 Add the leak sensors, freeze sensors and main valve placeholders (`<LEAK_SENSOR_BATH1_ID>`, `<WATER_VALVE_MAIN_ID>`) to config/devices.example.yaml
- [ ] T002 [P] Confirm the aliases `ha_token`, `pg_iot`, `nats_iot` and `notify_sms` in config/credentials.example.md
- [ ] T003 [P] Ensure tests/check_repo.py covers playbooks/safety/water_leak_response.yaml and subscriptions/leak_safety.yaml

---

## Phase 2: Foundational (Blocking Prerequisites)

- [ ] T004 Confirm `iot.safety_incident`, `iot.reading` and `iot.event` in db/schema.sql
- [ ] T005 Export the HA-local automation "any leak sensor wet → close main valve" to config/ha/water_close.yaml (DRAFT)
- [ ] T006 Route `iot.events.leak.>` in subscriptions/leak_safety.yaml to the water response

**Checkpoint**: The local shutoff works without NoETL.

---

## Phase 3: User Story 1 - Detect leak and close water main (Priority: P1) 🎯 MVP

### Tests for User Story 1 ⚠️

- [ ] T007 [P] [US1] Write TC-006-01..03 in tests/acceptance/006-water-leak-safety.md
- [ ] T008 [P] [US1] Local test: `noetl run playbooks/safety/water_leak_response.yaml --runtime local --set severity=critical --set valve_entity=<WATER_VALVE_MAIN_ENTITY>`, in tests/integration/test_water_response_local.sh
- [ ] T009 [P] [US1] Integration test: publish tests/fixtures/events/water_leak_detected.json to a test NATS and assert the valve close, in tests/integration/test_water_leak_nats.sh
- [ ] T010 [P] [US1] Drills NATS down / internet down / NoETL down in tests/drills/water_offline_drill.md

### Implementation for User Story 1

- [ ] T011 [US1] Implement the incident, valve-verify and stuck-escalation (60 s) steps in playbooks/safety/water_leak_response.yaml
- [ ] T012 [US1] Write to EHDB and `safety_incident` with the correlation id. Group concurrent sensors into one incident.

**Checkpoint**: US1 works independently.

---

## Phase 4: User Story 2 - Alert staff and restore water (Priority: P1)

### Tests for User Story 2 ⚠️

- [ ] T013 [P] [US2] TC-006-04: the alert contains the room, sensor and runbook link within 30 s
- [ ] T014 [P] [US2] TC-006-05..06: reopen is refused without an ack and allowed with ack + dry sensors

### Implementation for User Story 2

- [ ] T015 [US2] Add the notify steps and the 10 min re-escalation
- [ ] T016 [US2] Add the reopen playbook path, guarded by ack + all-dry checks, with an audit entry

---

## Phase 5: User Story 3 - Freeze protection (Priority: P2)

### Tests for User Story 3 ⚠️

- [ ] T017 [P] [US3] TC-006-07: a temperature ≤ 38 °F held for 15 min raises the heat floor and sends an alert (simulated readings)
- [ ] T018 [P] [US3] TC-006-08: the vacancy + forecast policy prompts for valve-close approval

### Implementation for User Story 3

- [ ] T019 [US3] Add a freeze-policy playbook step (or sub-playbook) that calls playbooks/hvac/apply_room_preferences.yaml with a heat floor
- [ ] T020 [US3] Add the forecast check (DRAFT weather API) with a fallback to local sensors

---

## Phase 6: User Story 4 - Sensor fleet health (Priority: P3)

### Tests for User Story 4 ⚠️

- [ ] T021 [P] [US4] TC-006-09: tests/fixtures/events/sensor_heartbeat_missing.json → warning, no valve close
- [ ] T022 [P] [US4] TC-006-10: low battery → maintenance task

### Implementation for User Story 4

- [ ] T023 [US4] Extend playbooks/inventory/device_health_sweep.yaml with leak-sensor heartbeat and battery rules

---

## Phase 7: Polish & Cross-Cutting Concerns

- [ ] T024 [P] Run all drills (sensor offline, internet down, NATS down, false positive, valve stuck, power loss) and record them in tests/drills/
- [ ] T025 [P] Add the water steps to the [Safety Runbook wiki page](https://github.com/noetl/iot/wiki/Safety-Runbook) (manual shutoff location placeholder)
- [ ] T026 Schedule the quarterly valve exercise (FR-009)
- [ ] T027 Owner review and sign-off (safety change)

---

## Dependencies & Execution Order

### Phase Dependencies

- Setup → Foundational → US1 → US2 → US3/US4 → Polish.

### User Story Dependencies

- US1: Foundational only.
- US2: needs the US1 incident.
- US3: needs 002 HVAC control. It can be stubbed.
- US4: needs the 001 inventory and the health sweep.

### Within Each User Story

- Failing tests → playbook steps → drills.

### Parallel Opportunities

- The [P] tasks. US3 and US4 can run in parallel after US2.

## Implementation Strategy

### MVP First

Phases 1–3: the local close plus the NoETL incident and stuck-valve escalation, validated by drills.

### Incremental Delivery

US2 (alerts and reopen) → US3 (freeze, before the first winter) → US4 (health).

## Notes

- Freeze protection (US3) must be live before the first hard freeze of the season.
- Commit per task. PRs link an issue and this spec, and the owner approves.
