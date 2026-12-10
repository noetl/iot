# Feature Specification: Propane Leak Safety

**Feature Branch**: `005-propane-leak-safety`

**Created**: 2026-12-09

**Status**: Draft

**Input**: User description: "manage propane leakage ... to build a control plane of the bed and breakfast business"

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Detect leak and shut off gas (Priority: P1)

A propane detector near an appliance (kitchen range, water heater, furnace, fireplace) senses gas above the alarm threshold. The motorized gas shutoff valve closes. This happens locally, through the detector/valve hardware interlock and a Home Assistant local automation, so it does not depend on NoETL or the internet. NoETL records the incident and orchestrates the rest of the response.

**Why this priority**: Life safety. A propane leak in a building with guests can lead to fire or explosion.

**Independent Test**: Publish `tests/fixtures/events/propane_ppm_high.json` to a test NATS/HA stack with a simulated valve. Verify that the valve receives a close command, a `safety_incident` row is created and an EHDB event carries the correlation id.

**Acceptance Scenarios**:

1. **Given** the gas valve is open and the detector is healthy, **When** the detector reports a concentration at or above the alarm threshold, **Then** the valve is commanded closed within 5 s by the HA-local automation, and NoETL opens a `critical` safety incident.
2. **Given** NoETL, NATS or the internet is down, **When** the detector alarms, **Then** the valve still closes through the hardware interlock or the HA-local automation, and NoETL backfills the incident once it is reachable again.
3. **Given** the valve was commanded closed, **When** the valve does not report `closed` within 30 s, **Then** NoETL escalates a "VALVE STUCK — close manual tank/regulator valve" alert to the owner and on-duty staff.

---

### User Story 2 - Alert, evacuate and escalate (Priority: P1)

Staff and guests are told what to do. The first instruction for humans is always: **evacuate, then call 911 and the propane supplier from outside**. NoETL then sends notifications to the owner and staff, plays an announcement in common areas where speakers exist, and shows evacuation guidance on in-room tablets.

**Why this priority**: People act faster and more safely when the guidance is clear and the alarm is redundant.

**Independent Test**: Run `noetl run playbooks/safety/propane_leak_response.yaml --runtime local --set severity=critical ...` with the notification sink mocked. Verify the message order and content.

**Acceptance Scenarios**:

1. **Given** a critical propane incident, **When** the response playbook runs, **Then** the owner and on-duty staff receive SMS and push notifications within 30 s that begin with "EVACUATE — call 911 and propane supplier from outside".
2. **Given** a critical incident, **When** no human acknowledges it within 5 minutes, **Then** the alert re-escalates to the backup contact list. [NEEDS CLARIFICATION: auto-dial 911 via a monitoring service vs. human-only call]
3. **Given** guest room tablets are online, **When** an incident is opened, **Then** each tablet shows evacuation guidance and the assembly point (`<ASSEMBLY_POINT>`). The tablets show no guest PII.

---

### User Story 3 - Ventilation and ignition-source control (Priority: P2)

Where it is safe to do so, the system opens motorized windows and keeps electrical switching in the leak zone to a minimum. It does not turn HVAC fans on or off in the affected zone unless the equipment is rated for that use.

**Why this priority**: This reduces gas concentration, but it is secondary to shutoff and evacuation, and switching equipment can create a spark.

**Independent Test**: Simulate an incident in zone `<ZONE_KITCHEN>`. Verify that window-open commands are sent (feature 007) and that no relay toggles are issued for devices tagged `ignition_risk`.

**Acceptance Scenarios**:

1. **Given** a critical incident in a zone with window actuators, **When** the response runs, **Then** the actuators in that zone are commanded open, and devices tagged `ignition_risk` in the zone receive no commands.
2. **Given** smoke is also detected, **When** the ventilation logic runs, **Then** the window commands follow the fire policy from feature 007.

---

### User Story 4 - Human acknowledgement and manual reset (Priority: P2)

