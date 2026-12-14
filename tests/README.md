# Test Strategy

Constitution VII (Test-First): acceptance scenarios → test cases here **before** implementation. Safety failure
drills are mandatory for safety-critical features (003, 005, 006, 007).

## Levels

| Level | What | How | Where |
|-------|------|-----|-------|
| L0 Schema / lint | YAML validity, playbook/subscription shape, `next` targets, spec sections, secret & real-data scan | `python3 tests/check_repo.py` (CI on every PR) | `tests/check_repo.py` |
| L1 Playbook (local runtime) | Spec 001 playbooks (inventory validation, topology/segmentation, health, SQL generation, ingest normalization) run with `noetl run --runtime local` against fixtures and asserted in rhai — no DB, network or Python | `bash tests/run_local.sh` (noetl CLI >= 9.19 + yq v4): `noetl dsl validate --strict` on each playbook, then `tests/playbooks/spec001_suite.yaml`, PASS/FAIL per case | `tests/playbooks/`, `tests/fixtures/` |
| L1 Playbook (other specs) | Each playbook against simulated device events, Postgres test DB, HA mocked | `noetl run playbooks/safety/water_leak_response.yaml --runtime local --set ha_url=http://127.0.0.1:18123 --set payload='{"water_leak": true}'` | `tests/fixtures/events/*.json` (DRAFT) |
| L2 Integration | Fixture published to NATS (`IOT_EVENTS`) → `noetl subscribe` → playbook → HA **test instance** + Postgres; assert DB rows, EHDB events, HA service calls | `nats pub iot.events.leak.leak_kitchen_01 "$(cat tests/fixtures/events/water_leak_detected.json)"` | `tests/integration/` (DRAFT) |
| L3 Acceptance | One table per spec; each TC maps to a spec scenario (USn-ASm) and FR | Manual + scripted on the edge box staging stack | `tests/acceptance/NNN-*.md` |
| L4 Safety drills | Fault injection on staging (and periodically on site, owner present) | Runbook-driven; results logged as incidents with `drill=true` | `tests/drills/` (DRAFT), wiki Safety-Runbook |

## Safety failure drills (required for 005/006, recommended for 003/007)

| Drill | Injection | Expected |
|-------|-----------|----------|
| Sensor offline | Stop sensor heartbeat (`sensor_heartbeat_missing.json`) | Health alert within the safety threshold (15 min); device marked degraded |
| Internet down | Block WAN on edge box | HA-local shutoff still closes valve; notifications queue and flush on recovery; locks keep working |
| NATS down | Stop NATS | HA-local automations still act; NoETL catches up from JetStream on restart, no lost events |
| False positive | Leak event then cleared within seconds | Valve still closes (fail-safe); incident shows "false positive" after human review; no auto re-open |
| Valve stuck | Mock valve stays `open` | Incident status `valve_unverified`; escalation to owner; guidance to close manual valve |
| Power loss | Cut edge box power (UPS test) | Valves fail closed/stay closed; system recovers; event gap recorded |

## Fixtures

`tests/fixtures/events/` — placeholder device ids only (see `config/devices.example.yaml`):
`water_leak_detected`, `propane_ppm_high`, `sensor_heartbeat_missing`, `sensor_heartbeat_ok`, `sensor_battery_low`,
`coordinator_heartbeat_missing`, `cloud_unreachable`, `motion_detected`, `hvac_telemetry`, `checkin_request`,
`window_contact_open`, `energy_reading`; spec 001 health cases also use `coordinator_heartbeat_ok`,
`hvac_heartbeat_ok`, `leak_heartbeat_25min_ago`, `window_heartbeat_25min_ago`, `motion_battery_ok`,
`new_device_heartbeat_ok`.

