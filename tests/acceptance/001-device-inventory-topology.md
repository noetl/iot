# Acceptance Tests: 001-device-inventory-topology

**Spec**: [specs/001-device-inventory-topology/spec.md](../../specs/001-device-inventory-topology/spec.md)

| ID | Spec ref | Preconditions | Simulated input | Expected result | Safety-critical |
|----|----------|---------------|-----------------|-----------------|-----------------|
| TC-001-01 | US1-AS1, FR-001, FR-008 | Empty `iot` schema | `config/devices.example.yaml` | All devices in `iot.device` with room/zone/VLAN/alias; load event with correlation id | No |
| TC-001-02 | US1-AS2, FR-002 | Empty schema | Inventory with one entry missing `room` and one with a literal secret value | Load rejected, error names both entries, zero rows written | No |
| TC-001-03 | US1-AS3, FR-003 | Example inventory loaded | Same device id with `room: room-2` instead of `room-1` | Row updated, room-change event logged | No |
| TC-001-04 | US2-AS1, FR-004 | Example inventory + links loaded | Topology generation run | Every device has path to edge box and exactly one VLAN | No |
| TC-001-05 | US2-AS2, FR-005 | Inventory loaded | Leak sensor declared on `guest` VLAN | Segmentation violation flagged | Yes |
| TC-001-06 | US3-AS1, FR-006, FR-007 | Leak sensor online | `tests/fixtures/events/sensor_heartbeat_missing.json` + sweep | Device `offline`, staff alert raised, event logged | Yes |
| TC-001-07 | US3-AS2, FR-006 | Sensor online | Heartbeat with `battery_pct: 15` | Device `degraded`, replace-battery task | No |
| TC-001-08 | US3-AS3, FR-006 | Device `offline` with open alert | Fresh heartbeat event | Device `online`, alert auto-resolved | Yes |
| TC-001-09 | Edge: cloud outage | Cloud-API device online | Vendor API unreachable (simulated) | State `cloud-unreachable`, not `offline` | No |
