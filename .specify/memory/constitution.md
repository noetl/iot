<!--
Sync Impact Report
- Version change: template → 1.0.0 (initial ratification)
- Principles added: I Safety-First, II Local-First, III Guest Privacy, IV Least Privilege & Secrets via gsm://,
  V Observable Everything, VI NoETL Playbooks as the Automation Layer, VII Test-First
- Sections added: Operational Constraints, Development Workflow & Quality Gates, Governance
- Templates: plan-template.md (Constitution Check reads gates from this file) ✅ no change needed;
  spec-template.md ✅; tasks-template.md ✅ (test tasks are mandatory here per Principle VII)
- Deferred TODOs: guest-data purge window (Principle III) [NEEDS CLARIFICATION]
-->

# Mount Shasta Ranch IoT Control Plane Constitution

## Core Principles

### I. Safety-First (NON-NEGOTIABLE)

Life-safety and property-safety outcomes (propane, water, fire/smoke, locks/egress) take precedence over
comfort, cost and convenience.

- Every safety function MUST have a fail-safe default: on loss of power, network or software, gas and water
  valves fail to (or stay) CLOSED, locks MUST never trap anyone inside (mechanical egress always works).
- Critical shutoffs MUST also work through hardware interlocks or Home Assistant–local automations that do not
  depend on NoETL, NATS, the internet or the cloud (defense in depth). NoETL adds orchestration, audit and
  notification; it is never the only path.
- Software MUST NOT auto-restore a valve after a safety shutoff. Gas: re-opening is a manual, on-site step after
  a supplier/technician check. Water: re-opening REQUIRES an explicit, audited human acknowledgement and all leak
  sensors dry; it may then be triggered remotely (spec 006).
- Guest-facing safety guidance always starts with: leave the area and call 911 (and the propane supplier for gas).

### II. Local-First

Core safety, access (locks) and comfort functions MUST keep working with the internet down.

- The on-prem edge box runs NATS, Home Assistant, NoETL (cli/worker), Postgres and the event log.
- Cloud services (vendor clouds, cloud mirror, LLMs) are optional enhancements with a documented degraded mode.
- Prefer local device protocols (Zigbee, Z-Wave, local HTTP/MQTT) over vendor clouds when both exist.

### III. Guest Privacy

- No cameras and no audio capture in guest rooms or bathrooms — ever. Cameras cover common/exterior areas
  only, with privacy masks over neighbouring windows/doors.
- Guests give explicit consent at check-in for any data use beyond the stay; house rules disclose all sensors.
- Collect minimal PII (stay window, room, contact handle for the stay, preferences). No ID document images are
  stored unless legally required [NEEDS CLARIFICATION: local requirements].
- Retention limits: guest PII purged N days after checkout [NEEDS CLARIFICATION: N, proposed 30];
  camera clips 30 days by default unless tied to an open incident; occupancy data aggregated after 90 days.

### IV. Least Privilege & Secrets via gsm://

- No secrets in git, ever: no passwords, tokens, lock codes, Wi-Fi keys, camera URLs with credentials, real
  IPs/MACs/SSIDs or addresses. Use placeholders (`<LOCK_FRONT_DOOR_ID>`, `192.0.2.x`, `aa:bb:cc:00:00:01`).
- Secrets are referenced only as `gsm://<GCP_PROJECT>/<secret>` through NoETL credential aliases
  (`NOETL_CREDENTIAL_<ALIAS>=gsm://...` / `noetl credential set`).
- Per-device / per-integration credentials with the minimum scope; guest access codes are time-boxed to the stay
  and stored only as hashes.
- Network segmentation: mgmt, iot, cameras and guest VLANs; guest Wi-Fi can never reach device VLANs.

### V. Observable Everything

- Every device event and every action (automated or human) is appended to the event log (EHDB) with a
  correlation id linking trigger → decision → action → notification.
- Device health (heartbeat, battery, signal) and system health are measured; missing heartbeats raise alerts.
- Alerts route to owner/staff by severity with acknowledgement tracking and escalation.

### VI. NoETL Playbooks as the Automation Layer

- All automations, integrations and workflows are versioned NoETL playbooks (`playbooks/`) and subscriptions
  (`subscriptions/`) in this repo, reviewed like code.
- HA-local safety automations are also kept in the repo (exported config) and reviewed the same way.
- No undocumented manual automations in vendor apps; if unavoidable, record them in the device inventory.

### VII. Test-First

- Acceptance scenarios in specs map to test cases in `tests/acceptance/` BEFORE implementation.
- Playbooks are tested with simulated device events (`tests/fixtures/events/`) via `noetl run --runtime local`.
- Safety failure drills (sensor offline, internet down, NATS down, false positive, valve stuck, power loss) are
  mandatory for every safety-critical feature and re-run before each release touching it.
- `python3 tests/check_repo.py` MUST pass on every PR.

## Operational Constraints

- Hardware: one on-prem edge box (DRAFT: mini PC class) on UPS; safety devices on battery or fail-closed valves.
- Integration path: devices → Zigbee/Z-Wave/Wi-Fi → Home Assistant / Zigbee2MQTT / vendor APIs → MQTT →
  NATS JetStream `IOT_EVENTS` → `noetl subscribe` → playbooks → Postgres (state) + EHDB (event log) →
  gateway / gui.
- Vendor-specific API details are DRAFT until verified against real hardware.
- CI is lightweight only (lint/schema/static checks). No heavy or multi-arch build jobs.

## Development Workflow & Quality Gates

- Spec-kit flow: constitution → specify → clarify → plan → tasks → analyze → implement.
- Branches `NNN-short-name`; every PR links an issue and a spec; tests land before or with implementation.
- Claude Code review required on every PR; safety-critical changes (labels `safety-critical`) require owner approval.
- Never force-push shared branches.

## Governance

This constitution supersedes other practices in this repo. Amendments are made by PR that updates this file,
the Sync Impact Report and dependent templates/docs. Changes to Principles I, III or IV, and any change to a
safety-critical feature, require explicit owner approval. Versioning is semantic: MAJOR for removed/redefined
principles, MINOR for added principles/sections, PATCH for clarifications. Every plan's Constitution Check
MUST evaluate all seven principles; violations are justified in Complexity Tracking or the plan is rejected.

**Version**: 1.0.0 | **Ratified**: 2026-12-09 | **Last Amended**: 2026-12-09
