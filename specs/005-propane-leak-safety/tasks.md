---

description: "Task list for 005-propane-leak-safety"
---

# Tasks: Propane Leak Safety

**Input**: Design documents from `/specs/005-propane-leak-safety/`

**Prerequisites**: plan.md, spec.md

**Tests**: Required by Constitution VII. Test tasks come first in every story and MUST fail before implementation.

**Organization**: Tasks are grouped by user story.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies)
- **[Story]**: US1–US4 from spec.md

## Path Conventions

Single repo root: `playbooks/`, `subscriptions/`, `config/`, `db/`, `tests/`.

## Phase 1: Setup (Shared Infrastructure)

- [ ] T001 Register the credential aliases `ha_token`, `pg_iot`, `nats_iot` and `notify_sms` in config/credentials.example.md (gsm:// only)
- [ ] T002 [P] Add propane detectors and the gas valve placeholders (`<PROPANE_DET_KITCHEN_ID>`, `<GAS_VALVE_MAIN_ID>`) to config/devices.example.yaml
- [ ] T003 [P] Ensure tests/check_repo.py lints playbooks/safety/ and subscriptions/{leak,propane}_safety.yaml

---

## Phase 2: Foundational (Blocking Prerequisites)

- [ ] T004 Confirm `iot.safety_incident`, `iot.event` and the `device.tags` (`ignition_risk`) columns in db/schema.sql
- [ ] T005 Document and export the HA-local automation "propane alarm → close gas valve" to config/ha/propane_close.yaml (DRAFT); it must not depend on NoETL
- [ ] T006 [P] Verify the hardware interlock wiring between the detector and the valve (installer checklist on the [Safety Runbook wiki page](https://github.com/noetl/iot/wiki/Safety-Runbook))
- [ ] T007 Add subscriptions/propane_safety.yaml (sibling of the water-only subscriptions/leak_safety.yaml) filtering `iot.events.propane.>` to playbooks/safety/propane_leak_response.yaml

**Checkpoint**: The local shutoff path works without NoETL. The NoETL path can now be built.

---

## Phase 3: User Story 1 - Detect leak and shut off gas (Priority: P1) 🎯 MVP

**Goal**: Close the valve on alarm, open an incident and detect a stuck valve.

**Independent Test**: Use tests/fixtures/events/propane_ppm_high.json against a simulated valve.

### Tests for User Story 1 ⚠️

- [ ] T008 [P] [US1] Write TC-005-01..03 in tests/acceptance/005-propane-leak-safety.md
- [ ] T009 [P] [US1] Local playbook test: `noetl run playbooks/safety/propane_leak_response.yaml --runtime local --set severity=critical --set valve_state=closed`, in tests/integration/test_propane_response_local.sh
- [ ] T010 [P] [US1] Valve-stuck test (`--set valve_state=open`) asserting the escalation, in tests/integration/test_propane_valve_stuck.sh
- [ ] T011 [P] [US1] Drills NoETL down / NATS down / internet down: the valve still closes through HA-local, in tests/drills/propane_offline_drill.md

### Implementation for User Story 1

- [ ] T012 [US1] Implement the open-incident, verify-valve and stuck-escalation steps in playbooks/safety/propane_leak_response.yaml
- [ ] T013 [US1] Write the EHDB event and the `safety_incident` row with the correlation id
- [ ] T014 [US1] Backfill incidents for events that arrived while NoETL was down (replay from the JetStream consumer)

**Checkpoint**: US1 is independently testable.

---

## Phase 4: User Story 2 - Alert, evacuate and escalate (Priority: P1)

### Tests for User Story 2 ⚠️

- [ ] T015 [P] [US2] TC-005-04..06: the message starts with "EVACUATE — call 911 and propane supplier from outside", in tests/integration/test_propane_notify.sh
- [ ] T016 [P] [US2] Re-escalation test for an unacknowledged incident (5 min, with a mocked clock)

### Implementation for User Story 2

- [ ] T017 [US2] Add the notify steps (`http` to the `notify_sms` provider, DRAFT) plus the push and siren calls through HA
- [ ] T018 [US2] Add the ack-timeout re-escalation to the backup contacts
- [ ] T019 [US2] Add the tablet evacuation guidance event (no PII) for 011/012 consumers

---

## Phase 5: User Story 3 - Ventilation and ignition-source control (Priority: P2)

### Tests for User Story 3 ⚠️

- [ ] T020 [P] [US3] TC-005-07..08: windows open in the zone, and `ignition_risk` devices receive no commands

### Implementation for User Story 3

- [ ] T021 [US3] Add the ventilation step that calls the window actuator commands (`iot.cmd.contact.<device_id>`, see 007)
- [ ] T022 [US3] Add an ignition-risk guard that filters out commands to tagged devices in the zone

---

## Phase 6: User Story 4 - Human acknowledgement and manual reset (Priority: P2)

### Tests for User Story 4 ⚠️

- [ ] T023 [P] [US4] TC-005-09: any automatic "open gas valve" request is refused and logged
- [ ] T024 [P] [US4] TC-005-10: ack + manual reset closes the incident with an audit entry

### Implementation for User Story 4

- [ ] T025 [US4] Add a no-open guard: tests/check_repo.py fails on any playbook that sends an open command to a gas valve entity (DRAFT rule)
- [ ] T026 [US4] Add the ack/reset flow (dashboard action in 014 → playbook) that records the actor, time and note

---

## Phase 7: Polish & Cross-Cutting Concerns

- [ ] T027 [P] Run the full drill set (sensor offline, internet down, NATS down, false positive, valve stuck, power loss) and record the results in tests/drills/
- [ ] T028 [P] Update the [Safety Runbook wiki page](https://github.com/noetl/iot/wiki/Safety-Runbook) with the propane steps (evacuate, call 911 / propane supplier first)
- [ ] T029 Owner review and sign-off (Constitution I: safety change)

---

## Dependencies & Execution Order

### Phase Dependencies

- Setup → Foundational (the HA-local path is mandatory first) → US1 → US2 → US3/US4 → Polish.

### User Story Dependencies

- US1: depends only on Foundational.
- US2: uses the incident from US1.
- US3: depends on 007 window commands. It can be stubbed.
- US4: depends on US1. Its dashboard part depends on 014.

### Within Each User Story

- Tests are written and failing → playbook steps → drills pass.

### Parallel Opportunities

- The tasks marked [P] within a phase. US3 and US4 can proceed in parallel after US2.

## Implementation Strategy

### MVP First

Phases 1–3 deliver the hardware/HA-local close plus the NoETL incident and stuck-valve escalation. Stop and validate them with drills before adding alerts.

### Incremental Delivery

US1 → US2 (alerts) → US3 (ventilation) → US4 (reset governance). Each step is gated by the drills.

## Notes

- Never enable on real devices before T027 and T029.
- Commit per task; each PR links an issue and this spec.
