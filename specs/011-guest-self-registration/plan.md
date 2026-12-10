# Implementation Plan: Guest Self-Registration

**Branch**: `011-guest-self-registration` | **Date**: 2026-12-09 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `/specs/011-guest-self-registration/spec.md`

## Summary

A kiosk/QR web form posts to the NoETL gateway, which invokes `playbooks/guest/self_checkin.yaml` exposed by `noetl serve` (`metadata.expose`). The playbook validates the reservation, records consent, writes a minimal `iot.guest_stay`, requests a time-boxed code from the lock subsystem (003), stores the code hash, stores optional preferences and calls `apply_room_preferences` (002/012). A scheduled purge playbook enforces PII retention.

## Technical Context

**Language/Version**: NoETL playbook DSL `noetl.io/v2`, Python 3.11 in `python` steps, SQL

**Primary Dependencies**: `noetl serve` (MCP `/mcp`, `/api/agents/*`), NoETL gateway (auth, rate limit), lock integration via HA (`lock_api`, DRAFT), booking system API [NEEDS CLARIFICATION]

**Storage**: Postgres `iot.guest_stay`, `iot.access_code` (hashed), `iot.preference`; EHDB audit (no PII)

**Testing**: `noetl run --runtime local playbooks/guest/self_checkin.yaml --set booking_ref=<BOOKING_REF> ...`; fixture `tests/fixtures/events/checkin_request.json`; acceptance TC-011-xx

**Target Platform**: Edge box; kiosk tablet on guest VLAN reaching only the gateway

**Project Type**: Playbook + thin kiosk web UI (UI out of scope for this plan, DRAFT)

**Performance Goals**: Check-in end-to-end < 10 s server time

**Constraints**: Works offline with cached reservations; minimal PII; codes never stored or logged in plaintext

**Scale/Scope**: ~10 rooms, < 30 check-ins/day

## Constitution Check

| Principle | Status | Note |
|-----------|--------|------|
| I Safety-First | Pass | House rules include propane/fire safety; lockout fallback |
| II Local-First | Pass | Reservation cache on edge box; lock codes provisioned locally via HA |
| III Guest Privacy | Pass | Minimal PII, consent record, retention purge [NEEDS CLARIFICATION: N days] |
| IV Least Privilege & Secrets | Pass | Gateway token via gsm://; kiosk has only check-in scope; codes hashed |
| V Observable Everything | Pass | Each step logged with correlation id, PII-free |
| VI Playbooks as Automation | Pass | `self_checkin` and purge are playbooks |
| VII Test-First | Pass | TC-011-xx incl. offline lock and invalid booking |

## Architecture

```mermaid
sequenceDiagram
    participant G as Guest (QR / tablet)
    participant GW as NoETL gateway
    participant SV as noetl serve
    participant PB as self_checkin playbook
    participant DB as Postgres iot.*
    participant L as Lock via HA (003)
    participant H as apply_room_preferences
    G->>GW: booking ref + consent + prefs
    GW->>SV: authenticated, rate-limited call
    SV->>PB: run with workload
    PB->>DB: validate reservation (cache)
    alt invalid or declined
        PB-->>G: contact staff
        PB->>DB: event + staff notify
    else valid
        PB->>DB: insert guest_stay (minimal PII) + consent
        PB->>L: provision code (check-in to checkout)
        PB->>DB: store code hash + window
        PB->>H: apply preferences
        PB-->>G: show code once
    end
```

## Project Structure

### Documentation (this feature)

```text
specs/011-guest-self-registration/
├── spec.md
├── plan.md
├── research.md        # TODO: booking integration, ID check policy
└── tasks.md           # TODO
```

### Source Code (repository root)

```text
playbooks/guest/self_checkin.yaml
playbooks/hvac/apply_room_preferences.yaml
db/schema.sql                         # guest_stay, access_code, preference
config/credentials.example.md         # lock_api, ha_token, pg_iot aliases
tests/fixtures/events/checkin_request.json
tests/acceptance/011-guest-self-registration.md
```

**Structure Decision**: Business logic in playbooks; kiosk UI is a later separate feature/dir (`ui/kiosk/`, not yet created).

## Complexity Tracking

No violations.
