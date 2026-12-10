# Acceptance Tests: 007-window-control

**Spec**: [specs/007-window-control/spec.md](../../specs/007-window-control/spec.md)

| ID | Spec ref | Preconditions | Simulated input | Expected result | Safety-critical |
|----|----------|---------------|-----------------|-----------------|-----------------|
| TC-007-01 | US1-AS1, FR-001 | Window closed | `fixtures/events/window_contact_open.json` | State open within 5 s; logged | No |
| TC-007-02 | US1-AS2, FR-004 | Heating active | Window open > 10 min | HVAC paused; guest notified | No |
| TC-007-03 | US2-AS1, FR-002 | Actuated window open | Rain=true event | Window closes; audited | Yes |
| TC-007-04 | US2-AS2, FR-002 | Gust above threshold | Open command | Refused with reason; no actuation | Yes |
| TC-007-05 | US2-AS3 | Propane alarm active (005) | `fixtures/events/propane_ppm_high.json` | Policy-enabled windows open; no auto-close until staff ack | Yes |
| TC-007-06 | US2-AS4 | Smoke alarm active | Smoke event | Actuated windows close unless manual override | Yes |
| TC-007-07 | US3-AS1, FR-003 | Actuator closing | Obstruction / over-current event | Stop + slight reverse; staff alert; no retry for 10 min | Yes |
| TC-007-08 | US3-AS2, FR-005 | Guest opened manually < 30 min ago | Non-safety close request | Guest asked first; no close without consent | Yes |
| TC-007-09 | Edge: sensor offline | Contact sensor offline | Heartbeat missing | State unknown; no blind actuation | Yes |
| TC-007-10 | Edge: conflict | Guest open request | Rain interlock active | Interlock wins; guest informed | Yes |
