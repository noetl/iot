# Feature Specification: Smart Locks & Guest Access

**Feature Branch**: `003-smart-locks-guest-access`

**Created**: 2026-12-09

**Status**: Draft

**Input**: User description: "get information from ... WIFI locks ... To allow self registration for guests in the room and help them to feel comfortable in the ranch."

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Time-boxed guest code tied to a reservation (Priority: P1)

When a reservation is confirmed (or a guest completes self check-in, see 011), the system issues a unique door code for the guest's room and the front door, valid only from check-in time to checkout time, and revokes it automatically afterwards.

**Why this priority**: Contactless arrival is the core guest-access value; expired codes left active are a security risk.

**Independent Test**: Create a simulated reservation, run the code-issuance playbook against a simulated lock, verify the code is active only inside the window and revoked at checkout.

**Acceptance Scenarios**:

1. **Given** a confirmed reservation for `<ROOM_ID>` from check-in to checkout, **When** the issuance playbook runs, **Then** a unique `<GUEST_CODE>` is programmed on `<LOCK_ROOM_ID>` and `<LOCK_FRONT_DOOR_ID>` with validity equal to the stay window (plus configurable grace), and only its hash is stored.
2. **Given** an active guest code, **When** checkout time plus grace passes, **Then** the code is removed from all locks and the revocation is recorded in the audit log.
3. **Given** an early checkout or cancellation, **When** staff marks the stay ended, **Then** the code is revoked within 1 minute.

---

### User Story 2 - Access audit trail (Priority: P1)

Owner/staff can see every lock event (unlock by code, keypad failure, manual key, auto-lock, battery low, jammed) per lock and per stay.

**Why this priority**: Required for security incidents, guest disputes and Principle V.

**Independent Test**: Replay simulated `iot.events.lock.<device_id>` events and verify each lands in the event log with correlation id, lock, stay reference (not guest name) and outcome.

**Acceptance Scenarios**:

1. **Given** a lock event from `<LOCK_ROOM_ID>`, **When** it is ingested, **Then** an event row with correlation id, lock id, method, result and linked stay id is stored in EHDB/Postgres.
2. **Given** 5 consecutive failed keypad attempts within 5 minutes, **When** the 5th arrives, **Then** staff is alerted and the event is flagged as possible brute force.

---

### User Story 3 - Lockout fallback and offline operation (Priority: P1)

If the internet, the vendor cloud, the edge box, or the lock battery fails, guests can still get in and out, and staff have a documented fallback.

**Why this priority**: Safety-First and Local-First; a guest must never be locked out in a Mount Shasta winter night or locked in during an emergency.

**Independent Test**: Disconnect WAN (simulated) and verify codes already programmed keep working; verify the runbook fallback (physical key / staff override) is reachable.

**Acceptance Scenarios**:

1. **Given** the internet is down, **When** a guest enters a valid `<GUEST_CODE>`, **Then** the lock opens (code stored on-device) and the event is queued and later synced.
2. **Given** a lock reports battery below threshold, **When** the event is ingested, **Then** staff gets a maintenance alert at least 7 days before expected depletion [NEEDS CLARIFICATION: vendor battery reporting granularity].
3. **Given** a guest is locked out, **When** they call/text the staff number shown at check-in, **Then** staff can issue a one-time code or use the physical key fallback, and the action is audited.
4. **Given** any lock, **When** a guest is inside the room, **Then** the door always opens from the inside by mechanical handle regardless of software state.

---

### User Story 4 - Staff and service codes (Priority: P3)

Housekeeping and contractors receive role-scoped, schedule-limited codes.

**Why this priority**: Operational convenience; lower than guest access.

**Independent Test**: Issue a housekeeping code limited to 10:00-15:00 and verify rejection outside that window in simulation.

**Acceptance Scenarios**:

1. **Given** a housekeeping code scheduled 10:00-15:00, **When** used at 18:00, **Then** access is denied and logged.

### Edge Cases

- Lock offline at code-issuance time → retry with backoff, alert staff if not programmed 2 hours before check-in.
- Reservation dates change → old code revoked, new validity applied, single code per stay.
- Code collision with an existing active code → regenerate.
- Lock jammed / door ajar after auto-lock → alert staff.
- Vendor cloud API changes or rate-limits → local path (HA/Z-Wave/BLE bridge) preferred. DRAFT: vendor choice pending (Wyze / August / Yale / Schlage Encode).
- Fire/propane alarm → locks MUST NOT prevent egress; optional auto-unlock of front door for responders [NEEDS CLARIFICATION: owner policy].

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: System MUST generate a unique code per stay, valid only for the stay window plus configurable grace (default 60 min).
- **FR-002**: System MUST store only a salted hash of each code in `iot.access_code`; plaintext is delivered once to the guest and never logged.
- **FR-003**: System MUST revoke codes automatically at expiry, early checkout or cancellation.
- **FR-004**: System MUST record every lock event and every code issue/revoke with correlation id in the event log (EHDB) and Postgres.
- **FR-005**: System MUST alert staff on repeated failed attempts, low battery, jam, door left unlocked > N minutes, and failed code programming.
- **FR-006**: Programmed codes MUST work with internet and edge box down (stored on the lock).
- **FR-007**: Lock credentials MUST be resolved from `gsm://<GCP_PROJECT>/iot-lock-api` via alias `lock_api`; per-device credentials where the vendor supports it.
- **FR-008**: System MUST provide a staff-issued one-time override code and a documented physical-key fallback.
- **FR-009**: Lock control MUST be driven by NoETL playbooks (issue, revoke, audit) via Home Assistant or vendor API. DRAFT: integration path [NEEDS CLARIFICATION: lock model and local API availability].
- **FR-010**: Remote unlock from the dashboard MUST require authenticated staff role and be audited.

### Key Entities

- **Lock**: device (type lock) with room/door, vendor, connectivity, battery, state.
- **AccessCode**: hashed code, lock(s), role (guest/staff/service), valid_from, valid_to, stay reference, status.
- **GuestStay**: reservation reference, room, window; minimal PII (see 011).
- **LockEvent**: lock, method (code/key/app/auto), result, timestamp, correlation id.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: 100% of stays have a code active at check-in time (measured over a season).
- **SC-002**: 0 codes remain active more than grace period after stay end.
- **SC-003**: 100% of lock events visible in the audit view within 60 s when online.
- **SC-004**: Guest lockout resolved within 15 minutes, 24/7.

## Assumptions

- Locks support keypad codes with schedules stored on-device.
- Mechanical egress from inside is always available (lock hardware requirement).
- Reservations come from the booking system or 011 self check-in [NEEDS CLARIFICATION: booking platform and its API].
- Code delivery channel (SMS/email/tablet) is defined in 011.
