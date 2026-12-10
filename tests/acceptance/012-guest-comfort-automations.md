# Acceptance Tests: 012-guest-comfort-automations

**Spec**: [specs/012-guest-comfort-automations/spec.md](../../specs/012-guest-comfort-automations/spec.md)

| ID | Spec ref | Preconditions | Simulated input | Expected result | Safety-critical |
|----|----------|---------------|-----------------|-----------------|-----------------|
| TC-012-01 | US1-AS1, FR-001, FR-002 | Stay arriving today, pref 21 °C | `checkin_request.json`; clock = check-in − 2 h; run `apply_room_preferences` | HA setpoint 21 °C command for the room's mini-split | No |
| TC-012-02 | US1-AS2 | Check-in complete | `motion_detected.json` for the room | Welcome scene runs exactly once | No |
| TC-012-03 | US1-AS3, FR-003 | Room window open | `window_contact_open.json` + pre-conditioning trigger | No HVAC start; staff notified | Yes |
| TC-012-04 | US2-AS1, FR-005 | Quiet hours 22:00–07:00 | Clock crosses 22:00 | Common-area dim scene; night setpoints applied | No |
| TC-012-05 | US2-AS2, FR-004 | Quiet hours active | `hvac_telemetry.json` with a manual setpoint change | No automated override until the next transition | No |
| TC-012-06 | US3-AS1, FR-006 | Stay checkout 11:00, room vacant | Checkout event | Eco setpoint, lights off, revoke request to 003 | No |
| TC-012-07 | US3-AS2 | Checkout complete | Reset run | Preference purge scheduled per retention | No |
| TC-012-08 | Edge: freeze protection | Winter, outdoor < 0 °C | Eco/off command | Freeze-protection setpoint enforced | Yes |
| TC-012-09 | FR-007 | Guest opted out | Arrival trigger | No comfort actions executed; logged as skipped | No |
