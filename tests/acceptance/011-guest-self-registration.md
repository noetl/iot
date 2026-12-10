# Acceptance Tests: 011-guest-self-registration

**Spec**: [specs/011-guest-self-registration/spec.md](../../specs/011-guest-self-registration/spec.md)

| ID | Spec ref | Preconditions | Simulated input | Expected result | Safety-critical |
|----|----------|---------------|-----------------|-----------------|-----------------|
| TC-011-01 | US1-AS1, FR-001..FR-004 | Reservation for room-1 today in cache | `tests/fixtures/events/checkin_request.json` | `guest_stay` = `checked_in`, consent recorded, confirmation returned | No |
| TC-011-02 | US1-AS2, FR-002, FR-008 | No matching reservation | checkin_request with `booking_ref: <UNKNOWN_REF>` | Refused, staff notified, only attempt event stored | No |
| TC-011-03 | US1-AS3, FR-003 | Valid reservation | checkin_request with `consent: false` | Not checked in, staff notified | No |
| TC-011-04 | US2-AS1, FR-006 | TC-011-01 passed, mocked lock online | Same request | `access_code` row hashed with window check-in → checkout+grace; code returned once; no plaintext in DB/logs | Yes |
| TC-011-05 | US2-AS2, FR-006, FR-008 | Mocked lock offline | Same request | Staff alert, fallback instruction to guest | Yes |
| TC-011-06 | US3-AS1, FR-007 | Valid reservation | checkin_request with `preferences.setpoint_c: 21` | `iot.preference` row; `apply_room_preferences` invoked for room-1 | No |
| TC-011-07 | US3-AS2 | Valid reservation | checkin_request without preferences | Room defaults applied | No |
| TC-011-08 | FR-005, SC-003 | Stay checked out > N days | Purge playbook run | Guest PII fields nulled/deleted; aggregate stay kept | No |
| TC-011-09 | Edge: duplicate submit | Stay already checked in | Same request twice | Idempotent; no second code | No |
| TC-011-10 | Edge: internet down | Reservation cached, WAN down | checkin_request | Check-in succeeds locally | No |
