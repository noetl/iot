# Feature Specification: MRCOOL Mini-Split HVAC Telemetry & Control

**Feature Branch**: `002-mrcool-hvac`

**Created**: 2026-12-09

**Status**: Draft

**Input**: User description: "get information from MRCOOL ... collect metrics ... help them to feel comfortable in the ranch"

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Per-room HVAC telemetry (Priority: P1)

The owner sees, per room, each MRCOOL DIY mini-split's mode, setpoint, room temperature, fan speed and power state, collected as time-series readings.

**Why this priority**: Visibility is the prerequisite for any comfort automation and for spotting failed units in winter.

**Independent Test**: Publish `tests/fixtures/events/hvac_telemetry.json` to `iot.events.hvac.<device_id>`; verify a reading row and current-state upsert for the right room.

**Acceptance Scenarios**:

1. **Given** a registered mini-split in room-1, **When** a telemetry event arrives, **Then** `iot.reading` gets mode/setpoint/temperature rows and the device's current state is updated.
2. **Given** no telemetry from a unit for 15 minutes, **When** the health sweep runs, **Then** the unit is marked offline and staff are notified.

---

### User Story 2 - Remote control per room (Priority: P1)

Staff (and approved automations) can set mode, setpoint and fan for a room's unit, within safe bounds, and see confirmation.

**Why this priority**: Pre-heating rooms before arrival and turning units down after checkout is the main comfort and energy win.

**Independent Test**: Run `playbooks/hvac/apply_room_preferences.yaml` locally with `--set room_id=room-1 --set setpoint_c=21`; verify a bounded command is issued to the HA/MQTT endpoint (mocked) and logged.

**Acceptance Scenarios**:

1. **Given** room-1 unit online, **When** staff set heat 21 °C, **Then** the command is sent via Home Assistant (or local MQTT), the next telemetry confirms the setpoint, and the action is audited.
2. **Given** a requested setpoint outside allowed bounds (e.g. 30 °C), **When** the command is issued, **Then** it is clamped to the configured max and the clamp is logged.
3. **Given** the unit does not confirm within 2 minutes, **When** the timeout elapses, **Then** the command is retried once and then flagged to staff.

---

### User Story 3 - Freeze/overheat guard for vacant rooms (Priority: P2)

Vacant rooms are held at an eco setpoint, and a low-temperature alarm fires if any room approaches freezing (Mount Shasta winters).

**Why this priority**: Protects plumbing and property; complements 006 freeze protection.

**Independent Test**: Simulate telemetry with `room_temp_c: 4` for a vacant room; expect heat command to eco minimum and alert.

**Acceptance Scenarios**:

1. **Given** a vacant room with temperature 4 °C, **When** telemetry arrives, **Then** the unit is commanded to heat at the eco minimum and staff are alerted.
2. **Given** a room becomes vacant after checkout, **When** the checkout reset runs, **Then** the unit moves to eco setpoint.

---

### Edge Cases

- MRCOOL cloud (SmartHVAC) unreachable: fall back to local control path (HA integration / IR blaster) [NEEDS CLARIFICATION: which local path is available for installed models].
- Guest changes setpoint via handheld remote: telemetry reflects it; automations do not override a guest change for the stay unless out of bounds.
- Window open in the room (007): HVAC set to standby after a grace period.
- Power outage then recovery: units restored to last known safe state, not to default.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: System MUST ingest per-unit telemetry (power, mode, setpoint, room temp, fan, error codes) at least every 5 minutes.
- **FR-002**: System MUST map each unit to exactly one room from the inventory (001).
- **FR-003**: System MUST allow setting power, mode, setpoint and fan per room, via Home Assistant or MQTT command topic `iot.cmd.hvac.<device_id>`.
- **FR-004**: System MUST enforce configurable setpoint bounds (default 16–26 °C) and clamp out-of-range requests.
- **FR-005**: System MUST confirm commands from subsequent telemetry, retry once, then alert.
- **FR-006**: System MUST hold vacant rooms at an eco setpoint and alert below a freeze threshold (default 7 °C).
- **FR-007**: System MUST audit every command (who/what automation, before/after, correlation id) to EHDB.
- **FR-008**: Vendor integration MUST use credential alias `mrcool_api` (`gsm://<GCP_PROJECT>/iot-mrcool-api`); DRAFT: MRCOOL cloud API is unofficial — prefer local integration.

### Key Entities

- **HVAC Unit**: A device (001) of type mini-split; room, capabilities, current state.
- **HVAC Reading**: Timestamped telemetry values per unit.
- **HVAC Command**: Requested change, source, bounds applied, confirmation status.
- **Room Comfort Profile**: Occupied and eco setpoints, bounds per room.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: 95% of commands confirmed by telemetry within 2 minutes.
- **SC-002**: No room in the inventory drops below 7 °C without an alert within 10 minutes.
- **SC-003**: Room reaches the guest's preferred temperature (±1 °C) by check-in time for 90% of stays.
- **SC-004**: HVAC energy in vacant rooms reduced measurably vs. baseline (target 20%, measured with 008).

## Assumptions

- Units are MRCOOL DIY series with SmartHVAC WiFi modules [NEEDS CLARIFICATION: model list and count].
- Home Assistant is the preferred local integration point; integration choice (cloud custom component, ESPHome/local UART, IR) is DRAFT.
- Occupancy comes from reservations (011) and sensors (004).
