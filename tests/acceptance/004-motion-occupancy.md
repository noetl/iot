# Acceptance Tests: 004-motion-occupancy

**Spec**: [specs/004-motion-occupancy/spec.md](../../specs/004-motion-occupancy/spec.md)

| ID | Spec ref | Preconditions | Simulated input | Expected result | Safety-critical |
|----|----------|---------------|-----------------|-----------------|-----------------|
| TC-004-01 | US1-AS1, FR-001 | Room vacant | `fixtures/events/motion_detected.json` | Room occupied within 5 s; logged with correlation id | No |
| TC-004-02 | US1-AS2, FR-002 | Room occupied | No motion for 30 min (clock advance) | Room vacant | No |
| TC-004-03 | US1-AS3 | Room occupied | mmWave presence=true, PIR idle | Room stays occupied | No |
| TC-004-04 | US2-AS1 | Stay room occupied | Vacancy for 30 min | `apply_room_preferences` called with eco profile; audited | No |
| TC-004-05 | US2-AS2 | Room in eco | Motion event | Guest setpoint restored within 1 min | No |
| TC-004-06 | US3-AS1, FR-005 | No active stay; armed | Motion event at 02:00 | Intrusion alert to staff (zone, time, no imagery) | No |
| TC-004-07 | US3-AS2 | Active stay | Motion event | No intrusion alert | No |
| TC-004-08 | Edge, FR-003 | Room occupied | `fixtures/events/sensor_heartbeat_missing.json` | State "unknown"; no setback, no intrusion alert | No |
