# Feature Specification: Energy Metering

**Feature Branch**: `008-energy-metering`

**Created**: 2026-12-09

**Status**: Draft

**Input**: User description: "gather electricity usage ... collect metrics ... to build a control plane of the bed and breakfast business."

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Circuit-level usage collection (Priority: P1)

A whole-home energy monitor reports power/energy for mains and individual circuits (mini-splits, water heater, kitchen, well pump, rooms); readings are stored as time series.

**Why this priority**: Foundation for cost analysis, anomaly detection and the dashboard.

**Independent Test**: Feed `energy_reading.json` events and verify readings stored in `iot.reading` with circuit mapping.

**Acceptance Scenarios**:

1. **Given** circuit `<CIRCUIT_ID>` mapped to a room, **When** an energy reading arrives, **Then** it is stored with timestamp, W and kWh and visible in the dashboard within 60 s.
2. **Given** the internet is down, **When** readings keep arriving locally, **Then** they are stored on the edge box with no gap.

---

### User Story 2 - Per-room / per-stay cost (Priority: P2)

Owner sees electricity use and estimated cost per room, per stay and per occupancy state.

**Why this priority**: Pricing and efficiency decisions; depends on Story 1 and occupancy (004).

**Independent Test**: Load a day of fixture readings plus a stay; verify computed kWh and cost per stay.

**Acceptance Scenarios**:

1. **Given** a completed stay, **When** the daily rollup runs, **Then** kWh and cost (using configured tariff) for the room during the stay are recorded without guest PII.
2. **Given** a vacant period, **When** rollup runs, **Then** vacant-room baseload is reported separately.

---

### User Story 3 - Anomaly alerts (Priority: P2)

Unusual consumption (e.g. well pump running continuously, heater stuck on, circuit spike) triggers alerts.

**Why this priority**: Catches failures (and water leaks via pump runtime) early.

**Independent Test**: Simulate a well-pump circuit drawing continuously for 2 h → alert raised and correlated with 006.

**Acceptance Scenarios**:

1. **Given** the well pump circuit, **When** it runs continuously > configured limit (default 45 min), **Then** a possible-leak alert is raised and linked to 006.
2. **Given** a circuit exceeds 3× its 30-day same-hour baseline for 15 min, **When** detected, **Then** an anomaly alert with circuit and magnitude is sent via 010.

### Edge Cases

- Monitor offline → gap marked, health alert via 010, no false zero readings.
- CT clamp reversed (negative readings) → flag misconfiguration.
- Tariff changes (time-of-use) → tariff table versioned by effective date.
- Generator/solar (if any) → net metering out of scope for v1.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: System MUST ingest energy readings (`iot.events.energy.<device_id>`) at ≥ 1/min per circuit.
- **FR-002**: System MUST map circuits to rooms/zones/appliances in the device inventory (001).
- **FR-003**: System MUST compute daily rollups per circuit, room and stay.
- **FR-004**: System MUST detect and alert on runtime and baseline anomalies.
- **FR-005**: System MUST work locally with no cloud dependency; vendor cloud only as optional source. DRAFT: monitor choice Emporia Vue / Sense / Shelly EM [NEEDS CLARIFICATION: local API availability; Shelly EM has local HTTP/MQTT].
- **FR-006**: Retention: raw readings 13 months, rollups indefinitely [NEEDS CLARIFICATION: owner confirmation].

### Key Entities

- **Circuit**: monitor device, channel, label, mapped room/appliance.
- **Reading**: circuit, timestamp, watts, kWh.
- **Rollup**: circuit/room/stay, period, kWh, cost.
- **Tariff**: rate schedule with effective dates.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: ≥ 99% of expected readings stored per month.
- **SC-002**: Per-stay energy cost available by next morning for 100% of stays.
- **SC-003**: Continuous pump runtime anomalies detected within 60 min of threshold.
- **SC-004**: Owner identifies at least one ≥ 10% savings opportunity within the first season.

## Assumptions

- Panel has space for CT clamps on key circuits; installation by a licensed electrician.
- Tariff data entered manually by owner.
- Propane consumption is tracked separately (tank level) and out of scope here.
