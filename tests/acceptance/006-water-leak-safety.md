# Acceptance Tests: 006-water-leak-safety

**Spec**: [specs/006-water-leak-safety/spec.md](../../specs/006-water-leak-safety/spec.md)

| ID | Spec ref | Preconditions | Simulated input | Expected result | Safety-critical |
|----|----------|---------------|-----------------|-----------------|-----------------|
| TC-006-01 | US1-1, FR-001, FR-002 | Main valve open | `fixtures/events/water_leak_detected.json` | Valve close ≤ 10 s (HA-local); critical water incident with room/zone | Yes |
| TC-006-02 | US1-2, FR-001 | NATS or NoETL stopped | same | Valve closes locally; incident backfilled on recovery | Yes |
| TC-006-03 | US1-3, FR-003 | Simulated valve stuck | same + `--set valve_state=open` | "VALVE STUCK — close manual main shutoff" after 60 s | Yes |
| TC-006-04 | US2-1, FR-004 | Notify sink mocked | same | Alert ≤ 30 s with room, sensor, runbook link | Yes |
| TC-006-05 | US2-2, FR-005 | Incident not acked | reopen request | Refused and logged | Yes |
| TC-006-06 | US2-3, FR-005, FR-008 | Incident acked, all sensors dry | reopen request | Valve opens; actor/time in EHDB | Yes |
| TC-006-07 | US3-1, FR-006 | Pipe-zone sensor | temp readings ≤ 38 °F for 15 min | Heat floor ≥ 50 °F applied via 002; staff alert | Yes |
| TC-006-08 | US3-2 | No active stays, forecast ≤ 20 °F | forecast fixture | Staff prompted to approve pre-emptive close | No |
| TC-006-09 | US4-1, FR-007 | Sensor silent > 2× interval | `fixtures/events/sensor_heartbeat_missing.json` | Warning alert with sensor/room; valve NOT closed | Yes |
| TC-006-10 | US4-2 | Battery 15% | heartbeat with `battery: 15` | Maintenance task created | No |
| TC-006-11 | Drill: internet down | WAN disconnected | `water_leak_detected.json` | Local close; notifications queued and retried | Yes |
| TC-006-12 | Drill: false positive | Sensor wetted during cleaning | leak event | Valve closes; staff mark `false_positive`; reopen after ack | No |
| TC-006-13 | Drill: power loss | Mains cut, UPS on | leak during outage | Valve per hardware/battery; incident logged | Yes |
| TC-006-14 | Edge: multi-sensor | Two sensors wet within 60 s | two leak events | Single incident, both sensors correlated | No |
| TC-006-15 | FR-009 | Vacant scheduled window | valve exercise job | Valve closes and reopens; exercise date updated | No |
