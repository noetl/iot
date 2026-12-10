# Feature Specification: Video Cameras (Common & Exterior Areas)

**Feature Branch**: `009-video-cameras`

**Created**: 2026-12-09

**Status**: Draft

**Input**: User description: "map devices with network topology and video cameras to build a control plane of the bed and breakfast business"

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Exterior motion clips for the owner (Priority: P1)

PoE cameras cover only exterior and common areas (driveway, parking, entrances, barn, trailhead gate). They record to an on-prem Frigate NVR. When Frigate detects a person or vehicle, it publishes an event to `iot.events.camera.<device_id>`. NoETL logs the event and sends the owner a link to the clip.

**Why this priority**: Exterior awareness is the main security value. It also works without any guest-facing coverage.

**Independent Test**: Publish a simulated Frigate `camera` event to NATS. Verify that an `iot.event` row and an EHDB entry are created, and that a notification carrying a clip reference (not a stream URL) is sent.

**Acceptance Scenarios**:

1. **Given** camera `<CAMERA_DRIVEWAY_ID>` is online and armed, **When** Frigate reports a `person` detection, **Then** the event is stored with a correlation id and the owner gets a notification with a dashboard clip link within 30 s.
2. **Given** quiet hours are active and the detection is a `car` in the guest parking zone, **When** the event arrives, **Then** it is logged but no push notification is sent (digest only).

---

### User Story 2 - Privacy masking and placement guardrails (Priority: P1)

Every camera is registered in the inventory with a zone. The zone must be `exterior` or `common`. Each camera has privacy masks that cover guest-room windows and neighbouring property.

**Why this priority**: Constitution III (Guest Privacy) is non-negotiable. A misplaced camera is a legal and trust risk.

**Independent Test**: Run `tests/check_repo.py` together with an inventory validation against `config/devices.example.yaml`. A camera assigned to a `guest_room` or `bathroom` zone MUST fail validation.

**Acceptance Scenarios**:

1. **Given** a camera entry with zone type `guest_room`, **When** inventory validation runs, **Then** it fails with a privacy violation error.
2. **Given** a camera whose masks list is empty and whose field of view is tagged `faces_guest_windows`, **When** validation runs, **Then** it fails until a privacy mask is defined.
3. **Given** any camera, **When** its config is inspected, **Then** audio recording is disabled.

---

### User Story 3 - Retention and clip access audit (Priority: P2)

Clips are kept for 30 days by default and then purged automatically. When an incident is flagged, the owner can extend retention for specific clips. Every clip view or export is audited.

**Why this priority**: Retention limits and auditable access are required by Constitution III and V.

**Independent Test**: Seed clip metadata older than 30 days, run the retention sweep, and verify the clips are purged and the purge is logged.

**Acceptance Scenarios**:

1. **Given** clips older than 30 days without an incident hold, **When** the nightly retention sweep runs, **Then** they are deleted and a purge event is written to EHDB.
2. **Given** a clip linked to a `safety_incident`, **When** the sweep runs, **Then** the clip is retained until the hold is released.
3. **Given** staff user S opens a clip, **When** the view completes, **Then** an audit event records who viewed which clip and when.

### Edge Cases

- If the NVR is offline or its disk is full, a device-health alert is raised (see 010) and the cameras keep buffering locally where they can.
- If a camera falls off the camera VLAN or someone tampers with it (lens covered), a tamper/offline alert is raised.
- If the internet is down, recording and local viewing continue (Local-First) and remote notifications are queued.
- If a guest asks for footage of themselves, the request goes to the owner [NEEDS CLARIFICATION: legal policy for guest footage requests].
- The camera clock may drift from NTP. The event timestamp from the NVR is used, and drift above 5 s is flagged.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: System MUST allow cameras only in zones of type `exterior` or `common`, and MUST reject `guest_room` and `bathroom` zones.
- **FR-002**: Audio capture MUST be disabled on every camera.
- **FR-003**: System MUST ingest Frigate detection events (DRAFT: Frigate MQTT `frigate/events` bridged to NATS `iot.events.camera.<device_id>`) through `playbooks/ingest/device_event_ingest.yaml`.
- **FR-004**: Notifications MUST carry a dashboard clip link. Raw stream URLs MUST never be shared; stream URLs are referenced only as `<CAMERA_STREAM_URL>` resolved from gsm:// at runtime.
- **FR-005**: System MUST apply a default clip retention of 30 days, configurable per camera, with incident holds.
- **FR-006**: System MUST audit every clip view, export and retention change to EHDB with a correlation id.
- **FR-007**: Cameras MUST sit on an isolated camera VLAN with no internet egress except the NVR's allow-listed path [NEEDS CLARIFICATION: is a remote-view relay required?].
- **FR-008**: Each camera MUST have privacy masks defined wherever its view includes guest-room windows or neighbouring property.
- **FR-009**: Frigate API access MUST use credential alias `frigate_api` (`gsm://<GCP_PROJECT>/iot-frigate-api`).

### Key Entities

- **Camera**: an `iot.device` with `kind=camera`, a zone, a VLAN, privacy masks and a retention policy.
- **CameraEvent**: a detection (label, score, zone, clip ref, timestamp, correlation id) stored in `iot.event`.
- **ClipHold**: links a clip to a `safety_incident` so it is kept past retention.
- **ClipAccessAudit**: who accessed which clip, when, and why.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: 100% of registered cameras pass the zone and privacy-mask validation before activation.
- **SC-002**: Person-detection notifications arrive within 30 s (p95) on the local network.
- **SC-003**: 0 clips older than their retention without a hold remain after the nightly sweep.
- **SC-004**: 100% of clip views and exports have an audit record.

## Assumptions

- Frigate runs on the edge box or a dedicated NVR host. Cameras are PoE on a camera VLAN (DRAFT vendor choice).
- Object detection runs locally (Coral/GPU optional), with no cloud video analytics.
- Signage notifies guests of exterior recording [NEEDS CLARIFICATION: local signage/notice law].
- Clip storage is sized for 30 days of event-only recording.
