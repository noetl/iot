# Feature Specification: Window Control

**Feature Branch**: `007-window-control`

**Created**: 2026-12-09

**Status**: Draft

**Input**: User description: "open / close windows ... to build a control plane of the bed and breakfast business."

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Window open/closed sensing (Priority: P1)

Every operable window has a contact sensor; the system knows which windows are open per room and alerts on open windows when they matter (heating/cooling running, storm, freeze, departure).

**Why this priority**: Sensing is cheap, safe, and enables interlocks and energy saving.

**Independent Test**: Feed `window_contact_open.json` and verify state stored and visible per room.

**Acceptance Scenarios**:

1. **Given** window `<WINDOW_ID>` closed, **When** a contact-open event arrives, **Then** window state becomes open within 5 s and is logged with correlation id.
2. **Given** a room with heating active, **When** a window stays open > 10 min, **Then** HVAC in that room pauses and the guest is notified via the room tablet/message (no staff alert unless outdoor temp < 0 °C).

---

### User Story 2 - Motorized open/close with interlocks (Priority: P2)

Chain actuators on selected windows can be opened/closed by schedule, guest request or automation, subject to interlocks: rain, high wind, smoke/propane alarm policy, HVAC mode, and freeze.

**Why this priority**: Comfort and ventilation, but actuation carries safety risk; requires Story 1.

**Independent Test**: Simulate rain/wind events and open commands; verify commands are blocked or reversed per interlock table.

**Acceptance Scenarios**:

1. **Given** rain sensor reports rain, **When** any window is open with an actuator, **Then** it closes and the action is audited.
2. **Given** wind gust > configured threshold (default 50 km/h), **When** an open command is requested, **Then** it is refused with a reason.
3. **Given** a propane alarm (005), **When** the alarm is active, **Then** actuated windows in the affected zone open for ventilation (if the policy is enabled) and are never closed by automation until staff acknowledges [NEEDS CLARIFICATION: owner policy on auto-open vs. ignition risk of actuators].
4. **Given** a smoke alarm, **When** active, **Then** actuated windows close (limit fire draft) unless a manual override is in effect [NEEDS CLARIFICATION: confirm with fire code / local fire department].

---

### User Story 3 - Obstruction and manual safety (Priority: P1)

Actuated windows stop on obstruction and can always be operated manually; automation never closes a window a guest just opened manually without notice.

**Why this priority**: Pinch/entrapment hazard (children, pets) — Safety-First.

**Independent Test**: Simulate actuator obstruction / over-current events and verify stop + alert; simulate manual open then automation close request.

**Acceptance Scenarios**:

1. **Given** a closing actuator, **When** the actuator reports obstruction or over-current, **Then** motion stops, reverses slightly, and staff is alerted; no automatic retry for 10 min.
2. **Given** a guest opened a window manually within the last 30 min, **When** a non-safety automation wants to close it, **Then** the guest is asked first (tablet/message), and closing proceeds only for rain/wind/freeze interlocks.

### Edge Cases

- Contact sensor offline → window state "unknown"; interlocks treat unknown as open for HVAC pause decisions, but never actuate blindly.
- Power loss mid-movement → actuator stops; state reconciled on restore.
- Freeze risk (outdoor < -5 °C) with window open in vacant room → close (if actuated) or alert staff.
- Conflicting commands (guest open vs. rain close) → safety interlock wins; guest is informed.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: System MUST ingest window contact events (`iot.events.contact.<device_id>`) and track per-window state.
- **FR-002**: System MUST enforce an interlock table (rain, wind, smoke, propane, freeze, HVAC) before any actuation; interlock decisions are logged.
- **FR-003**: Actuators MUST have hardware obstruction/over-current stop independent of software.
- **FR-004**: System MUST pause HVAC in a room with an open window beyond a configurable delay (with 002).
- **FR-005**: Guest-initiated manual operation MUST always be possible; automation MUST NOT lock windows.
- **FR-006**: Every actuation MUST record requester (automation/guest/staff), reason and correlation id.
- **FR-007**: Weather inputs (rain sensor, anemometer or forecast) DRAFT [NEEDS CLARIFICATION: on-site weather station vs. forecast API].
- **FR-008**: Actuator hardware DRAFT: 24 V chain actuators via Z-Wave/Zigbee relay or vendor module [NEEDS CLARIFICATION: models and which windows].

### Key Entities

- **Window**: room, contact sensor, optional actuator, state (open/closed/unknown), last_change.
- **InterlockRule**: condition (rain/wind/smoke/propane/freeze/hvac), action (block/close/open), priority.
- **ActuationRequest**: window, command, requester, decision, reason, correlation id.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: 100% of rain events close actuated open windows within 2 min.
- **SC-002**: 0 actuation commands executed while a blocking interlock is active (verified by test drills).
- **SC-003**: Heating energy lost to open windows reduced (rooms with HVAC running and window open > 10 min drop by ≥ 80%).
- **SC-004**: Obstruction stops tested quarterly with 100% pass.

## Assumptions

- Only selected windows get actuators; all operable windows get contact sensors.
- Smoke/fire detection exists separately (code-required alarms) and exposes state to HA.
- Window actuation is never relied on as a life-safety mechanism.