`tests/fixtures/inventory/` — spec 001 inventories: `valid_minimal`, `health_small` (health cases),
`health_new_device` (new-device grace period, TC-001-25: `health_policy.new_device_grace_minutes`; the suite's `prep`
step derives `.noetl/test/grace_{0,-5,sixty,true,absent}.yaml` from its policy line), `invalid_*`
(missing room, literal secret, secret-named keys incl. camelCase / run-together `*pass` / radio keys / unknown
section, secrets in `vlan_routes` + `health_policy` and control characters (`invalid_routes_policy_control`),
duplicate id, duplicate MAC, bad references, real network data, camera in guest room, impossible `install_date`
calendar dates and year 0000 (`invalid_install_date`), device-level `trunk_vlans` on end devices
(`invalid_device_trunk_vlans`), own vlan contradicting the access link / end-device trunks
(`invalid_link_vlan_contradiction`)) and `violation_*` (segmentation, incl. `violation_link_vlan_guest`: effective
VLAN taken from the access link), `invalid_capture_container_probe` / `invalid_capture_containers` (review r10:
bare capture containers such as `camera: {url: ...}` at any depth, in maps and lists), `valid_guest_motion_recording_interval`
/ `valid_capture_lookalikes` / `invalid_capture_recording` (review r10: generic recording settings and look-alike keys
are not capture evidence, media recording keys are), `invalid_capture_probe` / `invalid_capture_fields` (review r9: capture evidence
from capture-specific fields such as `stream_url`, `fov_tags`, `privacy_masks`, `camera_*` keys or an `rtsp://` value,
whatever the device_type), `ssid_collections` (SSIDs inside lists / maps; the suite's `prep` step derives
`.noetl/test/ssid_collections_real.yaml` with real-looking SSIDs built at run time) and `ssid_context_keys` (review
r9: VLAN names / band ids allowed as keys only directly under `ssid_by_vlan` / `ssid_by_band`; `prep` substitutes
misplaced keys into `.noetl/test/ssid_context_keys_real.yaml`). Review r11 (Codex PR #23 round 8):
`invalid_capture_semantic_probes` (the four exact Codex probes — `capture`, `capture_video`, `media_capture`,
`recording: {codec, path}` on guest-room motion sensors), `invalid_device_schema` / `valid_device_schema` (the explicit
device schema: unknown fields, mistyped schema fields, `attributes` rules, guest-room attribute keys, Wi-Fi fields,
`audio_alarm`, capture fields allowed only on capture devices), `url_query_secrets` (credentials in URL query
parameters / fragments; `prep` turns every `<QS_...>` placeholder into a short literal in
`.noetl/test/url_query_secrets_real.yaml`) and `ipv6_guard` (raw IPv6 in attributes; `prep` substitutes the
`__V6_*__` tokens into `.noetl/test/ipv6_guard_real.yaml`). Review r12 (Codex PR #23 round 9): `invalid_ha_entity_probe`
(the exact Codex probe — a guest-room motion sensor with `ha_entity_id: camera.room_1`), `invalid_ha_entity_ids` /
`valid_ha_entity_ids` (HA capture domains camera / image / stt / assist_satellite, type/domain consistency, malformed
ids; ordinary domains and declared capture devices stay valid) and `secret_bypass_probes` (`prep` turns its
`__SBK_n__` / `<SB_...>` markers into mixed-case secret names, incomplete placeholders and URLs with a literal password
in the authority in `.noetl/test/secret_bypass_probes_real.yaml`; the committed template is valid). Review r13 (Codex
PR #23 round 10): `url_host_probes` (`prep` turns its `<UH_n>` markers into URLs / host values with a real-looking HOST —
the two exact Codex probes `https://<real>/live?token=<TOKEN>` and `//<real>/live`, http / rtsp / ws / upper-case
schemes, a port, placeholder userinfo, a ULA IPv6 literal, query / fragment / path placeholders, a second authority in
text, a list item, a nested map value, a bare `api_host`, reserved-name look-alikes — and `<QN_VALUE>` into a short
literal behind form-encoded parameter names `api+key`, `api%2Bkey`, `api%20key`, `access+token`, ...; written to
`.noetl/test/url_host_probes_real.yaml`; the committed template, with every allowed host form, is valid in git mode). The `mbp` step builds
multibyte payloads (17,000 emoji; exactly 65,536 / 65,537 UTF-8 bytes of 2-, 3- and 4-byte characters; > 64 KiB
alarm metadata) for the UTF-8 byte-limit cases. Ingest safety cases (trusted
propane thresholds, malformed propane / leak payloads, valid alarms with invalid / future timestamps) pass their
payloads inline in the suite. The ~60-device inventory for the large-SQL case is generated by the suite's `nested` step into
`.noetl/test/big_inventory.yaml` (never committed). Fixtures that need
"real-looking" IPs/MACs contain `@@REAL_LOOKING_*@@` tokens which the suite's `prep` step replaces at run time with
values built by shell arithmetic into `.noetl/test/` (git-ignored) — so `tests/check_repo.py` never finds a
real-looking value in git.

## Running locally

```bash
python3 tests/check_repo.py      # L0 static checks (YAML, playbook shape, secrets/real data, no spec 001 Python), must print OK
bash tests/run_local.sh          # L1 spec 001: dsl validate --strict + tests/playbooks/spec001_suite.yaml
NOETL=/path/to/noetl bash tests/run_local.sh   # use a specific noetl binary (>= 9.19)
```

The suite writes its per-case report to `.noetl/test/report.json` (`kind: sink`) before the verdict step, so
`run_local.sh` prints PASS/FAIL per case even when the run fails.

Most cases call the playbooks in-process with `kind: playbook`. The `nested` step starts child `noetl run` processes
(same binary, `$NOETL` or `noetl`) for what `kind: playbook` cannot observe: the non-zero exit of a rejected load
(`fail_on_invalid=true`) and of a sweep with an invalid `new_device_grace_minutes` override, and an argv probe — a `bash` wrapper placed first on the child's `PATH` that logs the length
of the largest argument every shell step receives — while loading the generated ~60-device inventory. The case fails
if any shell argument reaches 100 KiB (Linux limit: 128 KiB per argument). The `nested4` step runs copies of `device_event_ingest.yaml` whose postgres tools are
replaced by rhai stubs (normalize, `dispatch_safety`, `dispatch_check` and every arc unchanged) with `apply=true`, from
directories that hold stub `playbooks/safety/*_response.yaml` (ok / throws / non-ok result / missing / hanging shell
step / oversized output / one response-status signal each) or the unchanged real ones, and asserts the executed
steps and the `dispatch_check` result: a valid safety alarm reaches `dispatch_safety` first, also when its timestamp
is rejected, and a failed response records `safety_dispatch_failed` and still persists the event (review r8). Review
r9: the hanging stub runs with `dispatch_timeout_s=1` (perl watchdog and, via `NOETL_IOT_DISPATCH_WATCHDOG=sh`, the
bash fallback) — the run must finish in < 15 s and the stub's recorded PID must be gone (process group killed); the
response-status allowlist is tested one signal at a time; and, since no Postgres runs here, the single-transaction
rule is asserted on the rendered SQL (exactly one `BEGIN;` / `COMMIT;` pair, failure record and event / state or
rejection inside it, one postgres step per path). Review r10 (Codex PR #23 round 7): an `orphan` stub whose
top-level process exits on SIGTERM while a grandchild traps TERM — the grandchild's PID must be gone too (group
SIGKILLed after the grace second, perl and sh watchdog); and `flood` / `burst` variants that replace the response
process itself with a fake writer (`NOETL` set for the dispatch only; 64 MiB then never exits / 4 MiB then ignores
TERM) under a private `TMPDIR` whose capture file is sampled every 50 ms — the largest size seen must be exactly
262145 bytes, the run must end long before `dispatch_timeout_s=20`, and the writer must be gone. Review r11 (Codex PR
#23 round 8): `st_*` stubs returning a non-object or status-less result (`"valve_unverified"`, `"ok"`, `[]`, `42`,
`true`, null, `{}`) must fail closed; `bigwrap` builds a VALID leak / propane alarm with > 300 KiB of vendor metadata
in rhai inside a wrapper playbook and hands it to the ingest through `kind: playbook` (never via an argv), and the ok
stub must receive only `{water_leak: true}` / `{ppm: 750}` with the event persisted in one transaction (review r12: also
`leakmb`, > 64 KiB of 3-byte characters in ~25,000 characters). The
`allvalid` step validates the example and every committed valid fixture in a separate `noetl run` each (0 errors
expected under the explicit device schema). `nested2` also runs
`device_health_sweep.yaml` on `invalid_missing_room.yaml` / `invalid_literal_secret.yaml`: non-zero exit, nothing
written, no value echoed. `tests/check_repo.py` additionally rejects
`{{ step.sql|data|mermaid|result }}` inside any playbook shell command.

`tests/check_repo.py` scope notes (review r13, Codex PR #23 round 10):
- **Decoded strings.** YAML / JSON files are scanned as raw text AND every decoded string scalar (keys and values, any
  depth; `\uXXXX`, `\xXX` and other escapes resolved) gets the same text checks (secret key/value pairs, token shapes,
  URL userinfo, query / fragment secret parameters, IPv4 / IPv6 / MAC); in other text, escaped JSON string literals
  on a line are decoded and checked too. A decoded line that appears verbatim in the raw text is not re-reported, and
  identical decoded findings are reported once.
- **Query names** are form-decoded (`+`, `%2B`, `%20` → space) before the secret-name match; `+` is part of a name.
- **URL hosts** (the runtime git-mode rule) are checked ONLY in inventory / config YAML: YAML / JSON under `config/`
  and `tests/fixtures/inventory/`, plus any inventory-shaped YAML / JSON document elsewhere (a mapping with a `devices`
  list and a `zones` / `rooms` / `vlans` / `network_links` list). Prose, markdown links (`https://github.com/noetl/...`),
  playbooks and event fixtures are out of scope. Allowed hosts: complete placeholders, REDACTED, 10.0.X.Y, RFC 5737,
  127/8, localhost, example.com / .net / .org (+ subdomains), *.example, *.invalid, *.test, bracketed IPv6 left to the
  IPv6 rule (data-model.md, "Review r13").

## Rules

- Never use real devices, real IPs or guest data in tests. Real-device tests happen only on site with the owner.
- Every safety-critical TC must have a recorded run (date, result, correlation id) before the feature is enabled.
