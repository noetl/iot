# Acceptance Tests: 010-observability-alerting

**Spec**: [specs/010-observability-alerting/spec.md](../../specs/010-observability-alerting/spec.md)

| ID | Spec ref | Preconditions | Simulated input | Expected result | Safety-critical |
|----|----------|---------------|-----------------|-----------------|-----------------|
| TC-010-01 | US1-AS1, FR-001, FR-002 | `<LEAK_SENSOR_KITCHEN_ID>` interval 15 min | `sensor_heartbeat_missing.json`; run `device_health_sweep` | Device `offline`; `high` alert to on-call staff | Yes |
| TC-010-02 | US1-AS2 | Non-safety motion sensor | Missing heartbeats; sweep | Device `stale`; digest only, no push | No |
| TC-010-03 | US1-AS3 | Any battery device | Heartbeat with `battery: 15` | Low-battery maintenance task created | No |
| TC-010-04 | US2-AS1, FR-004 | On-call = staff A, escalation 5 min | Critical alert, no ack | A notified; owner notified after 5 min | Yes |
| TC-010-05 | US2-AS2, FR-003 | Dedup key configured | Same condition 10× in 10 min | One alert, updated count; ≤ 1 notification | No |
| TC-010-06 | US2-AS3, FR-005 | Open alert | Ack action | Ack user, time and correlation id in EHDB | No |
| TC-010-07 | US3-AS1, FR-006 | Empty DB | Replay of 1,000 mixed fixtures | Each event has a DB row + EHDB entry with matching correlation id | No |
| TC-010-08 | US3-AS2 | Consumer paused | Lag > 60 s | `warning` alert raised | No |
| TC-010-09 | US4-AS1, FR-007 | Integration env | Stop NATS for 2 min | HA watchdog local alert fires; SMS if uplink up | Yes |
| TC-010-10 | US4-AS2 | Uplink down (simulated) | Critical alert | Local panel/siren alert; cloud notification queued | Yes |
