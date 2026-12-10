# Acceptance Tests: 014-owner-control-plane-dashboard

**Spec**: [specs/014-owner-control-plane-dashboard/spec.md](../../specs/014-owner-control-plane-dashboard/spec.md)

| ID | Spec ref | Preconditions | Simulated input | Expected result | Safety-critical |
|----|----------|---------------|-----------------|-----------------|-----------------|
| TC-014-01 | US1-AS1, FR-002 | Seeded devices in ok/stale/offline | Load map view | Each device in its zone with the correct health indicator | No |
| TC-014-02 | US1-AS2, FR-003 | Open critical alert | Owner clicks Acknowledge | Alert `acked`; EHDB audit with user + correlation id | Yes |
| TC-014-03 | US2-AS1, FR-006 | In-house stay in room 2 | Load rooms view | Occupancy, temp, setpoint, "code active"; no code or full PII | No |
| TC-014-04 | US2-AS2 | Stay checked out | Refresh rooms view | "vacant – eco", "code revoked" | No |
| TC-014-05 | US3-AS1, FR-004 | No incident | Set room 1 to 22 °C | HVAC playbook executed; result shows correlation id | No |
| TC-014-06 | US3-AS2, FR-005 | Active water-leak incident, valve closed | "Open valve" request without and with confirmed override | Blocked without override; allowed + audited with override | Yes |
| TC-014-07 | US3-AS3, FR-001 | Staff role session | Remote unlock request | Denied (403) and audited | Yes |
| TC-014-08 | US4-AS1, FR-007 | Replayed water-leak drill | Search by correlation id | Timeline: detection → valve close → alert → ack | No |
| TC-014-09 | US4-AS2, FR-008 | Inventory with network links | Open topology view | Devices grouped by VLAN mgmt/iot/cameras/guest with link status | No |
| TC-014-10 | FR-006, SC-003 | Any | Automated scan of API responses | No secrets, codes or raw stream URLs present | Yes |
| TC-014-11 | FR-009 | Uplink down | Load dashboard on LAN | Dashboard reachable and live | No |
