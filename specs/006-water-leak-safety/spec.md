# Feature Specification: Water Leak Safety

**Feature Branch**: `006-water-leak-safety`

**Created**: 2026-12-09

**Status**: Draft

**Input**: User description: "manage propane leakage, water leakage ... to build a control plane of the bed and breakfast business"

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Detect leak and close water main (Priority: P1)

Leak sensors sit under sinks, toilets, the water heater, the washer and the pressure tank/well equipment. When a sensor detects water, the motorized main water valve closes. The close is first done by an HA-local automation, so it does not depend on NoETL. NoETL then records the incident, alerts staff and tells them which room is affected.

**Why this priority**: Water damage at a guest-occupied ranch is expensive and fast. It is the highest-frequency safety event.

**Independent Test**: Publish `tests/fixtures/events/water_leak_detected.json` to the test stack with a simulated valve. Assert three things: the valve is commanded closed, a `safety_incident` exists, and a notification was sent.

**Acceptance Scenarios**:

1. **Given** the main valve is open, **When** any leak sensor reports `water_leak=true`, **Then** the HA-local automation closes the main valve within 10 s, and NoETL opens a `critical` incident naming the room and zone.
2. **Given** NATS or NoETL is down, **When** a sensor detects a leak, **Then** the valve still closes through the HA-local automation (or the valve's own sensor link), and the incident is backfilled when NoETL recovers.
3. **Given** the valve is commanded closed, **When** the valve does not confirm `closed` within 60 s, **Then** staff receive a "VALVE STUCK — close manual main shutoff at `<MAIN_SHUTOFF_LOCATION>`" alert.

---

### User Story 2 - Alert staff and restore water (Priority: P1)

The owner and on-duty staff get the location of the leak and a link to the runbook. After the leak is fixed, a person acknowledges the incident and reopens the valve. Reopening can be done from the dashboard or at the valve, but only after the acknowledgement.

**Why this priority**: Guests need water back quickly once the leak is safely fixed. Unlike gas, a remote reopen is acceptable once a human has acknowledged the incident.

**Independent Test**: Run `noetl run playbooks/safety/water_leak_response.yaml --runtime local --set ...` with notifications mocked. Then call the reopen action with and without an acknowledgement.

**Acceptance Scenarios**:

1. **Given** a leak incident, **When** the response playbook runs, **Then** the owner and staff receive an alert within 30 s with the room, the sensor and a link to the runbook (`Safety-Runbook` wiki).
2. **Given** an unacknowledged incident, **When** someone requests a valve reopen, **Then** the request is refused.
3. **Given** an acknowledged incident and all sensors dry, **When** staff request a reopen, **Then** the valve opens, and the actor and time are logged to EHDB.

---

### User Story 3 - Freeze protection for Mount Shasta winters (Priority: P2)

Mount Shasta winters regularly bring sub-freezing nights. Temperature sensors in vulnerable spots (crawlspace, well house, exterior walls, vacant rooms) trigger freeze-protection actions. These include a heat setpoint floor through feature 002, alerts to drip faucets or open cabinet doors, and an optional pre-emptive valve close when the building is vacant.

**Why this priority**: Burst pipes are a seasonal, predictable risk. Prevention is cheaper than shutoff after the fact.

**Independent Test**: Feed temperature readings below the freeze threshold into a simulated sensor. Verify that the HVAC floor is applied and the staff notification is sent.

**Acceptance Scenarios**:

1. **Given** a pipe-zone temperature sensor reads ≤ 38 °F (configurable), **When** the reading persists for 15 minutes, **Then** the system raises the HVAC heat floor in that zone to ≥ 50 °F and alerts staff.
2. **Given** the property is vacant (no stays) and the outdoor forecast is ≤ 20 °F, **When** the vacancy freeze policy is enabled, **Then** staff are prompted to approve a pre-emptive main-valve close. [NEEDS CLARIFICATION: automatic or approval-only?]

---

### User Story 4 - Sensor fleet health (Priority: P3)

Battery and heartbeat monitoring catches leak sensors that have gone dead before a leak happens.

**Why this priority**: A sensor that has gone silent gives no protection.

**Independent Test**: Publish `tests/fixtures/events/sensor_heartbeat_missing.json` and verify the device-health alert.

**Acceptance Scenarios**:

1. **Given** a leak sensor has not sent a heartbeat for longer than 2× its interval, **When** the health sweep runs, **Then** a `warning` alert names the sensor and the room, and the valve does NOT close.
2. **Given** a sensor battery is below 20%, **When** the sweep runs, **Then** a maintenance task is created.

### Edge Cases

- Leak sensors are sometimes wet on purpose (cleaning, a mopped floor) or wet by accident: the valve still closes. Staff can mark the event `false_positive` after reviewing it, which feeds sensor-placement tuning.
- A power outage happens while the valve is open: the valve's behaviour on battery or with no power is per its hardware (DRAFT: choose a valve with battery backup). The edge box runs on a UPS.
- The well pump runs dry or water pressure drops after the close: this is expected, and the dashboard shows "water off — leak incident".
- Several sensors alarm: they are grouped into one incident per site.
- A guest is showering when the main valve closes: the tablet in the affected room shows a notice and an apology. [NEEDS CLARIFICATION: tablet notice wording]

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The leak→valve-close path MUST work through HA-local automation (or a direct sensor-to-valve link) without NoETL, NATS or the internet.
- **FR-002**: System MUST ingest `iot.events.leak.<device_id>` events and open a `safety_incident` (type `water`) within 5 s.
- **FR-003**: System MUST verify valve closure and escalate a "valve stuck" alert after 60 s without confirmation.
- **FR-004**: System MUST notify the owner and staff, including the room, the zone, the sensor and a runbook link, and re-escalate after 10 minutes without an acknowledgement.
- **FR-005**: The valve MUST reopen only after a human acknowledgement. Every reopen MUST be audited.
- **FR-006**: System MUST apply the freeze-protection policy (temperature floor, alerts) using configurable thresholds.
- **FR-007**: System MUST monitor leak-sensor heartbeats and batteries. A heartbeat or battery alert MUST NOT close the valve on its own.
- **FR-008**: System MUST log every detection, command, state change and acknowledgement to EHDB with a correlation id.
- **FR-009**: System MUST support a quarterly valve exercise test (close and reopen) during a scheduled, vacant window.

### Key Entities

- **Leak Sensor**: Attributes: room, zone, placement, battery, heartbeat interval, state.
- **Water Main Valve**: Attributes: state, battery or backup, last exercise date.
- **Freeze Sensor / Policy**: Attributes: temperature thresholds, persistence window, actions.
- **Safety Incident**: Attributes: type `water`, severity, status, correlation id, acknowledgement and reopen actors.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: The valve close command is issued within 10 s of detection in 100% of drills, including with NoETL or NATS down.
- **SC-002**: Staff receive the first alert within 30 s in drills.
- **SC-003**: Zero frozen-pipe incidents during the first winter of operation.
- **SC-004**: 100% of leak sensors report a heartbeat within the last 2 intervals on 99% of days.

## Assumptions

- A motorized main valve (candidates: Moen Flo, Zooz, Dome; DRAFT) is installed on the main supply after the pressure tank.
- The property is on well water with a pressure tank. [NEEDS CLARIFICATION: well vs. municipal supply]
- Freeze thresholds default to 38 °F (alert) and 50 °F (heat floor) and are tunable per zone.
- Outdoor forecasts come from a public weather API. If the forecast is unavailable, the system uses local sensors only.
