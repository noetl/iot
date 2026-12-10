# Acceptance Tests: 002-mrcool-hvac

**Spec**: [specs/002-mrcool-hvac/spec.md](../../specs/002-mrcool-hvac/spec.md)

| ID | Spec ref | Preconditions | Simulated input | Expected result | Safety-critical |
|----|----------|---------------|-----------------|-----------------|-----------------|
| TC-002-01 | US1-AS1, FR-001, FR-002 | Unit registered in room-1 | `tests/fixtures/events/hvac_telemetry.json` | Reading rows + current state upserted for room-1 | No |
| TC-002-02 | US1-AS2 | Unit online | No telemetry for 15 min, health sweep | Unit offline, staff notified | No |
| TC-002-03 | US2-AS1, FR-003, FR-007 | Unit online, mocked HA | `--set room_id=room-1 --set setpoint_c=21 --set mode=heat` | HA `climate.set_temperature` called; confirmation via telemetry; audit row with correlation id | No |
| TC-002-04 | US2-AS2, FR-004 | Bounds 16–26 °C | `--set setpoint_c=30` | Command sent with 26 °C; clamp logged | No |
| TC-002-05 | US2-AS3, FR-005 | Mocked HA accepts but no telemetry follows | Command + 2 min no confirmation | One retry, then staff alert | No |
| TC-002-06 | US3-AS1, FR-006 | room-2 vacant | hvac telemetry with `room_temp_c: 4` | Heat at eco minimum, freeze alert | Yes |
| TC-002-07 | US3-AS2, FR-006 | Stay checked out | Checkout reset event | Unit at eco setpoint | No |
| TC-002-08 | Edge: cloud down | Cloud path unreachable | Command with vendor API mocked offline | Local path used or staff alerted; no silent failure | No |
