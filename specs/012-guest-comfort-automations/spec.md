# Feature Specification: Guest Comfort Automations

**Feature Branch**: `012-guest-comfort-automations`

**Created**: 2026-12-09

**Status**: Draft

**Input**: User description: "To allow self registration for gusts in the room and help them to feel comfortable in the ranch."

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Welcome scene on arrival (Priority: P1)

When a guest checks in (011) and first enters their room, the room is already at their preferred temperature. A welcome lighting scene turns on.

**Why this priority**: This is the most visible comfort moment and directly reflects the ranch's hospitality.

**Independent Test**: Use `checkin_request.json` with preferences, then `motion_detected.json` for the room, and run `playbooks/hvac/apply_room_preferences.yaml` locally. Verify the HVAC setpoint command and the scene command.

**Acceptance Scenarios**:

1. **Given** a stay with preference 21 °C arriving today, **When** the arrival window starts (default 2 h before check-in), **Then** the room's mini-split is set to 21 °C via HA.
2. **Given** check-in is complete, **When** first motion is detected in the room, **Then** the welcome lighting scene runs once.
3. **Given** a window in the room is open, **When** pre-conditioning starts, **Then** HVAC is not started and staff are notified (interlock with 007).

---

### User Story 2 - Quiet hours and night mode (Priority: P2)

During house quiet hours, common-area lights dim, notifications go to staff silently, and guest-room HVAC holds the guest's night setpoint.

**Why this priority**: Comfort and good-neighbour behaviour. It is lower risk than arrival.

**Independent Test**: Simulate the clock crossing quiet hours start and verify the scene and setpoint commands.

**Acceptance Scenarios**:

1. **Given** quiet hours 22:00–07:00, **When** 22:00 passes, **Then** the common-area dim scene runs and rooms with a night setpoint preference receive it.
2. **Given** a guest manually changes their thermostat during quiet hours, **When** the change is reported, **Then** automation does not override it until the next scheduled transition.

---

### User Story 3 - Checkout reset (Priority: P2)

At checkout the room goes to eco mode. The guest's codes are revoked (via 003). The preferences for that stay are cleared per retention policy.

**Why this priority**: Saves energy and resets the room for housekeeping.

**Independent Test**: Simulate the checkout event and verify the eco setpoint, the revoke request and the scheduled preference purge.

**Acceptance Scenarios**:

1. **Given** a stay with checkout 11:00, **When** checkout is confirmed or 11:00 + grace passes with the room vacant (004), **Then** HVAC goes to eco setpoint and lights turn off.
2. **Given** checkout completes, **When** the reset runs, **Then** the stay's preferences are scheduled for purge per the Constitution III retention.

### Edge Cases

- If the HVAC unit is offline at arrival, staff are alerted and the guest sees the room as "being prepared".
- Back-to-back stays with a same-day turnover: the new guest's preferences win once the previous guest has checked out.
- If the guest opts out of automation, no automated changes are made beyond safety/freeze protection.
- Freeze protection (006) always overrides an eco or off setpoint in winter.
- If the internet is down, preferences already stored locally are still applied (Local-First).

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: System MUST apply stored room preferences (temperature, fan mode, lighting scene) through `playbooks/hvac/apply_room_preferences.yaml`.
- **FR-002**: Pre-conditioning MUST start at a configurable lead time before check-in (default 2 h).
- **FR-003**: Comfort automations MUST NOT override safety interlocks (open windows, propane/water incidents, freeze protection).
- **FR-004**: Manual guest adjustments MUST take precedence until the next scheduled transition.
- **FR-005**: System MUST support house quiet hours with configurable common-area scenes.
- **FR-006**: Checkout MUST trigger an eco/vacant reset and a code revocation request (003).
- **FR-007**: Guests MUST be able to opt out of comfort automation during check-in (011).
- **FR-008**: Every automated change MUST be logged with a stay reference (not PII) and a correlation id.
- **FR-009**: Lighting/scene control is DRAFT [NEEDS CLARIFICATION: which lighting devices/HA scenes exist per room].

### Key Entities

- **Preference**: stay id, room, temperature, night setpoint, fan mode, scene, opt-out flag (`iot.preference`).
- **ComfortSchedule**: arrival lead time, quiet hours, eco setpoints per season.
- **Scene**: HA scene id per room or common area (placeholder `<SCENE_WELCOME_ROOM_1>`).

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: ≥ 90% of arriving guests find the room within ±1 °C of their preference at check-in time.
- **SC-002**: 0 comfort actions executed while a safety interlock was active (verified by audit).
- **SC-003**: Vacant-room HVAC runtime falls by ≥ 20% versus a baseline month [NEEDS CLARIFICATION: baseline period].
- **SC-004**: 100% of checkouts produce a reset and a revoke audit entry.

## Assumptions

- HVAC control is per 002 (MRCOOL via HA). Occupancy is per 004.
- Reservation times come from 011 or the reservation source [NEEDS CLARIFICATION: PMS/booking platform].
- Quiet hours default to 22:00–07:00, configurable by the owner.
