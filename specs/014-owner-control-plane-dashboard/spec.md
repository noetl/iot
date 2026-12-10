# Feature Specification: Owner Control Plane Dashboard

**Feature Branch**: `014-owner-control-plane-dashboard`

**Created**: 2026-12-09

**Status**: Draft

**Input**: User description: "map devices with network topology and video cameras to build a control plane of the bed and breakfast business"

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Live property map and alerts (Priority: P1)

The owner opens the dashboard (NoETL gui behind the NoETL gateway) and sees a map of the ranch. The map shows rooms and zones, device status colours, and open alerts at the top, with ack/resolve actions.

**Why this priority**: This is the single pane of glass that ties all features together. Skeleton in M0.

**Independent Test**: Seed `iot.device`/`iot.room`/alerts from fixtures and load the dashboard. Verify that device states and open alerts render and that ack writes an audit event.

**Acceptance Scenarios**:

1. **Given** devices in mixed health states, **When** the owner opens the map, **Then** each device appears in its zone with an ok/stale/offline indicator.
2. **Given** an open critical alert, **When** the owner clicks Acknowledge, **Then** the alert state becomes `acked` and an EHDB audit event records the user and the correlation id.

---

### User Story 2 - Rooms and reservations view (Priority: P2)

The owner sees each room's occupancy, current temperature and setpoint, the stay status (arriving/in-house/departed) and access code status (active/expired, never the code itself).

**Why this priority**: The day-to-day operational view for the B&B.

**Independent Test**: Seed stays and readings and verify the room cards show the correct status without exposing PII or codes.

**Acceptance Scenarios**:

1. **Given** room 2 has an in-house stay, **When** the rooms view loads, **Then** it shows occupancy, temperature, setpoint and "code active", and shows the guest only by first initial / stay ref.
2. **Given** a stay is checked out, **When** the view refreshes, **Then** the room shows "vacant – eco" and "code revoked".

---

### User Story 3 - Device controls with guardrails (Priority: P2)

The owner can issue controls (HVAC setpoint, window open/close, valve open/close, lock/unlock) from the dashboard. Every control goes through a NoETL playbook. Safety-relevant controls require confirmation, and are blocked during an active incident unless explicitly overridden.

**Why this priority**: Remote control is valuable but risky. Guardrails come from Constitution I and IV.

**Independent Test**: Call the control endpoint for "open water valve" during an active leak incident and verify it is blocked without override, and allowed with a confirmed override plus an audit entry.

**Acceptance Scenarios**:

1. **Given** no active incident, **When** the owner sets room 1 to 22 °C, **Then** the HVAC playbook runs and the result is shown with its correlation id.
2. **Given** an active water-leak incident with the main valve closed, **When** the owner clicks "Open valve", **Then** a confirmation with incident context is required and the override is audited.
3. **Given** a staff role user (not owner), **When** they try to unlock a guest room remotely, **Then** the action is denied.

---

### User Story 4 - Audit log and network topology (Priority: P3)

The owner can search the audit trail (events, actions, accesses) by device, room, correlation id or time range. They can also view the network topology (VLANs, switches, APs, device links) from 001.

**Why this priority**: Supports troubleshooting and accountability. It reads existing data.

**Independent Test**: Search a known correlation id from a fixture replay and verify the full chain (event → playbook → action → alert) is shown.

**Acceptance Scenarios**:

1. **Given** a water-leak drill was replayed, **When** the owner searches its correlation id, **Then** the timeline shows detection, valve close, alert, ack.
2. **Given** inventory with network links, **When** the topology view opens, **Then** devices are grouped by VLAN (mgmt/iot/cameras/guest) with link status.

### Edge Cases

- If the internet is down, the dashboard stays reachable on the LAN via the edge box (Local-First). The cloud mirror is read-only and stale.
- Dashboard sessions expire, and the gateway requires auth for every API call.
- If two users issue conflicting controls at once, the last write wins and both are audited. Safety controls are serialised.
- Camera tiles show snapshots/clips via the dashboard proxy only. Raw `<CAMERA_STREAM_URL>` is never sent to the browser.
- Mobile-sized screens: alerts and rooms must stay usable.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The dashboard MUST be served through the NoETL gateway with authenticated sessions and roles (`owner`, `staff`) [DRAFT: gateway auth provider].
- **FR-002**: The dashboard MUST show a live map of zones/rooms/devices with health state, refreshed ≤ 10 s.
- **FR-003**: The dashboard MUST list open alerts with ack/resolve actions, all audited to EHDB.
- **FR-004**: Every control action MUST execute a NoETL playbook (no direct device calls from the UI) and MUST carry a correlation id.
- **FR-005**: Safety-relevant controls (valves, locks, windows, gas) MUST require confirmation and MUST be blocked during active incidents unless the owner overrides.
- **FR-006**: The dashboard MUST NOT display access codes, secrets, raw stream URLs or full guest PII.
- **FR-007**: The dashboard MUST provide audit search by correlation id, device, room and time.
- **FR-008**: The dashboard MUST render network topology from `iot.network_link` (001).
- **FR-009**: The dashboard MUST work on the LAN without internet. Remote access is via gateway [NEEDS CLARIFICATION: VPN vs. public gateway].

### Key Entities

- **User/Role**: owner, staff (identity from gateway, no credentials in git).
- **ControlAction**: who, what device, requested value, playbook execution id, correlation id, result.
- **Alert**: per 010.
- **RoomCard**: room, occupancy, readings, stay status, code status.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Dashboard state reflects a device change within 10 s (p95) on the LAN.
- **SC-002**: 100% of control actions have an audit record with user and correlation id.
- **SC-003**: 0 secrets, codes or raw stream URLs appear in dashboard responses (automated response scan).
- **SC-004**: The owner can acknowledge a critical alert in ≤ 3 taps from notification.

## Assumptions

- NoETL gui and gateway capabilities are used as-is where they exist. Custom panels are DRAFT.
- M0 delivers a read-only skeleton (map + alerts). Controls arrive with the related feature milestones.
- Reservation data comes from 011 [NEEDS CLARIFICATION: external PMS integration].
