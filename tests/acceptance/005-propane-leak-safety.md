# Acceptance Tests: 005-propane-leak-safety

**Spec**: [specs/005-propane-leak-safety/spec.md](../../specs/005-propane-leak-safety/spec.md)

| ID | Spec ref | Preconditions | Simulated input | Expected result | Safety-critical |
|----|----------|---------------|-----------------|-----------------|-----------------|
| TC-005-01 | US1-1, FR-001, FR-002 | Valve open, detector healthy | `fixtures/events/propane_ppm_high.json` | Valve close ≤ 5 s (HA-local); critical `safety_incident` opened | Yes |
| TC-005-02 | US1-2, FR-001 | NoETL worker stopped | same | Valve closes via HA-local; incident backfilled after restart | Yes |
| TC-005-03 | US1-3, FR-003 | Simulated valve stuck open | same + `--set valve_state=open` | "VALVE STUCK" escalation ≤ 30 s | Yes |
| TC-005-04 | US2-1, FR-004, FR-005 | Notify sink mocked | same | Owner + staff get ≥2 channels; text starts "EVACUATE — call 911 and propane supplier from outside" | Yes |
| TC-005-05 | US2-2, FR-005 | No ack, mocked clock +5 min | same | Re-escalation to backup contacts | Yes |
| TC-005-06 | US2-3 | Tablets online (simulated) | same | Evacuation guidance + `<ASSEMBLY_POINT>`, no PII | Yes |
| TC-005-07 | US3-1, FR-008 | Zone has window actuators and `ignition_risk` device | same | Window open cmds sent; zero cmds to `ignition_risk` devices | Yes |
| TC-005-08 | US3-2 | Smoke event also active | propane + smoke events | Window behaviour follows 007 fire policy | Yes |
| TC-005-09 | US4-1, FR-006 | Open incident | API/playbook "open gas valve" request | Refused, logged as policy violation | Yes |
| TC-005-10 | US4-2, FR-007 | Incident acked, leak cleared | ack + manual reset record | Incident resolved; actor/time/note in EHDB | Yes |
| TC-005-11 | Drill: sensor offline | Detector heartbeat missing | `fixtures/events/sensor_heartbeat_missing.json` | Warning health alert; valve not closed | Yes |
| TC-005-12 | Drill: internet down | WAN disconnected | `propane_ppm_high.json` | Local close + local siren; SMS queued/retried | Yes |
| TC-005-13 | Drill: NATS down | NATS stopped | `propane_ppm_high.json` via HA | Valve closes; event replayed when NATS returns | Yes |
| TC-005-14 | Drill: false positive | Detector test button | test alarm | Valve closes; staff can tag `suspected_false_positive`; no auto-reopen | Yes |
| TC-005-15 | Drill: power loss | Edge box on UPS, mains cut | alarm during outage | Valve per hardware fail mode; edge box alive on UPS; incident logged | Yes |
| TC-005-16 | FR-009 | Test mode enabled | monthly test event | Alert path exercised, no real shutoff, logged as test | No |
