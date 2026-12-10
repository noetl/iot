# Feature Specification: Guest Self-Registration

**Feature Branch**: `011-guest-self-registration`

**Created**: 2026-12-09

**Status**: Draft

**Input**: User description: "To allow self registration for guests in the room and help them to feel comfortable in the ranch"

## User Scenarios & Testing *(mandatory)*

### User Story 1 - QR / tablet check-in (Priority: P1)

A guest with a reservation scans a QR code (or uses the lobby tablet), confirms the reservation with a booking reference, accepts house rules and privacy notice, and is checked in without staff present.

**Why this priority**: Enables unattended arrivals, the core value of self-registration.

**Independent Test**: Call the exposed `iot/guest/self_checkin` playbook (via `noetl serve` MCP) with `tests/fixtures/events/checkin_request.json`; verify a `guest_stay` row in state `checked_in`.

**Acceptance Scenarios**:

1. **Given** a valid reservation for today, **When** the guest submits booking reference + consent + house-rules acknowledgment, **Then** the stay becomes `checked_in` and a confirmation is shown.
2. **Given** an unknown or expired booking reference, **When** the guest submits, **Then** check-in is refused with a "contact staff" message and staff are notified; no data is stored beyond the attempt log.
3. **Given** the guest declines the privacy/consent notice, **When** they submit, **Then** check-in is not completed and staff are notified for manual check-in.

---

### User Story 2 - Time-boxed door code issued at check-in (Priority: P1)

On successful check-in the guest receives a room/entry code valid only from check-in time to checkout time (via 003).

**Why this priority**: Without access, self check-in delivers nothing.

**Independent Test**: Complete TC-011-01 then verify an `access_code` row (hashed) with validity window and a lock provisioning request.

**Acceptance Scenarios**:

1. **Given** a successful check-in, **When** the code is issued, **Then** it is valid only between check-in and checkout + grace, stored hashed, and shown once to the guest.
2. **Given** the lock is offline when the code is provisioned, **When** provisioning fails, **Then** staff are alerted and the guest is shown a fallback (lockbox / call staff) instruction.

---

### User Story 3 - Room preferences capture (Priority: P2)

During check-in the guest may optionally set temperature, quiet hours and welcome-lighting preferences that feed comfort automations (012, 002).

**Why this priority**: Comfort differentiator, but optional.

**Independent Test**: Submit check-in with `preferences.setpoint_c: 21`; verify `iot.preference` row linked to the stay and `apply_room_preferences` invoked.

**Acceptance Scenarios**:

1. **Given** check-in with preferences, **When** submitted, **Then** preferences are stored against the stay and applied to the room.
2. **Given** check-in without preferences, **When** submitted, **Then** room defaults are used.

---

### Edge Cases

- Early arrival before room ready: check-in accepted but code validity starts at room-ready time [NEEDS CLARIFICATION: owner policy].
- Internet down: check-in works against locally cached reservations (sync from booking system when online).
- Duplicate submissions (double tap): idempotent by booking reference.
- Multiple guests per stay: one primary contact only; no per-person PII.
- ID verification: whether government ID check is required [NEEDS CLARIFICATION: legal/insurance requirement]; if required, no ID images stored in this system.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: System MUST let a guest start check-in via room/lobby QR code or a lobby tablet.
- **FR-002**: System MUST verify the stay against a reservation (booking reference + check-in date) [NEEDS CLARIFICATION: booking source — channel manager / PMS API or manual entry].
- **FR-003**: System MUST require explicit consent to the privacy notice and acknowledgment of house rules (quiet hours, no smoking, propane/fire safety) before completing.
- **FR-004**: System MUST store minimal PII: first name or alias, contact channel for codes, stay dates, room; nothing else.
- **FR-005**: System MUST purge guest PII N days after checkout [NEEDS CLARIFICATION: N; proposed 30].
- **FR-006**: System MUST issue a time-boxed access code via 003, store it hashed only, and display it once.
- **FR-007**: System MUST optionally capture room preferences and trigger comfort automations.
- **FR-008**: System MUST notify staff on failed, declined or fallback check-ins.
- **FR-009**: System MUST log every check-in step to EHDB with a correlation id (no raw codes or PII in logs).
- **FR-010**: Check-in MUST be exposed as an authenticated playbook via `noetl serve` (`metadata.expose`) behind the NoETL gateway; rate-limited.

### Key Entities

- **Guest Stay**: Reservation reference, room, check-in/checkout window, status, minimal contact; purged after retention.
- **Consent Record**: Notice version accepted, timestamp, stay id.
- **Access Code**: Hashed code, lock(s), validity window, status.
- **Preference**: Stay-linked comfort settings.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: A guest completes check-in in under 3 minutes.
- **SC-002**: 90% of arrivals check in without staff intervention.
- **SC-003**: 100% of guest PII purged within the retention window after checkout (verified by scheduled audit).
- **SC-004**: Zero plaintext access codes in database, logs or event stream.

## Assumptions

- Reservations come from an external booking system; integration is DRAFT.
- Lobby tablet runs a kiosk web app against the NoETL gateway.
- Locks and code provisioning are specified in 003.
- Guest-facing text available in English first; other languages later.