Gas service is restored only by a person. The system **never re-opens the gas valve automatically**. The steps are: the responsible person acknowledges the incident, the leak is cleared (by the supplier or a technician), the valve is reset by hand, and the reset is recorded in the audit log.

**Why this priority**: Restoring gas automatically could re-create the hazard.

**Independent Test**: After an incident, send any "open valve" command through the API or a playbook and verify that it is rejected. Run the acknowledgement and reset flow and verify the audit log.

**Acceptance Scenarios**:

1. **Given** an open incident, **When** any automation or API call tries to open the gas valve, **Then** the request is refused and logged as a policy violation.
2. **Given** a technician has cleared the leak, **When** the owner records the acknowledgement and the manual reset, **Then** the incident closes with the actor, the time and a note in the audit log.

### Edge Cases

- The detector goes offline (heartbeat missing): raise a `warning` device-health alert. Do not close the valve automatically. [NEEDS CLARIFICATION: fail-closed on detector offline?]
- The detector misbehaves (false positive or alarm flapping): the valve still closes. Only humans may reopen it, and the event is tagged `suspected_false_positive` for review.
- A power loss happens while the valve is open: the valve must fail closed or keep its last state as its hardware design dictates (DRAFT: prefer fail-closed hardware).
- Several detectors alarm at once: the system keeps one incident per site and correlates every alarm into it.
- The propane tank level is low or the tank is being refilled: this is out of scope. Tank telemetry is a future feature.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: Every detector MUST close the gas shutoff valve through a hardware interlock or an HA-local automation that does not depend on NoETL, NATS or the internet.
- **FR-002**: System MUST ingest detector events from `iot.events.propane.<device_id>` and open a `safety_incident` (severity `critical`) within 5 s of the event arriving.
- **FR-003**: System MUST verify that the valve reached the `closed` state and escalate a "valve stuck" alert if it does not report closed within 30 s.
- **FR-004**: Every human-facing alert MUST begin with the instruction to evacuate and call 911 and the propane supplier from outside.
- **FR-005**: System MUST notify the owner and on-duty staff through at least two channels, and MUST re-escalate when an alert is not acknowledged within 5 minutes.
- **FR-006**: System MUST NEVER automatically command a gas valve open. Reopening requires a human acknowledgement plus a manual physical reset.
- **FR-007**: System MUST log every detection, command, acknowledgement and reset to EHDB with a correlation id.
- **FR-008**: System MUST NOT switch devices tagged `ignition_risk` in the affected zone during an incident.
- **FR-009**: System MUST support a monthly test mode that exercises the alarm and notification path without a real shutoff. [NEEDS CLARIFICATION: is a valve cycle test acceptable to the propane supplier?]

### Key Entities

- **Propane Detector**: A device in a zone. Attributes: alarm threshold, heartbeat interval, last reading, health.
- **Gas Shutoff Valve**: An actuator. Attributes: state (open, closed, unknown), fail mode, the zones it serves.
- **Safety Incident**: Attributes: type `propane`, severity, status (open, acked, resolved), correlation id, timestamps, acknowledging actor.
- **Notification**: Attributes: channel, recipient role, sent and acknowledged times, escalation level.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: In 100% of simulated alarms, the valve close command is issued within 5 s, including drills with NoETL down.
- **SC-002**: In drills, the owner or staff receive the first alert within 30 s of detection.
- **SC-003**: In tests, zero automatic gas-valve open commands are issued.
- **SC-004**: All six failure drills (sensor offline, internet down, NATS down, false positive, valve stuck, power loss) pass before go-live and then quarterly.

## Assumptions

- The propane detectors and the motorized shutoff valve are UL-listed and installed by a licensed professional. Device models are TBD (DRAFT).
- Home Assistant runs on the on-prem edge box. The detectors are wired or paired to the valve controller directly where the hardware supports it.
- Emergency services are contacted by humans. This system is supplementary and is not a certified life-safety or alarm system.
- Staff contact lists are kept in config by role. They are not stored in git.
