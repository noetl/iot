# noetl/iot — Mount Shasta Ranch control plane

Local-first IoT control plane for the Mount Shasta Ranch bed & breakfast, built on the
[NoETL](https://noetl.dev) ecosystem. It collects device data (MRCOOL mini-splits, Wi-Fi locks, motion,
propane/water leak sensors, windows, energy, cameras), maps devices onto the network topology, runs safety and
comfort automations as NoETL playbooks, lets guests self-register, and powers a concierge for ranch and
Mount Shasta outdoor guidance.

> **Safety disclaimer.** This software is a supplementary orchestration, audit and notification layer. It does
> **not** replace certified gas/smoke/CO detectors, hardware interlocks, code-compliant installations or
> emergency services. In an emergency: leave the area and **call 911** (for gas, also the propane supplier).
> All playbooks are **DRAFT** until verified against real devices.

## Architecture

```mermaid
flowchart LR
  subgraph Devices
    Z["Zigbee / Z-Wave sensors"] --- W["Wi-Fi devices (MRCOOL, locks, energy)"] --- C["PoE cameras"]
  end
  Z --> HA["Home Assistant + Zigbee2MQTT"]
  W --> HA
  C --> F["Frigate NVR"]
  HA -->|MQTT| N["NATS JetStream IOT_EVENTS"]
  F -->|MQTT| N
  N --> S["noetl subscribe"]
  S --> P["NoETL playbooks"]
  P --> PG[("Postgres state")]
  P --> E[("EHDB event log")]
  P -->|"REST / MQTT commands"| HA
  PG --> G["NoETL gateway + gui dashboard"]
  SV["noetl serve (MCP / agents)"] --> P
  K["Guest tablet / concierge robot"] --> SV
  HA -. "HA-local safety automations (no NoETL dependency)" .-> HA
```

Details: [docs/architecture.md](docs/architecture.md). Principles: [constitution](.specify/memory/constitution.md).

## Repo layout

| Path | Contents |
|------|----------|
| `.specify/` | spec-kit scaffold + `memory/constitution.md` |
| `specs/NNN-name/` | feature specs (and plans/tasks for MVP features) |
| `playbooks/` | NoETL playbooks (DRAFT): ingest, safety, hvac, guest, inventory, concierge |
| `subscriptions/` | `noetl subscribe` specs (NATS → playbooks) |
| `config/` | `devices.example.yaml` inventory template, credential alias table (no values) |
| `db/schema.sql` | DRAFT Postgres schema `iot` |
| `docs/` | architecture |
| `tests/` | strategy, acceptance tables, fixtures, `check_repo.py` (static checks), `playbooks/` + `run_local.sh` (playbook-native tests) |

## Quick start (spec-kit)

```bash
python3 -m pip install pyyaml && python3 tests/check_repo.py   # static repo/secret checks, must print OK
bash tests/run_local.sh                                        # spec 001 playbook tests (noetl >= 9.19, no DB/network)
# In Claude Code:
/speckit-specify <feature description>   # new specs/NNN-name/spec.md
/speckit-clarify → /speckit-plan → /speckit-tasks → /speckit-analyze → /speckit-implement
# Run a playbook locally against a fixture (DRAFT):
noetl run playbooks/safety/water_leak_response.yaml --runtime local --set payload='{"water_leak": true}'
```

### Device inventory & topology (spec 001)

