# Feature Specification: Device Inventory & Network Topology

**Feature Branch**: `001-device-inventory-topology`

**Created**: 2026-12-09

**Status**: Draft

**Input**: User description: "map devices with network topology and video cameras to build a control plane of the bed and breakfast business"

## Clarifications

### Session 2026-12-10 (owner decisions)

- Q: Default heartbeat window per device class (FR-007)? → A: 15 min for safety-critical devices (leak, propane, etc.), 60 min for all other devices; both stay configurable (`health_policy`, per-device `heartbeat_window_minutes`).
- Q: Keep the extra health states beyond FR-006's four? → A: Yes: `unreachable-via-parent` (an upstream node such as a Zigbee coordinator is offline) and `unmonitored` (no heartbeat source yet) are kept.
- Q: What happens to a device removed from the inventory file? → A: It is deactivated (`active = false`, history kept), never deleted.
- Q: Does a segmentation finding block the inventory load? → A: A safety-critical device on the guest VLAN raises an alert to staff but does not block the load; a camera (or other capture device) in a guest room blocks the load (validation error, nothing written).
- Q: Which devices are cloud-dependent? → A: No full list yet. Assume only the MRCOOL mini-splits (MRCOOL cloud) and the locks (lock vendor cloud) are cloud-dependent; revisit once the real inventory (#18) is filled in.

### Session 2026-12-11 (owner decisions)

- Q: When no correlation id is passed in, may the playbooks derive one (`load-` / `sweep-` / `ingest-` + sha256 prefix)? → A: Yes, derived correlation ids are fine.
- Q: In edge mode, may the git-ignored `.noetl/out/topology.json` contain the real IPs/MACs of `config/devices.yaml`? → A: Yes, fine (it stays on the edge box; git mode still rejects real network data).
- Q: A newly added device has no heartbeat yet: grace period before the first sweep marks it offline, or a commissioning check? → A: Grace period, tunable in the health policy (`health_policy.new_device_grace_minutes`, 0 disables). The owner gave no number: 1440 min (24 h) is the proposed default. A never-seen device inside the grace period is reported `unmonitored` with a "new device" reason and raises no offline alert; registration time = `install_date` 00:00 UTC, else the `registered_at` sweep input (later fed from the `device_added` event); unknown registration time = no grace. A device that has been seen and then goes silent is never covered by the grace period.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Register every device with room/zone (Priority: P1)

The owner keeps one authoritative inventory of every IoT device (sensor, lock, valve, mini-split, camera, meter, edge box), each assigned to a room and zone, with protocol, vendor, safety class and credential alias (never the secret itself).

**Why this priority**: Every other feature (leak safety, HVAC, locks) resolves devices and rooms from this inventory; nothing can be automated without it.

**Independent Test**: Load `config/devices.example.yaml` into the `iot` schema via playbook and query devices per room; delivers a usable asset register on its own.

**Acceptance Scenarios**:

1. **Given** an empty inventory, **When** the owner loads `config/devices.example.yaml`, **Then** every device appears in `iot.device` with room, zone, protocol, safety class and credential alias, and a load event is logged with a correlation id.
2. **Given** a device entry with a missing room or a literal secret value, **When** the inventory is loaded, **Then** the load is rejected with a validation error naming the entry and no partial rows are written.
3. **Given** an existing inventory, **When** a device is re-loaded with a changed room, **Then** the device row is updated (upsert by device id) and the change is recorded in the event log.

---

### User Story 2 - Network topology map with VLANs (Priority: P1)

The owner sees how each device connects (switch port / AP / Zigbee or Z-Wave coordinator / hub / cloud), which VLAN (mgmt, iot, cameras, guest) it sits on, and which hops a command crosses.

**Why this priority**: Troubleshooting and security segmentation (guest VLAN isolated from iot/cameras) depend on knowing the topology.

**Independent Test**: Render topology from `iot.network_link` for the example inventory and verify every device has a path to the edge box and a VLAN.

**Acceptance Scenarios**:

1. **Given** the example inventory with links, **When** the topology is generated, **Then** every device has a path to the edge box and is tagged with exactly one VLAN.
2. **Given** a device declared on the guest VLAN with a safety class of `safety-critical`, **When** topology validation runs, **Then** it is flagged as a segmentation violation.

---

### User Story 3 - Device health status (Priority: P2)

A scheduled health sweep marks each device online / degraded / offline from heartbeats, battery and last-seen time, and raises alerts for safety-critical devices that go silent.

**Why this priority**: A silent leak or propane sensor is a hidden safety gap; health is the base for alerting (010).

**Independent Test**: Run `playbooks/inventory/device_health_sweep.yaml` locally with `tests/fixtures/events/sensor_heartbeat_missing.json`; verify state transition and alert.

**Acceptance Scenarios**:

1. **Given** a safety-critical leak sensor last seen beyond its heartbeat window, **When** the health sweep runs, **Then** it is marked `offline`, an alert is raised to staff, and an event is logged.
2. **Given** a battery-powered sensor reporting battery below 20%, **When** the sweep runs, **Then** it is marked `degraded` with a "replace battery" task.
3. **Given** an offline device that reports a heartbeat again, **When** the next sweep runs, **Then** it returns to `online` and the alert is auto-resolved.

---

### Edge Cases

- Device moved between rooms: history keeps prior room assignment via event log.
- Duplicate device ids or duplicate MAC placeholders in the inventory file: rejected.
- Zigbee device whose coordinator is offline: devices are shown as "unreachable via parent", not individually failed.
- Cloud-only devices (e.g. vendor API) during internet outage: marked `cloud-unreachable`, distinct from offline. Currently assumed to be only MRCOOL and the lock vendor (see Clarifications).
- Real network data (IP/MAC/SSID) must never be committed; real values live only in the edge box config outside git.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: System MUST store each device with id, type, vendor/model, room, zone, protocol (zigbee, zwave, wifi, poe, wired), VLAN, safety class, credential alias, and install date.
- **FR-002**: System MUST validate inventory input (required fields, unique ids, no literal secrets, placeholder-only network data in git) before writing.
- **FR-003**: System MUST model rooms and zones (guest rooms, kitchen, common-room, utility, exterior) and allow device-to-room assignment changes with history. Devices removed from the inventory are deactivated, never deleted.
- **FR-004**: System MUST record network links (device → parent: switch port, AP, coordinator, hub, cloud) with VLAN tags.
- **FR-005**: System MUST flag segmentation violations (safety-critical or camera devices on the guest VLAN; guest VLAN reaching mgmt). Violations are logged and alerted to staff but do not block the inventory load; a camera in a guest room is a validation error that rejects the load (Constitution III).
- **FR-006**: System MUST compute device health (online, degraded, offline, cloud-unreachable, plus unreachable-via-parent and unmonitored) from heartbeats, battery and last-seen.
- **FR-007**: System MUST alert staff when a safety-critical device is offline longer than its heartbeat window. Default windows: 15 min for safety-critical devices (leak, propane, etc.), 60 min for all others; configurable per device class and per device.
- **FR-008**: System MUST log every inventory change and health transition to EHDB with a correlation id.
- **FR-009**: System MUST expose inventory and topology for the dashboard (014).

### Key Entities

- **Device**: Physical/virtual endpoint; id, type, vendor/model, protocol, VLAN, safety class, credential alias, health, last seen.
- **Room**: Bookable guest room or common space; belongs to a zone.
- **Zone**: Grouping of rooms (guest wing, common, utility, exterior).
- **Network Link**: Edge from device to parent (switch/AP/coordinator/hub/cloud), with VLAN and medium.
- **Health State**: Current health and transition history of a device.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: 100% of installed devices are in the inventory with room, zone and VLAN before go-live of any automation.
- **SC-002**: A safety-critical device going silent is detected and alerted within its heartbeat window + 5 minutes.
- **SC-003**: Owner can locate any device (room + network path) from the dashboard in under 30 seconds.
- **SC-004**: Zero real IPs, MACs, SSIDs or secrets committed (enforced by `tests/check_repo.py`).

## Assumptions

- A single on-prem edge box hosts NATS, Home Assistant, Postgres and noetl worker.
- Four VLANs exist or will be created: mgmt, iot, cameras, guest.
- Inventory is maintained as YAML in a private, non-committed config derived from `config/devices.example.yaml`.
- Topology is declared (from inventory) initially; auto-discovery (LLDP/ARP/Zigbee map) is a later enhancement [NEEDS CLARIFICATION].
