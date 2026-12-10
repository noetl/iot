# Feature Specification: Observability & Alerting

**Feature Branch**: `010-observability-alerting`

**Created**: 2026-12-09

**Status**: Draft

**Input**: User description: "collect metrics ... to build a control plane of the bed and breakfast business"

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Device health and missing heartbeats (Priority: P1)

Every device reports heartbeats on `iot.events.heartbeat.<device_id>`. `playbooks/inventory/device_health_sweep.yaml` runs on a schedule. It marks a device `stale` or `offline` when it misses its expected interval, and raises an alert for any device that is safety-critical.

**Why this priority**: A silent leak or propane sensor is as dangerous as a missing one. Health monitoring is what makes every other safety feature trustworthy.

**Independent Test**: Feed in `tests/fixtures/events/sensor_heartbeat_missing.json`, run the sweep locally with `noetl run --runtime local`, and verify that the device state changes and an alert is created.

**Acceptance Scenarios**:

1. **Given** leak sensor `<LEAK_SENSOR_KITCHEN_ID>` with a 15 min heartbeat interval, **When** no heartbeat arrives for 2 intervals, **Then** it is marked `offline` and a `high` alert goes to staff on call.
2. **Given** a non-safety motion sensor misses its heartbeats, **When** the sweep runs, **Then** it is marked `stale` and appears in the daily digest only.
3. **Given** a battery level below 20% is reported, **When** ingest runs, **Then** a low-battery maintenance task is created.

---

### User Story 2 - Alert routing and escalation (Priority: P1)

Alerts carry a severity (`info`, `warning`, `high`, `critical`). They route to the owner and to staff according to an on-call schedule. Critical alerts that nobody acknowledges escalate on a timer.

**Why this priority**: Safety playbooks (005, 006) depend on reliable human notification and acknowledgement.

**Independent Test**: Create a simulated critical alert with no acknowledgement, and verify the escalation goes to the secondary contact after the configured timeout.

**Acceptance Scenarios**:

1. **Given** a `critical` alert and on-call = staff A, **When** the alert fires, **Then** A gets SMS + push, and if A does not acknowledge within 5 min the owner is notified.
2. **Given** the same alert condition repeats 10 times within 10 min, **When** routing runs, **Then** a single alert is updated (deduplicated) rather than 10 alerts being sent.
3. **Given** an alert is acknowledged, **When** the ack is recorded, **Then** the ack user, the time and the correlation id are written to EHDB.

---

### User Story 3 - Metrics pipeline and dashboards (Priority: P2)

Readings (temperature, humidity, ppm, kWh, valve state) and pipeline metrics (events/s, playbook latency, NATS consumer lag) are stored. They are exposed to the dashboard (014).

**Why this priority**: Supports trend analysis, energy decisions and capacity planning. It is not on the safety path.

**Independent Test**: Replay a burst of fixtures and verify the readings rows, plus the consumer lag and playbook duration metrics.

**Acceptance Scenarios**:

1. **Given** 1,000 events replayed, **When** ingest completes, **Then** every event has an `iot.reading`/`iot.event` row and an EHDB entry with the same correlation id.
2. **Given** NATS consumer lag exceeds 60 s, **When** the self-monitoring check runs, **Then** a `warning` alert is raised.

---

### User Story 4 - Self-monitoring when the pipeline itself fails (Priority: P2)

If NATS, Postgres, the noetl worker or the internet uplink is down, a watchdog independent of NoETL (Home Assistant automation or the edge box's systemd timer) still notifies staff locally.

**Why this priority**: Constitution II and I. Alerting must not have a single point of failure.

**Independent Test**: Stop NATS in the integration environment and verify that the HA-local watchdog fires a local notification.

**Acceptance Scenarios**:

1. **Given** NATS is stopped, **When** 2 min pass, **Then** the HA watchdog sounds the local chime/panel alert and sends an SMS if the uplink is available.
2. **Given** the internet uplink is down, **When** a critical alert fires, **Then** it is delivered over the local channel (panel/siren) and queued for cloud delivery.

### Edge Cases

- If the SMS provider is unreachable, the alert falls back to push or email and the local panel, and the failure itself is logged.
- If the edge box loses power, the UPS runtime is monitored and a `critical` alert is sent at 20% UPS.
- Alert storms (for example a Zigbee coordinator reboot) are suppressed by grouping on `zone` + `kind`.
- Clock skew between devices: ingest time is recorded alongside device time.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: System MUST track `last_seen` and the expected heartbeat interval for every device in `iot.device`.
- **FR-002**: System MUST run `device_health_sweep` at least every 5 min and transition health `ok → stale → offline`.
- **FR-003**: Alerts MUST have a severity, source device/zone, correlation id, state (`open`, `acked`, `resolved`) and a dedup key.
- **FR-004**: Critical alerts MUST escalate per the on-call schedule until acknowledged [NEEDS CLARIFICATION: on-call roster and contact methods].
- **FR-005**: Every event, action and alert transition MUST be written to EHDB with a correlation id (Constitution V).
- **FR-006**: System MUST expose pipeline metrics: events ingested/s, playbook duration, failures, NATS consumer lag.
- **FR-007**: A watchdog independent of NoETL MUST alert locally when NATS, Postgres or the noetl worker is unhealthy.
- **FR-008**: Notification credentials MUST use alias `notify_sms` (`gsm://<GCP_PROJECT>/iot-notify-sms`).
- **FR-009**: Metrics retention: raw readings 90 days, hourly rollups 2 years [NEEDS CLARIFICATION: confirm retention].

### Key Entities

- **DeviceHealth**: device id, last_seen, interval, state, battery, rssi/link quality.
- **Alert**: id, severity, dedup key, source, state, correlation id, ack user/time.
- **OnCallSchedule**: time windows → contact (alias reference, no PII in git).
- **Metric/Reading**: device, metric name, value, unit, timestamp (`iot.reading`).

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: An offline safety-critical sensor is alerted within 2 heartbeat intervals in 100% of drills.
- **SC-002**: Critical alerts reach a human within 60 s (p95) with the uplink up, and within 10 s locally.
- **SC-003**: Duplicate notifications for one condition are ≤ 1 per 10 min.
- **SC-004**: Pipeline outage drills (NATS down, worker down) are detected by the watchdog in 100% of runs.

## Assumptions

- Home Assistant provides local notification surfaces (panel, chime, siren).
- SMS/push uses a provider via `noetl` http tool [DRAFT: provider not chosen].
- Metrics are stored in Postgres first. A TSDB is optional later.
- Contact details live only in secrets/config outside git.
