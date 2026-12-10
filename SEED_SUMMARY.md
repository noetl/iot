# Seed Summary — noetl/iot

Seeded 2026-12-09 on top of the spec-kit 1.5.1.dev0 scaffold. The scaffold files (`.specify/templates`,
`.specify/scripts`, `.claude/skills`, manifests) were left unchanged. Everything here is **DRAFT** and has not
been tested against real devices. `python3 tests/check_repo.py` → OK.

## Specs, milestones, labels

| # | Title | Summary | Milestone | Labels |
|---|-------|---------|-----------|--------|
| 001 | Device Inventory & Network Topology | Every device mapped to a room/zone, VLAN and network link, with heartbeat/battery health | M0 Spec & inventory | `use-case/inventory`, `mvp` |
| 002 | MRCOOL Mini-Split HVAC | Per-room mini-split telemetry and setpoint/mode control within bounds | M2 Comfort & HVAC | `use-case/hvac`, `mvp` |
| 003 | Smart Locks & Guest Access | Time-boxed, hashed guest codes tied to reservations, with audit and a lockout fallback | M4 Security & cameras | `use-case/locks`, `safety-critical` |
| 004 | Motion & Occupancy | Rooms marked occupied/vacant, energy-saving setbacks, after-hours intrusion alerts | M2 Comfort & HVAC | `use-case/occupancy` |
| 005 | Propane Leak Safety | Detection → gas shutoff → ventilation → alarm → staff/911 escalation; manual re-open only | M1 Safety (leaks) | `use-case/propane`, `mvp`, `safety-critical` |
| 006 | Water Leak Safety | Leak sensors → automatic main-valve shutoff, freeze protection, re-open after ack | M1 Safety (leaks) | `use-case/water`, `mvp`, `safety-critical` |
| 007 | Window Control | Contact sensing and actuator open/close, with HVAC/rain/wind/smoke interlocks | M2 Comfort & HVAC | `use-case/windows`, `safety-critical` |
| 008 | Energy Metering | Circuit-level usage, per-room/occupancy cost, anomaly alerts | M2 Comfort & HVAC | `use-case/energy` |
| 009 | Video Cameras | Common/exterior cameras only, motion clips, privacy masks, 30-day retention | M4 Security & cameras | `use-case/cameras` |
| 010 | Observability & Alerting | Metrics pipeline, device health, severity-routed alerts with ack/escalation | M0 Spec & inventory | `use-case/observability` |
| 011 | Guest Self-Registration | QR/tablet check-in with consent, house-rules ack, preferences and code issuance | M3 Guest self-registration | `use-case/guest-registration`, `mvp` |
| 012 | Guest Comfort Automations | Preferences, welcome scene, quiet hours, checkout reset | M2 Comfort & HVAC | `use-case/comfort` |
| 013 | Concierge Robot | `noetl serve` agent for ranch FAQ and Mount Shasta outdoor options, with escalation to staff; hardware TBD | M5 Concierge robot | `use-case/concierge` |
| 014 | Owner Control Plane Dashboard | Live map, alerts, rooms, reservations, device controls and audit (gui + gateway) | M0 (skeleton) → later | `use-case/dashboard` |

The milestones are as briefed, with no changes. Spec 014 starts as a skeleton in M0 and grows with each later milestone.

## Files created

- **Governance**: `.specify/memory/constitution.md` (v1.0.0), `README.md`, `CONTRIBUTING.md`, `AGENTS.md`, `CLAUDE.md`,
  `.gitignore`, `SEED_SUMMARY.md`
- **GitHub**: `ci/check.yml` (the check workflow, kept here until #15 moves it to `.github/workflows/check.yml`; the seeding tokens lacked the `workflow` scope), `ci/README.md`, `.github/ISSUE_TEMPLATE/feature.md`, `.github/ISSUE_TEMPLATE/safety.md`,
  `.github/pull_request_template.md`
- **Specs**: `specs/0NN-*/spec.md` ×14. Plans for 001, 002, 005, 006 and 011. Tasks for 005 and 006.
- **Docs**: `docs/architecture.md`
- **Playbooks** (DRAFT): `playbooks/ingest/device_event_ingest.yaml`, `playbooks/safety/water_leak_response.yaml`,
  `playbooks/safety/propane_leak_response.yaml`, `playbooks/hvac/apply_room_preferences.yaml`,
  `playbooks/guest/self_checkin.yaml`, `playbooks/inventory/device_health_sweep.yaml`,
  `playbooks/concierge/concierge_answer.yaml`
- **Subscriptions**: `subscriptions/iot_events.yaml`, `subscriptions/leak_safety.yaml`
- **Config / DB**: `config/devices.example.yaml`, `config/credentials.example.md`, `db/schema.sql`
- **Tests**: `tests/README.md`, `tests/check_repo.py`, `tests/acceptance/0NN-*.md` ×14,
  `tests/fixtures/events/{water_leak_detected,propane_ppm_high,sensor_heartbeat_missing,motion_detected,hvac_telemetry,checkin_request,window_contact_open,energy_reading}.json`
- **Wiki**: [noetl/iot/wiki](https://github.com/noetl/iot/wiki) seeded with Home, Architecture, Device-Inventory, Use-Cases, Testing, Spec-Kit-Workflow, Safety-Runbook, _Sidebar (the in-repo `wiki-seed/` copy was removed after the wiki was seeded)

## Open items for the owner

- How many days after checkout to purge guest PII (proposed 30), and whether ID verification is needed.
- Choice of lock vendor, and the MRCOOL control path (local/IR vs. the unofficial cloud).
- Which booking/PMS system is the reservation source. Who the SMS/voice notification provider is.
- Whether the water main may be re-opened remotely after a human ack (allowed by spec 006 and the constitution).
  Gas is re-opened manually on site only.
- Planned follow-up files: `subscriptions/propane_safety.yaml` (005 T007), `playbooks/inventory/inventory_load.yaml`
  (001), the water valve re-open playbook (006 T016), a PII purge playbook (011), and HA-local automation exports in `config/ha/`.
- Concierge robot hardware.
