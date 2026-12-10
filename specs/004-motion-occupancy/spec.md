# Feature Specification: Motion & Occupancy

**Feature Branch**: `004-motion-occupancy`

**Created**: 2026-12-09

**Status**: Draft

**Input**: User description: "add movement detectors, collect metrics ... to build a control plane of the bed and breakfast business."

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Room occupied / vacant state (Priority: P1)

Zigbee PIR / mmWave sensors plus door contacts derive an occupied/vacant state per room and common area, published for other features (HVAC setback, lighting, housekeeping).

**Why this priority**: Occupancy is the input for comfort (012), energy saving (008) and HVAC (002).

**Independent Test**: Feed `motion_detected.json` and a sequence of no-motion periods via `noetl run --runtime local --set ...`; verify room state transitions.

**Acceptance Scenarios**:

1. **Given** room `<ROOM_ID>` vacant, **When** a motion event arrives, **Then** the room becomes occupied within 5 s and the change is logged with correlation id.
2. **Given** room occupied, **When** no motion/presence for the configured timeout (default 30 min) and the door has not reopened, **Then** the room becomes vacant.
3. **Given** a mmWave sensor reports stationary presence, **When** PIR reports no motion, **Then** the room stays occupied (sleeping guest).

---

### User Story 2 - Energy saving on vacancy (Priority: P2)

When a booked room is vacant for a period, HVAC moves to an eco setback and lights turn off; on return, preferences are restored.

**Why this priority**: Direct propane/electricity savings; depends on Story 1.

**Independent Test**: Simulate vacancy → verify `apply_room_preferences` invoked with eco profile; simulate motion → comfort profile restored.

**Acceptance Scenarios**:

1. **Given** an occupied stay room, **When** it becomes vacant for 30 min, **Then** HVAC setpoint moves to eco (e.g. 16 °C heat / 27 °C cool) and the action is audited.
2. **Given** eco mode, **When** occupancy returns, **Then** guest preference setpoint is restored within 1 min.

---

### User Story 3 - After-hours intrusion alert (Priority: P2)

Motion in unbooked rooms, closed common areas or exterior zones during quiet/after hours alerts owner/staff.

**Why this priority**: Security for an often-unstaffed property.

**Independent Test**: Simulate motion in an unbooked room at 02:00 → verify alert routed via 010.

**Acceptance Scenarios**:

1. **Given** `<ROOM_ID>` has no active stay and armed mode is on, **When** motion is detected, **Then** an intrusion alert is sent to staff with zone and time (no imagery from guest rooms).
2. **Given** a stay is active in the room, **When** motion occurs, **Then** no intrusion alert is raised.

### Edge Cases

- Pets or HVAC airflow causing false PIR triggers → require mmWave or two-sensor confirmation for intrusion alerts.
- Sensor offline / battery dead → room state "unknown", not "vacant"; no eco setback on unknown.
- Guest asleep and motionless with PIR only → long timeout at night (quiet hours) to avoid setback.
- Housekeeping presence → tagged via staff code (003), no intrusion alert.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: System MUST ingest motion/presence events from `iot.events.motion.<device_id>` and maintain per-room occupancy state in Postgres.
- **FR-002**: System MUST support configurable vacancy timeouts per room and per time-of-day.
- **FR-003**: System MUST treat missing sensor data as "unknown" occupancy and never trigger energy setback or intrusion alerts from unknown state alone.
- **FR-004**: System MUST publish occupancy changes for consumers (HVAC 002, comfort 012, energy 008).
- **FR-005**: System MUST raise intrusion alerts for motion in armed zones, routed via 010.
- **FR-006**: Motion data in guest rooms MUST be stored only as occupancy state and counts, never with guest identity; retention per constitution Principle III.
- **FR-007**: Sensor models DRAFT: Zigbee PIR (e.g. Aqara/Hue class) and mmWave presence (e.g. Aqara FP2 class) via Zigbee2MQTT/HA [NEEDS CLARIFICATION: final models].

### Key Entities

- **MotionSensor**: device with room/zone, technology (PIR/mmWave), battery, last_seen.
- **OccupancyState**: room, state (occupied/vacant/unknown), since, source sensors.
- **ArmedZone**: zone, schedule, armed flag.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Occupancy state correct in ≥ 95% of sampled checks during pilot.
- **SC-002**: HVAC energy in booked-but-vacant hours reduced ≥ 15% vs. baseline season.
- **SC-003**: < 1 false intrusion alert per week after tuning.
- **SC-004**: Occupancy change propagated to HVAC within 60 s.

## Assumptions

- Each guest room and common area has at least one presence-capable sensor.
- Zigbee coordinator runs on the edge box (Zigbee2MQTT or HA ZHA).
- Quiet hours and armed schedules are set by owner in the dashboard (014).