Implemented directly as NoETL playbooks (`kind: rhai` logic, `kind: shell`/`yq` to read YAML/JSON, `kind: sink` to
write output files) that run with the local runtime; no Python package. Requires the **noetl CLI >= 9.19** and
mikefarah `yq` v4. Output goes to `.noetl/out/` (git-ignored; `out_dir` must be a relative path under `.noetl/` and
must still be under the working directory's real `.noetl/` after symlinks are resolved — a symlinked `.noetl`, a
symlink in `out_dir` or a symlinked output file is refused); nothing touches a database unless `--set apply=true` is
passed on the edge box, and an apply is refused before anything runs unless it also has `--set mode=edge`, a real
inventory (a regular file directly in the real `config/` after resolving symlinks, not `config/devices.example.yaml`,
not a test fixture and not a byte copy of one), `--set confirm_apply=apply-to-edge-db` and, for the sweep, no event
files (`events_dir`/`event_files` empty: an apply reads the previous health, open alerts/tasks and the latest
observation per device from Postgres — DRAFT, not yet run against a database) and the system clock (no `now`).
Event subscriptions dispatch `playbooks/ingest/device_event_ingest_subscribe.yaml` (DRAFT), which hard-codes
`apply: "true"` after binding the message fields, so no message field can switch persistence on or off; a plain
`noetl run` of `device_event_ingest.yaml` stays normalize-only. Propane severity comes only from the trusted
`propane_warn_ppm` (500) / `propane_critical_ppm` (1000) in the ingest playbook (the same values as
`propane_leak_response.yaml`); an event's own `alarm_ppm` / threshold fields are ignored. A malformed propane / leak
event (payload not an object, `ppm` missing / not a finite number, `water_leak` not a boolean) is rejected as
**critical** and raises a `malformed_safety_event` alert — it is never downgraded to info. A *valid* alarm (propane
≥ 500 ppm or `water_leak: true`) whose timestamp is invalid or more than 300 s in the future is still dispatched to
the safety response (clock skew never blocks a shutoff); only the device-state update is rejected, logged as critical
with a `safety_event_rejected` alert. The response runs in its own `noetl run` process: if it fails, returns an error
or a non-ok result, a critical `safety_dispatch_failed` event + alert is recorded and the event is still persisted
(review r8; the response playbooks themselves await their noetl 9.20 refactor under #22). Review r9: the response
process is bounded by `dispatch_timeout_s` (trusted workload value, default 60 s, 1..600; a portable perl / bash
watchdog terminates its whole process group — reason `timed out`), only an allowlisted result counts as success
(status ok / success / succeeded / completed / closed / dispatched; `warning`, `partial`, `valve_unverified`, … are
failures), and the failure record is written in the SAME database transaction as the event / state update or the
critical rejection. Generated SQL / JSON / Mermaid never pass through a shell command line (Linux allows 128 KiB
per argument), and paths that reach a shell (`inventory`, `events_dir`, `event_files`; also `out_dir`) must match
`[A-Za-z0-9_./-]`.

```bash
# validate + segmentation + idempotent upsert SQL (.noetl/out/inventory_load.sql) + topology.{json,mmd}
noetl run playbooks/inventory/inventory_load.yaml --runtime local --set inventory=config/devices.example.yaml
noetl run playbooks/inventory/inventory_validate.yaml --runtime local --set inventory=config/devices.example.yaml
noetl run playbooks/inventory/topology_check.yaml --runtime local --set inventory=config/devices.example.yaml
# health from event files (fixtures) at a given time -> .noetl/out/health_sweep.sql
noetl run playbooks/inventory/device_health_sweep.yaml --runtime local \
  --set inventory=tests/fixtures/inventory/health_small.yaml --set events_dir=tests/fixtures/events \
  --set now=2026-12-09T04:15:00Z
bash tests/run_local.sh            # dsl validate --strict + the spec 001 suite, PASS/FAIL per case
```

Add `--json` to `noetl run` to see every step result. An invalid inventory fails the run (exit 1) with errors that
name the entry but never echo the value, and no SQL is written — this includes `device_health_sweep.yaml` (review r10:
step `reject_invalid`; nothing evaluated, written, applied or notified). The real inventory (`config/devices.yaml`) stays on
the edge box and is validated with `--set mode=edge`. Format:
[data-model.md](specs/001-device-inventory-topology/data-model.md). Device entries follow an explicit schema (review
r11): a key that is not a documented device field is rejected (`unknown field '<key>'`); device-specific extras go in
`attributes` (scalar values only; in guest rooms only the documented guest-room keys), capture fields
(`stream_url`, `fov_tags`, `privacy_masks`, `retention_days`, ...) only on capture devices, SSID fields only on access
points / routers. Literal credentials in URL query parameters / fragments (`?token=` with a value other than a `<TOKEN>` placeholder) are rejected in both modes,
raw IPv6 addresses in git mode (2001:db8::/32 allowed). Review r12: secret names are matched in any letter case
(`ToKeN`, `aPiKeY`), a placeholder must be the whole value (`<TOKEN>suffix` is a literal), a `user:password@` in any
URL authority (also scheme-relative `//…`) is rejected, and `ha_entity_id` must be a valid Home Assistant entity id —
a `camera.*` / `image.*` / `stt.*` / `assist_satellite.*` id makes the device a capture device (blocked in guest
rooms). Inbound event payloads are limited to 65,536 UTF-8 bytes. Review r13: in git mode every URL HOST (`scheme://` and
scheme-relative `//` authorities in any value, list or map, plus bare `*_host` fields) must itself be a placeholder or a
documentation-reserved name / address (example.com, `*.example`, `*.invalid`, `*.test`, RFC 5737, 2001:db8::/32,
loopback) — a `<TOKEN>` in the query no longer exempts the host; query parameter names are form-decoded
(`access+token`, `api%2Bkey`).

Health policy (`health_policy` in the inventory, each field overridable per run with `--set <field>=<value>`):
`default_window_minutes` (60), `safety_critical_window_minutes` (15), `window_minutes_by_type` (positive minutes;
override with a JSON map, e.g. `--set window_minutes_by_type='{"water_leak": 10}'`, merged over the inventory map),
`low_battery_pct` (20, in (0, 100]), `new_device_grace_minutes` (1440 — proposed default; owner decision 2026-12-11: tunable, 0 disables). Within
the grace period a never-seen device is reported `unmonitored` instead of `offline` (no alert); its registration time
is its `install_date` (00:00 UTC) or, for devices without one, the sweep input `--set registered_at='{"<device_id>":
"<ISO-8601>"}'`.

Timestamps (`ts`, `now`, `last_seen_at`) must be RFC 3339 (`2026-12-09T04:10:00Z`, offsets and fractions allowed);
events are folded in parsed-time order, and an event or observation more than 5 minutes after `now` (or an
unparseable one) is ignored by the sweep and rejected by ingest. Local event input is bounded: the newest
`max_event_files` (1000) files and at most `max_events` (10000) events are used; the counts are reported in
`event_input`.

See [CONTRIBUTING.md](CONTRIBUTING.md) and [AGENTS.md](AGENTS.md).

## Specs

| # | Spec | Milestone |
|---|------|-----------|
| 001 | [Device inventory & network topology](specs/001-device-inventory-topology/spec.md) | M0 |
| 002 | [MRCOOL HVAC](specs/002-mrcool-hvac/spec.md) | M2 |
| 003 | [Smart locks & guest access](specs/003-smart-locks-guest-access/spec.md) | M4 |
| 004 | [Motion & occupancy](specs/004-motion-occupancy/spec.md) | M2 |
| 005 | [Propane leak safety](specs/005-propane-leak-safety/spec.md) | M1 |
| 006 | [Water leak safety](specs/006-water-leak-safety/spec.md) | M1 |
| 007 | [Window control](specs/007-window-control/spec.md) | M2 |
| 008 | [Energy metering](specs/008-energy-metering/spec.md) | M2 |
| 009 | [Video cameras](specs/009-video-cameras/spec.md) | M4 |
| 010 | [Observability & alerting](specs/010-observability-alerting/spec.md) | M0 |
| 011 | [Guest self-registration](specs/011-guest-self-registration/spec.md) | M3 |
| 012 | [Guest comfort automations](specs/012-guest-comfort-automations/spec.md) | M2 |
| 013 | [Concierge robot](specs/013-concierge-robot/spec.md) | M5 |
| 014 | [Owner control plane dashboard](specs/014-owner-control-plane-dashboard/spec.md) | M0 (skeleton) |

Tracking: development in [GitHub Issues](https://github.com/noetl/iot/issues) (one issue per user story,
labels `use-case/<short>`, `mvp`, `safety-critical`); documentation in the [wiki](https://github.com/noetl/iot/wiki)
(operator/owner-facing guide).

## License

This project is licensed under the [Apache License, Version 2.0](LICENSE). The license text is the standard Apache-2.0
text, the same as in [noetl/cli](https://github.com/noetl/cli/blob/main/LICENSE).
