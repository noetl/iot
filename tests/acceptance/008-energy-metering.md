# Acceptance Tests: 008-energy-metering

**Spec**: [specs/008-energy-metering/spec.md](../../specs/008-energy-metering/spec.md)

| ID | Spec ref | Preconditions | Simulated input | Expected result | Safety-critical |
|----|----------|---------------|-----------------|-----------------|-----------------|
| TC-008-01 | US1-AS1, FR-001, FR-002 | Circuit mapped to room | `fixtures/events/energy_reading.json` | Reading stored in `iot.reading`; visible in dashboard ≤ 60 s | No |
| TC-008-02 | US1-AS2, FR-005 | WAN down | Stream of readings | Stored locally, no gaps | No |
| TC-008-03 | US2-AS1, FR-003 | Completed stay + day of readings | Daily rollup run | kWh + cost per stay, no PII | No |
| TC-008-04 | US2-AS2 | Vacant period | Daily rollup run | Vacant baseload reported separately | No |
| TC-008-05 | US3-AS1, FR-004 | Well pump circuit | Continuous draw 2 h | Possible-leak alert linked to 006 | No |
| TC-008-06 | US3-AS2, FR-004 | 30-day baseline present | Reading 3× baseline for 15 min | Anomaly alert via 010 | No |
| TC-008-07 | Edge: monitor offline | — | Heartbeat missing | Gap marked, health alert, no zero readings | No |
