# Acceptance Tests: 003-smart-locks-guest-access

**Spec**: [specs/003-smart-locks-guest-access/spec.md](../../specs/003-smart-locks-guest-access/spec.md)

| ID | Spec ref | Preconditions | Simulated input | Expected result | Safety-critical |
|----|----------|---------------|-----------------|-----------------|-----------------|
| TC-003-01 | US1-AS1, FR-001, FR-002 | Simulated lock online; stay for `<ROOM_ID>` | Reservation confirmed event | `<GUEST_CODE>` scheduled on room + front lock for stay window; only hash in `iot.access_code` | Yes |
| TC-003-02 | US1-AS2, FR-003 | Active guest code | Clock advanced past checkout + grace | Code removed from locks; revoke audited | Yes |
| TC-003-03 | US1-AS3, FR-003 | Active guest code | Staff "stay ended" early | Code revoked within 1 min | Yes |
| TC-003-04 | US2-AS1, FR-004 | Ingest subscription running | `iot.events.lock.<LOCK_ROOM_ID>` unlock event | Event row with correlation id, method, result, stay id (no name) | No |
| TC-003-05 | US2-AS2, FR-005 | — | 5 failed keypad events within 5 min | Brute-force alert to staff | Yes |
| TC-003-06 | US3-AS1, FR-006 | WAN down (simulated) | Valid code entered on lock | Lock opens; event queued then synced on reconnect | Yes |
| TC-003-07 | US3-AS2, FR-005 | — | Lock battery-low event | Maintenance alert to staff | Yes |
| TC-003-08 | US3-AS3, FR-008 | Guest locked out | Staff issues one-time override | One-time code works once, then expires; audited | Yes |
| TC-003-09 | US3-AS4 | Any software state (edge down) | Inside handle operated (manual drill) | Door opens mechanically | Yes |
| TC-003-10 | US4-AS1 | Housekeeping code 10:00-15:00 | Code used at 18:00 | Denied and logged | No |
| TC-003-11 | Edge: lock offline | Lock offline at issuance | Reservation confirmed 3 h before check-in | Retries; staff alert 2 h before check-in | Yes |
| TC-003-12 | FR-002 | Any run | Grep logs/events for plaintext code | No plaintext code found | Yes |
