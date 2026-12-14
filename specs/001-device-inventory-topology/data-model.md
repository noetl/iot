# Data Model: Device Inventory & Network Topology (spec 001)

**Status**: Draft · **Code**: NoETL playbooks in `playbooks/inventory/` (rhai logic, `noetl run --runtime local`,
noetl CLI >= 9.19) · **Schema**: `db/schema.sql` · **Template**: `config/devices.example.yaml`

## 1. Inventory file (YAML, `version: 1`)

The inventory is the authoritative asset register. In git only `config/devices.example.yaml` (placeholders); the
real `config/devices.yaml` lives on the edge box (git-ignored) and is validated with `--set mode=edge` (default
`mode=git` = placeholder-only).

| Section | Shape | Rules (validator: `playbooks/inventory/inventory_validate.yaml`) |
|---------|-------|-----------------------------------------------|
| `zones` | `[{zone_id, name}]` | unique `zone_id` (`[a-z0-9][a-z0-9_-]*`) |
| `rooms` | `[{room_id, zone_id, kind}]` | unique; `zone_id` declared; `kind` ∈ guest_room, common, utility, exterior, staff |
| `vlans` | `[{name, vlan_id, subnet, isolated?}]` | `name` ∈ mgmt, iot, cameras, guest (all four expected); unique `vlan_id` 1..4094; subnet RFC 5737 in git |
| `vlan_routes` | `[{from, to}]` | inter-VLAN **allow-list** (default deny) over VLAN names + `internet` |
| `credentials` | `{alias: gsm-ref}` | alias `[a-z][a-z0-9_]*`; value `gsm://<GCP_PROJECT>/<secret>` (git) or `gsm://<project>/<secret>` (edge) — never a secret value |
| `cloud_services` | `[{service_id, name}]` | optional vendor clouds; ids share the node namespace with devices. Assumed set (2026-12-10): MRCOOL and the lock vendor only, revisit with #18 |
| `health_policy` | `{default_window_minutes, safety_critical_window_minutes, window_minutes_by_type, low_battery_pct, new_device_grace_minutes}` | windows: positive finite numbers; `low_battery_pct` in (0, 100] (same rule for the health_evaluate workload overrides); FR-007 defaults (owner decision 2026-12-10): 15 min safety-critical, 60 min otherwise. `new_device_grace_minutes`: non-negative number, 0 disables (owner decision 2026-12-11: tunable; proposed default 1440 = 24 h); negative / non-numeric / boolean → validation error naming `health_policy.new_device_grace_minutes`, value not echoed |
| `devices` | see below | exactly one `device_type: edge_box` |
| `network_links` | `[{from, to, medium, vlan? , vlans?}]` | `from` = child, `to` = parent (towards the edge box); endpoints are devices or cloud services; medium ∈ ethernet, poe, wifi, zigbee, zwave, usb, wired, wan, thread, ble; no duplicates/self-links. `vlan` = access link (one VLAN), `vlans` = trunk list: a `vlans` list is only allowed when both ends are edge_box / router / switch / access_point (an end-device link with `vlans` is a validation error), and a link may not set both. A device's own `vlan` that contradicts its uplink's access `vlan` is a validation error (load blocked). Device→device links must form a directed tree: the edge box has no parent link, a device has at most one parent link, only edge_box / router / switch / access_point / zigbee_coordinator / zwave_controller / io_module may be a parent (an end device as parent = reversed link), no parent cycles, and every device's parent chain must end at the edge box (disconnected components are rejected) — all validation errors |

### Device entry

**Explicit schema (review r11 P1 = Codex PR #23 round 8, owner-approved 2026-12-11).** A device entry may hold ONLY
the fields listed in the tables below (`DEVICE_FIELDS`, `CAPTURE_FIELDS`, `WIFI_FIELDS` in
`inventory_validate.yaml`). Any other top-level key is a validation error naming the entry and the key — `unknown field
'<key>' (not in the device schema …)` — never the value, and the load is blocked. This replaces the capture-key
denylist as the primary guard (new container names such as `capture`, `capture_video`, `media_capture` or
`recording: {codec, path}` can no longer slip through); the capture-evidence scan below stays as defence in depth. A
later spec that needs a new device field adds it to the allowlist and to this table. Specs 002–014 were checked on
2026-12-11: only spec 009 documents per-device inventory attributes (camera zone, privacy masks, FOV tags, per-camera
retention, VLAN), all covered by `room_id`, `privacy_masks`, `fov_tags`, `retention_days`, `vlan`; no other spec
defines inventory device keys yet (spec 005's `ignition_risk` tag would go in `tags`).

| Group | Fields (type) | Allowed on |
|-------|---------------|------------|
| identity / placement | `device_id`, `device_type`, `room_id`, `protocol` (strings), `safety_critical` (bool) — required | every device |
| network | `vlan` (string), `trunk_vlans` (list; non-empty only on edge_box / router / switch / access_point), `ip`, `mac` (strings) | every device |
| operations | `credential_alias`, `cloud_dependency`, `power`, `install_date` (strings), `monitored` (bool), `heartbeat_window_minutes` (positive int) | every device |
| description | `vendor`, `model`, `ha_entity_id`, `vendor_device_ref`, `ieee`, `notes` (strings), `tags` (list of strings) | every device |
| capability flags | `captures_video`, `captures_audio` (bool; `true` makes the device a capture device) | every device |
| local alarm | `audio_alarm` (bool): the device has a local siren / buzzer (smoke / propane / leak sensors). NOT capture: exempt from the `audio_*` capture-name prefix, allowed in guest rooms | every device |
| capture (`CAPTURE_FIELDS`) | `stream_url`, `snapshot_url` (strings), `fov_tags`, `privacy_masks` (lists of strings), `retention_days` (positive int), `record_audio`, `record_video` (bool) | capture-capable devices only (camera / doorbell_camera / microphone type or a `captures_*: true` flag). On any other device they are capture evidence + an error; in a guest room every capture device blocks the load |
| Wi-Fi (`WIFI_FIELDS`) | `ssid_guest`, `ssid_iot`, `ssid_mgmt`, `wifi_ssid`, `ssid_map`, `ssid_by_vlan`, `ssid_by_band`, `radio` (a map holding only `ssid_by_band` / `ssid_by_vlan` / `ssid_map` / `wifi_ssid`) — SC-004 placeholder rules for every leaf and key | `access_point`, `router` only |
| free-form extras | `attributes`: a mapping of field-shaped keys (`[A-Za-z0-9_-]{1,64}`, ≤ 64 keys) to SCALAR values only (string ≤ 256 chars, number, boolean, null — no nested maps or lists, so no capture container can hide in it), no URLs (`://`); scanned for secrets, real network data and capture evidence like every other field. On a guest-room device only `GUEST_ATTRIBUTE_KEYS`: `label`, `firmware_version`, `hardware_version`, `battery_type`, `mount`, `placement`, `sensitivity`, `report_interval_seconds`, `recording_interval_seconds` | every device (restricted keys in guest rooms) |

Migration note (review r11): fixtures that used ad-hoc keys were moved to the schema — look-alike scalar keys into
`attributes` (`valid_capture_lookalikes.yaml`, `valid_guest_motion_recording_interval.yaml` →
`attributes.recording_interval_seconds`, `invalid_secret_keys.yaml`), cameras to `stream_url` / `retention_days` /
`record_*`. The former nested look-alikes (`upstream: {hop}`, `telemetry: {...}`, `recordings: {...}`) are no longer
valid at all. `inventory_load` stores every non-column field in `iot.device.attributes` (the `attributes` map as
`attributes.attributes`).

| Field | Required | Notes |
|-------|----------|-------|
| `device_id` | yes | unique; infra nodes (edge box, switches, APs, coordinators) are devices too (FR-001) |
| `device_type` | yes | controlled vocabulary (unknown/misspelled types are validation errors): edge_box, router, switch, access_point, zigbee_coordinator, zwave_controller, io_module, hvac, lock, water_leak, water_valve, propane_detector, gas_valve, motion, window_contact, energy_monitor, camera, doorbell_camera, microphone. New types are added to `DEVICE_TYPES` in inventory_validate.yaml together with their capture class |
| `captures_video`, `captures_audio` | no | booleans; `true` makes any device a capture device |
| `ha_entity_id` | no | (review r12 P1 = Codex PR #23 round 9) a Home Assistant entity id `<domain>.<object_id>` as HA defines it: lower-case letters, digits and underscores, no leading / trailing `_`, no `__` (the object id, or the whole id, may be a `<PLACEHOLDER>`); anything else is an error (the id is never echoed). **Capture domains** — `camera` (live video), `image` (still images / snapshots), `stt` (speech-to-text: consumes microphone audio), `assist_satellite` (voice satellite with a microphone) — are capture evidence whatever the `device_type`; the domain is read trimmed and lower-cased, so `Camera.room_1` is both malformed and capture. A capture-domain id requires a capture-capable device (else the capture-field error), blocks the load in a guest room, and must fit the declared type: `camera` / `image` → camera, doorbell_camera or `captures_video: true`; `stt` / `assist_satellite` → microphone, doorbell_camera or `captures_audio: true`; a non-capture `device_type` never fits (`ha_entity_id domain '<d>' does not match device_type '<t>'`). NOT capture domains (output or derived data only): `tts` (speech output), `media_player` (playback), `wake_word` (an audio-processing service, not a device), `event`, `binary_sensor`, `sensor` (motion / sound-level / doorbell-press events carry no media), and every other domain (`lock`, `climate`, `valve`, …). A new HA capture domain is added to `HA_VIDEO_DOMAINS` / `HA_AUDIO_DOMAINS` in inventory_validate.yaml and here |
| capture evidence (defence in depth) | no | Besides the schema check above, the capture-evidence scan runs over the whole entry (unknown fields included). Review r11 adds the generic containers `capture(s)`, `media_capture(s)`, `media`, `recorder(s)`, the `capture_` / `media_capture_` / `recorder_` prefixes and codec / path / file keys below a bare `recording(s)` map. (review r9 P1) `stream_url`, `rtsp_url`, `rtmp_url`, `hls_url`, `mjpeg_url`, `webrtc_url`, `onvif_url`, `snapshot_url`, `video_url`, `audio_url`, `camera_url`, `fov_tags`, `privacy_masks`, `record_video/audio`, any key with a `camera_` / `video_` / `audio_` / `rtsp_` / `rtmp_` / `stream_` / `snapshot_` / `mic_` / `microphone_` / `webcam_` / `cctv_` / `nvr_` / `dvr_` / `onvif_` / `intercom_` / `doorbell_camera_` prefix or a `_stream_url` / `_rtsp_url` / `_snapshot_url` / `_video_url` / `_audio_url` / `_camera_url` suffix (whatever the value), and any `rtsp://` / `rtsps://` / `rtmp://` value. (review r10 P1) A BARE capture container — `camera(s)`, `video(s)`, `audio`, `microphone(s)`, `mic(s)`, `stream(s)`, `rtsp`, `rtmp`, `webcam(s)`, `cctv`, `nvr`, `dvr`, `snapshot(s)`, `onvif`, `intercom`, `doorbell_camera`, `ip_camera`, `livestream`, `live_view`, `hls`, `mjpeg`, `webrtc`, `footage`, or a `*_camera(s)` / `*_microphone(s)` / `*_mic` / `*_webcam` name — when it holds something (non-empty map / list / string, `true`, a number; `null` / `false` / `""` / `[]` / `{}` are not evidence), e.g. `camera: {url: <CAMERA_STREAM_URL>}`. (review r10 P2) Recording keys only when about media: `recording_*` / `*_recording(s)` with a media token (url, uri, stream, video, audio, clip, footage, camera, rtsp, snapshot, mic, microphone, media) and url / uri / media-named keys below a bare `recording(s)` map; `recording_interval_seconds`, `recording_mode`, `recording_retention_days`, `recordings: {interval_seconds}` are NOT evidence. Matching: keys normalised (camelCase → snake_case, `-` → `_`, case-insensitive), whole names / prefixes / suffixes only — never substrings (`upstream`, `micro_usb`, `event_stream_topic` are fine); at any depth in maps and lists; a VLAN name (vocabulary or declared) as a direct key of a `*vlan*` map (e.g. `ssid_by_vlan.cameras`) is a network name, its contents are still scanned. Allowed ONLY on capture-capable devices (capture type or a `captures_*: true` flag): anywhere else a validation error |
| `room_id` | yes | declared room; zone is derived from the room. Capture devices — capture evidence = camera / doorbell_camera / microphone type, `captures_video`/`captures_audio: true`, OR any capture-specific field (review r9 P1: `device_type: motion` + `stream_url` counts) OR a capture-domain `ha_entity_id` (review r12 P1: `camera.*`, `image.*`, `stt.*`, `assist_satellite.*`) — never in a `guest_room` (Constitution III): validation error, the load is rejected. (A safety device on the guest VLAN only alerts, it never blocks.) |
| `protocol` | yes | zigbee, zwave, wifi, poe, ethernet, wired, wired_relay, usb, thread, ble |
| `safety_critical` | yes | boolean (safety class) |
| `vlan` | IP devices | exactly one VLAN (string). Radio/wired devices inherit their parent's VLAN |
| `trunk_vlans` | no | tagged VLANs carried by infrastructure only: `edge_box`, `router` (firewall), `switch`, `access_point` (the same set allowed to carry a trunk `vlans` list on a link). A non-empty `trunk_vlans` on any other device type (sensor, camera, lock, HVAC, coordinator, IO module, …) is a validation error — an end device has exactly one VLAN (review r7 P2). `topology_check` also counts a device's effective VLAN in the defensive `GUEST_BRIDGED` analysis |
| `ip`, `mac` | no | git: RFC 5737 / `10.0.X.Y` / `<PLACEHOLDER>` IPs and `aa:bb:cc:..` / `<PLACEHOLDER>` MACs; edge: strict IPv4; IPv6 is rejected in both modes until supported end to end; MACs unique (case-insensitive) |
| `credential_alias` | no | key of `credentials` or a `gsm://` reference |
| `cloud_dependency` | no | `cloud_services` id → health `cloud-unreachable` when that cloud is down. Owner decision D5: only MRCOOL `hvac` devices → `mrcool-cloud` and `lock` devices → `lock-vendor-cloud`; any other combination is a validation error |
| `monitored` | no | default true; `false` = no heartbeat source yet → `unmonitored` |
| `heartbeat_window_minutes` | no | per-device override of the policy |
| `power` | no | battery, mains, poe, usb |
| `install_date` | no | a real calendar date `YYYY-MM-DD` (year 0001–9999 — PostgreSQL `date` has no year 0000, so `0000-01-01` is an error; month lengths and leap years checked, the same rules as the RFC 3339 parser in health_evaluate: `2026-02-31`, `2026-04-31`, `2025-02-29` are errors, `2028-02-29` is valid) or `<PLACEHOLDER>`; a real date at 00:00 UTC is the registration time for the new-device grace period |
| `audio_alarm` | no | boolean, see the schema table (a local siren is not audio capture) |
| `attributes` | no | free-form scalar extras, see the schema table |
| anything else | — | **rejected** (review r11): `unknown field '<key>'`, the load is blocked. Non-column schema fields are stored in `iot.device.attributes`; every field is scanned for secrets and (git) real network data |

Secret fields — any field named like password/secret/token/api_key/psk/lock_code/pin with a value (placeholders
included) is rejected; `tests/check_repo.py` applies the same key vocabulary to every committed file (any value that
is not a `<PLACEHOLDER>`/`gsm://` reference, regardless of length) and also rejects real IPv4/IPv6 addresses; token-shaped
values and URLs with embedded credentials are rejected in both modes. Error messages name the entry and field, never
the value.

Review r11 P2 (Codex PR #23 round 8): **credentials in URL query parameters and fragments** are rejected in both modes
(runtime) and by `tests/check_repo.py` with the same rule: every `name=value` after a `?` or `#` (separators `&`, `;`,
`?`, so form-encoded fields inside a fragment count) whose name is secret-named — the secret-key vocabulary above
(`token`, `access_token`, `refresh_token`, `id_token`, `api_key`, `apikey`, `client_secret`, `password`, `pwd`, `pin`,
`credential(s)`, `bearer`, …) plus `key`, `sig`, `signature`, `*_sig`, `*_signature`, `auth`, `authorization`,
`session`, `sessionid`, `session_id`, `sid`, `pass`, `passwd`; case-insensitive, `-` read as `_`, percent-decoded — and
whose value is not an approved placeholder (empty, `<…>`, `${…}`, `{{ … }}`, `gsm://…`, `REDACTED`, `example-` /
`placeholder-` / `dummy-` prefixes). The message names the parameter, never the value.

Review r12 P2 (Codex PR #23 round 9), the same in the runtime validator and `tests/check_repo.py`:

- **Both name forms.** A field name or query / fragment parameter name is compared against the secret vocabulary in
  its camel-to-snake form (`wifiPassword` → `wifi_password`) AND in plain lower case with `-` `_` `.` space normalised
  to `_` (`ToKeN` → `token`, `aPiKeY` → `apikey`, `PsK` → `psk`, `WiFiPaSsWoRd` → `wifipassword`; their snake forms
  `to_ke_n` / `a_pi_ke_y` matched nothing). In the lower-case form the short fragments `psk`, `wpa`, `pwd` count only
  at the start or end of a part, so camelCase words that merely run together (`rawPath`, `swPath`, `UpsKw`) are not
  secrets. `credential_alias` / `CredentialAlias` stays the one exempt name.
- **Complete placeholders.** An approved placeholder occupies the WHOLE value: exactly one `<…>` (no `<` / `>` inside),
  one `${…}`, one `{{ … }}` (no `}}` inside), a `gsm://…` reference or `REDACTED`. `<TOKEN>suffix`, `prefix<TOKEN>`,
  `<A><B>`, `${X}tail`, `{{ x }}tail`, `{{ a }}x{{ b }}` are literals. The `example-` / `placeholder-` / `dummy-`
  prefix rule for query values is unchanged. (At runtime a secret-NAMED field is rejected with any non-empty value,
  placeholders included, as before.)
- **Userinfo in an authority.** Runtime: ANY userinfo (`…@`) in a `scheme://authority` or a scheme-relative
  `//authority` (at the start of a value or after a character that is not a word character, `/`, `.`, `-`; the
  authority ends at `/ ? #` or whitespace) is rejected — `//admin:<lit>@host/live` was missed before. The bare form
  `user:password@host` is rejected only where unambiguous: a letter-initial user, a non-empty password, and a host
  (`name.domain` or `<PLACEHOLDER>`) followed by a path `/` or a `:port`, unless the password is a complete
  placeholder. E-mail addresses, `user@host` without a password and ssh remotes (`git@host:org/repo`) are not
  credentials. `tests/check_repo.py` reports a PASSWORD in any authority — every scheme (http, https, ftp, mqtt, amqp,
  postgres, rtsp, …), `//authority` and the bare form — with the same placeholder exemption for the password part
  (this replaces the old RTSP-only rule; a `rtsp://<USER>:<PASSWORD>@…` placeholder URL is now allowed there).

Review r13 P2 (Codex PR #23 round 10), the same in the runtime validator (git mode) and `tests/check_repo.py`:

- **URL hosts are validated on their own.** Before, a `<…>` anywhere in a value exempted the whole URL
  (`https://cam-gw.local/live?token=<TOKEN>` passed) and only the first `://` was parsed (`//cam-gw.local/live`
  passed). Now EVERY `scheme://authority` (any scheme, any letter case) and scheme-relative `//authority` (at the start
  of a value or after whitespace, a quote, `(` `[` `{` `=` `,` or a backtick — not after a word character, `/`, `>` or
  `.`, so `<HOST>//double/slash` and `/var//lib` are paths) in ANY string — keys and values, lists and maps at any
  depth — is parsed: the authority ends at `/ ? #`, whitespace, a quote or `\` (a `{{ … }}` expression is kept whole),
  userinfo is stripped up to the LAST `@`, a bracketed IPv6 literal is kept whole, then the port is split off. The
  HOST must be allowed by itself — a placeholder in the path, query, fragment or userinfo never exempts it:
  a complete placeholder (`<…>`, `${…}`, `{{ … }}`, `REDACTED`), `10.0.X.Y`, RFC 5737 IPv4 (192.0.2/24, 198.51.100/24,
  203.0.113/24; no leading zeros), loopback 127.0.0.0/8 and `localhost` (loopback is not network data — the IPv4 / IPv6
  rules already allow it), the RFC 2606 / 6761 reserved names `example.com` / `example.net` / `example.org` and their
  subdomains, `*.example`, `*.invalid`, `*.test` (a trailing `.` ignored, case-insensitive; `example.com.<real>` and
  `notexample.com` are NOT reserved). A bracketed IPv6 literal is left to the raw-IPv6 rule (2001:db8::/32, `::1`
  allowed) so it is reported once; a bracket holding anything else must be a placeholder. The port must be digits (≤ 5)
  or a placeholder. `gsm://` credential aliases are not hosts. A **bare host field** — `host`, `hostname`, `fqdn`,
  `*_host`, `*_hostname`, `*_fqdn` (both name forms) whose string value has no `//` — is checked as `host[:port]`
  (path ignored). Edge mode is unchanged: real hosts are allowed on the edge box. Message: `contains a real-looking URL
  host (use a <PLACEHOLDER>, 10.0.X.Y, an RFC 5737 address or an example.com / *.example / *.invalid / *.test name)`,
  the host never echoed.
- **Static scope (no false positives on documentation links).** `tests/check_repo.py` applies the URL-host rule only
  to YAML / JSON files under `config/` and `tests/fixtures/inventory/`, and to any other YAML / JSON document that is
  inventory-shaped (a mapping with a `devices` list and a `zones` / `rooms` / `vlans` / `network_links` list), on every
  DECODED string. README / spec / docs prose, markdown links (`https://github.com/noetl/...`), playbooks and event
  fixtures are out of scope.
- **Decoded strings (static scanner).** A credential may only be visible after YAML / JSON escape decoding
  (`to\u006ben=…`, `admin:…\u0040host/live`, `\x40`). `tests/check_repo.py` keeps scanning the raw text AND runs the
  same text checks (secret key/value pairs, token shapes, URL userinfo, query / fragment secret parameters, IPv4 / IPv6
  / MAC) on every decoded string scalar (keys and values, any depth) of a YAML / JSON file and on every escaped JSON
  string literal on a line of other text. A decoded line that also appears verbatim in the raw text is skipped (the
  raw scan already reported it) and identical decoded findings are reported once — no double counting. (The runtime
  validator always sees decoded values: yq decodes them.)
- **Form-decoded query names.** A query / fragment parameter name may contain `+` and is decoded as a form field: `+`
  → space, then percent escapes, then a decoded `+` (`%2B`) → space; the result goes through the usual case /
  separator normalisation. `access+token`, `access%2Btoken`, `access%20token`, `api+key`, `api%2Bkey`, `api%20key`,
  `session+id` are secret names. `+` in ordinary values (`?q=a+b`, `c%2B%2B`, `ops+alerts@example.com`) is not.

Review r11 P3: **raw IPv6** in any string / list / map value or key is rejected in git mode, the same rule as
`tests/check_repo.py`: a run of hex digits / `:` / `.` with at least two colons, not glued to a word character, that
parses as IPv6 (at most one `::`, 1–4 hex digits per group, 8 groups or fewer with `::`, an optional trailing dotted
quad) — full, compressed, IPv4-embedded, bracketed in a URL (`[…]:port`) and with a zone id (`%eth0`) included.
Allowed: the documentation range 2001:db8::/32 (RFC 3849), loopback `::1`, unspecified `::`. MAC addresses, clock
times (`12:30:45`), ratios and `std::fs`-style scopes are not addresses. A bracketed IPv6 URL host is judged by this
rule (the URL-host rule defers to it, review r13). Edge mode is unchanged: real IPv6 values are allowed in attributes there; only the
`ip` field rejects IPv6 in both modes until it is supported end to end.

Review r8 (Codex PR #23 round 5 P2): **mapping keys are data** under secret- and SSID-named keys, at any depth —
`ssid_map: {<real SSID>: "<IOT_SSID>"}` is rejected in git mode and by `tests/check_repo.py`, `api_keys: {<short key>:
<VALUE>}` by `tests/check_repo.py` (the runtime validator already rejects every non-empty secret-named field). Review
r9 (Codex PR #23 round 6 P2): the metadata-key exceptions are **path-specific**, each valid only in its own field —
VLAN names only as the DIRECT keys of `ssid_by_vlan` (runtime: the inventory's DECLARED VLANs; check_repo: `mgmt`,
`iot`, `cameras`, `guest`), radio band ids (`b24`, `b5`, `b6`, `2g`/`5g`/`6g`, `2ghz`/`24ghz`/`2_4ghz`/`5ghz`/`6ghz`) only
as the DIRECT keys of `ssid_by_band`, credential metadata names (`value`, `ref`, `type`, `kind`, `alias`, `source`,
`provider`, `format`, `name`, `env`, `path`, `version`) only inside a **reference object** (a mapping of those names
alone, placeholder values, whose `ref` / `value` is a reference: `gsm://…`, `{{ … }}`, `${VAR}`), and alias ids only as
the keys of the declared credential-alias map `credentials:` with a `gsm://` value or a reference object. Every other
key below an SSID- or secret-named key — e.g. the VLAN name guest as an ssid_map key, `name` as an api_keys key, or
`primary` below a band of ssid_by_band — must itself be a placeholder (`<…>`, `{{…}}`, `${…}`, `example-…`, `placeholder-…`, `dummy-…`,
`REDACTED`). **IPv4 guard** (git mode and check_repo): dotted quads are parsed by hand and
every valid address is rejected except the RFC 5737 documentation ranges, loopback 127/8 and (check_repo) the
unspecified 0.0.0.0 — so CGNAT 100.64/10, multicast and reserved ranges are rejected too — and any leading-zero
(0-prefixed) octet form is rejected as non-canonical, even of a documentation address. Not addresses: octets > 255,
five or more dotted parts, dates / versions with fewer parts, and a `v`/`V` version token directly before the digits.

## 2. Topology (`playbooks/inventory/topology_check.yaml`)

- Nodes: devices (`kind: device`) and cloud services (`kind: cloud`). Edges: `network_links`, DIRECTED child → parent.
- Each device follows its single parent link up to the edge box → `parent`, `hops`, `path` (device … edge-box). Cloud
  nodes are never on a LAN path. A reversed link, a second parent, a cycle or a chain that does not end at the edge
  box (including a device with no parent link at all) is a validation error (not reachability), so `NO_PATH_TO_EDGE`
  below can no longer occur for a valid inventory; it is kept as a defensive check.
- Effective VLAN (node `vlan`, `vlan_source`): the access `vlan` of the device's uplink link (`link`) first, else its own
  `vlan` (`own`), else inherited from the parent (`parent`, `vlan_inherited: true`). The guest-VLAN safety/camera rules
  below use this effective VLAN, so a device patched into the guest VLAN is flagged even when it inherits or declares
  another VLAN (a contradicting own `vlan` is rejected by validation).
- Violations (fail the topology, logged as `segmentation_violation` events on load):

| Code | Severity | Condition |
|------|----------|-----------|
| `NO_PATH_TO_EDGE` | warning | device not connected to the edge box |
| `NO_VLAN` | warning | no own or inherited VLAN |
| `SAFETY_CRITICAL_ON_GUEST_VLAN` | critical | `safety_critical` device on guest (FR-005); alerts staff, does not block the load (owner decision 2026-12-10) |
| `CAMERA_ON_GUEST_VLAN` | critical | camera/doorbell camera/microphone on guest (FR-005) |
| `GUEST_BRIDGED` | critical | non-switching device attached to guest **and** mgmt/iot/cameras |
| `GUEST_NOT_ISOLATED` | critical | guest VLAN lacks `isolated: true` |
| `GUEST_REACHES_VLAN` | critical | `vlan_routes` let guest reach mgmt/iot/cameras (transitively; message shows the chain) |

- Warnings: `LINK_VLAN_MISMATCH` (uplink does not carry the device's VLAN), `CAMERA_NOT_ON_CAMERAS_VLAN`.
- Output (`topology` step result, also `<out_dir>/topology.json`): `edge_box`, `vlans`, `nodes`, `links`,
  `violations`, `warnings`, `alerts` (one per critical violation), `blocking: false`, `ok`, `health_policy`,
  `inventory`, and a Mermaid flowchart (`mermaid`, also `<out_dir>/topology.mmd`) for the dashboard (FR-009, spec
  014). Health overlay classes are not rendered yet (tasks.md T022a).

## 3. Health (`playbooks/inventory/health_evaluate.yaml`)

| Status | Rule (in precedence order) |
|--------|----------------------------|
| `online` | the edge box itself (it runs the sweep) |
| `unmonitored` | `monitored: false` |
| `cloud-unreachable` | `cloud_dependency` in `unreachable_clouds` or last state `cloud_reachable: false` |
| `unreachable-via-parent` | an ancestor on the path to the edge box is offline (`via` = nearest offline ancestor) |
| `unmonitored` (in grace) | never seen **and** inside the new-device grace period (see below); `in_grace: true` |
| `offline` | never seen (outside the grace period), or `now - last_seen_at > window` |
| `degraded` | battery < `low_battery_pct` (default 20) → `replace_battery` task |
| `online` | otherwise (heartbeat within window, battery OK or unknown) |

Window = device `heartbeat_window_minutes` → `window_minutes_by_type` (default water_leak/propane_detector 15) →
`safety_critical_window_minutes` (15) → `default_window_minutes` (60). Defaults are the owner decision of 2026-12-10
(FR-007); `unreachable-via-parent` and `unmonitored` are kept as states by the same decision.

New-device grace period (T043, owner decision 2026-12-11, tunable): `new_device_grace_minutes` = defaults (1440,
proposed) < inventory `health_policy` < workload override (same precedence as the windows). A monitored device with
no heartbeat recorded is `unmonitored` (reason `new device: no heartbeat yet (grace period until …, registered … from
install_date|registered_at)`; state fields `in_grace`, `grace_until`, `registered_at`, `registered_from`) while
`now < registered + grace`; it raises no `device_offline` alert and its transition is `info`. Registration time:
`install_date` at 00:00 UTC, else the `registered_at` input (JSON `device_id → ISO-8601`, later fed from the
`device_added` event). The grace period does **not** apply — the device is `offline` as before — when: grace is 0;
the registration time is unknown, unparseable or in the future; `now ≥ registered + grace` (reason `new-device grace
period ended …`); or the device has been seen — DURABLE evidence only (review r9 P2): a heartbeat / observation time,
an observation `ever_seen: true` or any stored `last_seen_at` (the DB sweep's `read_state` supplies both from
`iot.device`), or a previous status `online` / `degraded`. A previous `offline` status or an open `device_offline`
alert is NOT evidence (an earlier sweep raises both for a never-seen device, e.g. before the grace window was
configured): such a device returns to `unmonitored` (`in_grace: true`) and its never-seen offline alert is superseded
(resolved, `superseded: unmonitored (new device: …)`). A device that was really seen and then went silent stays
`offline`. Once a heartbeat arrives the normal rules apply. No new status value: the
`iot.device_health.status` CHECK constraint is unchanged.

Alerts: `device_offline` raised once per open alert (critical if the device or any device behind it is
safety-critical, else warning; children behind an offline parent get no alert of their own — the parent's alert
lists them). Auto-resolved when the device is `online`/`degraded` again; superseded (resolved, resolution
`superseded: <status> ...`) when it becomes `unreachable-via-parent`, `cloud-unreachable` or `unmonitored`, so an
offline alert never outlives the offline status. `last_seen_at` only moves forward (a later watchdog "missing" report
with an older `last_seen_at` never rolls back a newer heartbeat). The generated SQL is written against the database
state, not only the workload inputs: the offline alert is an upsert (`ON CONFLICT ... DO UPDATE`) that raises the
severity of an already-open alert (warning → critical when safety-critical devices fall behind it; never lowered)
and refreshes message/details; `alert_raised` is written only when the row was inserted, `alert_escalated` only
when the severity went up (re-opening an acknowledged alert); resolve/supersede runs for every non-offline device and
writes `alert_resolved` only for rows the `UPDATE` actually touched (`RETURNING`); `health_transition` is written
only when the stored status differs. Battery tasks open once (`task_opened` only on insert) and auto-close
(`task_closed`) when battery ≥ threshold. Correlation id per device per sweep: `<sweep-id>:<device_id>` links transition event,
alert and notification (FR-008, Constitution V).

Observations: `{device_id: {last_seen_at, battery_pct, cloud_reachable}}` — the base state. On a sweep apply they are
read from Postgres (`read_state` step: latest `iot.device.last_seen_at` / `last_state` per device, DRAFT); locally they
come from the `observations` workload input (JSON, default `{}`). Events (event files) are then folded over that base
in parsed-time order. A heartbeat with `payload.status: missing` is a watchdog report and does not count as seen.
Timestamps must be RFC 3339 with a year 0001–9999, both as written AND after normalisation to UTC (review r9 P2:
`0000-…`, `0001-01-01T00:30:00+01:00` and `9999-12-31T23:59:59-00:01` are not timestamps; PostgreSQL has no year
0000); every emitted / SQL timestamp has a zero-padded 4-digit year (`0999-06-01T00:00:00Z`). Events / observations
with an unparseable time or more than 300 s after `now` are ignored (`event_input.ignored.{bad_ts,future,future_observation,bad_observation}`).

## 4. Tables (`db/schema.sql`, schema `iot`)

| Table | Purpose | Key / idempotency |
|-------|---------|-------------------|
| `zone`, `room` | rooms & zones (FR-003) | PK upsert |
| `device` | asset register (+ `trunk_vlans`, `install_date`, `cloud_dependency`, `monitored`, `heartbeat_window_minutes`, `power_source`, `attributes`) | upsert by `device_id`; missing devices → `active = false` (deactivated, never deleted; owner decision 2026-12-10) |
| `device_room_history` | room assignments over time (edge case: device moved) | one open row per device (partial unique index) |
| `network_link` | declared (`source = 'inventory'`) and later discovered links with `vlan`/`vlans` | declared set replaced per load |
| `device_health` | current status, since, reasons, via, battery, last seen | PK upsert; `since` kept while status unchanged |
| `alert` | staff alerts with ack/resolve | partial unique `(device_id, kind, alert_key) WHERE status <> 'resolved'`; `alert_key` = `''` for `device_offline`, the violation code (`:<vlan>` for network-wide ones, e.g. `GUEST_REACHES_VLAN:mgmt`) for `segmentation_violation` |
| `maintenance_task` | e.g. replace battery | partial unique `(device_id, kind) WHERE status = 'open'` |
| `event` | append-only log (mirrored to EHDB) | — |

Event kinds written by spec 001 (all only on the `apply=true` path, which has not yet run against a database — T031/T033):
`inventory_load`, `device_added`, `device_updated`, `room_change`, `device_deactivated`, `segmentation_violation`,
`health_transition`, `alert_raised`, `alert_escalated`, `alert_resolved`, `task_opened`, `task_closed`, and from
`device_event_ingest.yaml` the event's own kind, `rejected` or `safety_dispatch_failed`. A `rejected` event is
`critical` in two cases — a malformed safety event (`propane` / `leak` with a missing / wrongly typed payload field), and
a VALID safety alarm (propane ≥ warn, `water_leak: true`) whose state update was rejected because of an invalid or
> 300 s future timestamp (or a malformed device id) — and `warning` for every other rejection. A
`safety_dispatch_failed` event (review r8) is always `critical`. Inventory-level events use `device_id = 'inventory'`. **Planned, not yet implemented:**
`inventory_load_rejected` (tasks.md T016a — a rejected load currently only fails the run and writes nothing).

Alert kinds: `device_offline`, `segmentation_violation`, `malformed_safety_event` (ingest: one open critical alert
per device and event kind (`alert_key` = `propane` / `leak`), `details.count` incremented per malformed event), and
`safety_event_rejected` (ingest, review r7 P1: a VALID safety alarm whose state update was rejected because of an
invalid / > 300 s future timestamp or a malformed device id; critical, same key and count rules, `details.dispatched`
= whether the safety response ran — it does whenever the device id is well-formed), and `safety_dispatch_failed`
(ingest, review r8 = Codex PR #23 round 5 P1: the safety response for a dispatched alarm exited non-zero, did not end
with run status `ok`, or returned a non-ok result (`status` error / failed, `ok: false`, a non-empty `error`); one open
critical alert per device and event kind (`alert_key` = `propane` / `leak`), `details.count` incremented per failure,
`details.reason` / `rc` / `response` / `state_applied` / `persisted` (`state_update` | `rejection`) / `same_transaction`
/ `timed_out`; review r9: a response that hangs past `dispatch_timeout_s` (trusted workload value, default 60, integer
1..600) has its whole process group terminated and counts as failed (rc 124, reason `timed out`); oversized output
(> 262144 bytes) fails closed — review r10 P2: the cap is enforced WHILE capturing (a bounded copier stores at most 262145 bytes and terminates the process group on overflow, so a faulty response cannot fill the disk), and every termination (timeout or overflow) is SIGTERM to the group, 1 s grace, then SIGKILL to the group even if the top-level process already exited (no TERM-ignoring descendant survives); success is an ALLOWLIST (exit 0, run status `ok`, the final result an OBJECT
(review r11 P1: a scalar such as `"valve_unverified"` or `"ok"`, an array, a number, a boolean or null →
`result_not_object`) whose `status` is ok / success / succeeded / completed / closed / dispatched case-insensitive or,
when `status` is absent, whose `ok` is `true` (a map with neither — `{}`, `{valve: closed}` — → `no_ok_status`: a
safety response must say it succeeded), `ok` absent or true, `error` absent / empty / false — warning, partial,
valve_unverified, degraded, unknown … are failures). Written in ONE explicit transaction
(`BEGIN; … COMMIT;`, step `persist_dispatch`) together with the event / state update (valid ts) or the critical
rejection (invalid / future ts), so `details.state_applied` describes what that same transaction does — a failed
response never drops the event, and a crash can never leave one without the other).

**Safety response playbooks (DRAFT, deferred):** `playbooks/safety/water_leak_response.yaml` and
`playbooks/safety/propane_leak_response.yaml` are unchanged from `main` and are **not yet refactored for noetl 9.20.0**:
they fail strict validation and do not load in the local runtime (scalar HTTP `auth:` values, `kind: python` steps the
local runtime does not run). The owner deferred that refactor to a separate PR under #22 (tasks.md T048). Until then the
ingest's dispatch of a real alarm is recorded as `safety_dispatch_failed` (exit code ≠ 0) instead of aborting the run;
the HA-local / hardware shutoffs stay the primary safety layer (Constitution).

**Bounded dispatch input (review r11 P1 = Codex PR #23 round 8).** The response receives ONLY the validated alarm field
— propane `{ppm}`, leak `{water_leak: true}` — plus the device id, correlation id and the trusted thresholds; the event
payload (vendor metadata of any size) is never forwarded. The serialized dispatch argument is at most 1024 characters by
construction (asserted: if exceeded, the dispatch fails closed via a non-existent response path → `safety_dispatch_failed`,
event still persisted). noetl 9.20 accepts a child's workload only via `--payload` / `--set` (`-i` does not reach the
workload; there is no stdin / file form), so the bound — not a temp file — keeps the command line far below ARG_MAX.
Inbound payloads are bounded too: a serialized payload larger than 65536 BYTES of UTF-8 is never stored or forwarded as
received — a well-formed `leak` / `propane` event keeps only its validated field (still valid, still dispatched; the
event row carries `payload_truncated: true`, `payload_bytes`), every other oversized event (non-safety kinds, malformed
safety events) is rejected (`payload exceeds 65536 bytes`, the `rejected` row keeps at most the first 4096 bytes, cut on
a character boundary; a malformed safety event stays critical). Review r12 P2 (Codex PR #23 round 9): the limit and
`payload_bytes` count UTF-8 bytes (Rhai `.bytes`), not characters — 17,000 emoji are 68,025 bytes (rejected), not 17,025
characters; ASCII payloads keep the same count.

## 5. Playbook inputs and results (local runtime)

| Playbook | Workload inputs (strings) | Result step → shape |
|----------|---------------------------|---------------------|
| `inventory_validate.yaml` | `inventory` (path), `mode` (`git`\|`edge`) | `validate` → `{ok, mode, errors[], warnings[], counts, inventory}` (`inventory` only when ok) |
| `topology_check.yaml` | `inventory`, `mode`, `out_dir`, `write_files` | `topology` → section 2 (`valid: false` + `errors` when validation failed) |
| `health_evaluate.yaml` | `inventory`, `now` (RFC 3339), `events_dir` or `event_files`, `max_event_files` (1000), `max_events` (10000), `observations` (JSON map id→`{last_seen_at, battery_pct, cloud_reachable, ever_seen}`), `previous` (JSON map id→status), `open_alerts` (JSON list of `{device_id, kind, severity?}`) / `open_tasks` (JSON list of `{device_id, kind}`), `unreachable_clouds` (comma list), window overrides incl. `window_minutes_by_type` (JSON map type→minutes), `new_device_grace_minutes` (override), `registered_at` (JSON map id→RFC 3339 time), `correlation_id`, `out_dir` | `evaluate` → `{valid, correlation_id, policy, states, status, transitions, alerts_upsert, alerts_raise, alerts_escalate, alerts_resolve, tasks_open, tasks_resolve, event_input, summary{counts, critical, severity}, sql}` |
| `inventory_load.yaml` | `inventory`, `mode`, `correlation_id`, `out_dir`, `write_files`, `fail_on_invalid`, `apply`, `confirm_apply` | `plan` → `{ok, errors, correlation_id, counts, violations, alerts, critical_violations, warnings, sql}` (`sql: ""` when invalid) |
| `device_health_sweep.yaml` | as `health_evaluate.yaml` + `apply`, `confirm_apply` | `sweep` → the `evaluate` result; an invalid inventory fails the run (step `reject_invalid`, exit 1, review r10 P2): nothing evaluated, written, applied or notified |
| `device_event_ingest.yaml` | `device_id`, `kind`, `ts` (RFC 3339), `correlation_id`, `payload`, `apply` (default `"false"`), `now` (tests only; ignored on apply), trusted config `propane_warn_ppm` (500) / `propane_critical_ppm` (1000) / `dispatch_timeout_s` (60, integer 1..600; never from a message) | `normalize` → `{valid, reject_reasons, severity, malformed_safety, alarm, alarm_rejected, dispatch, reject_severity, reject_alert_kind, thresholds, safety_payload, ts (UTC), now, sql{..., reject}, ...}`; future (> 300 s) or unparseable `ts` → not valid, not applied. Propane severity uses ONLY the trusted thresholds (`ppm` ≥ critical → critical, ≥ warn → warning; both dispatch the propane response with the trusted thresholds); event `alarm_ppm` / threshold fields are ignored. A `propane` / `leak` event with a non-object payload or a missing / wrongly typed `ppm` (finite number ≥ 0; numeric strings are malformed) / `water_leak` (bool) is a malformed safety event: not valid, severity critical, `rejected` event + `malformed_safety_event` alert, never info. Safety actuation is separate from event-time validation (review r7 P1): a valid alarm (propane ≥ warn, `water_leak: true`) with a bad / future `ts` still has `dispatch: true` (`alarm_rejected: true`, `valid: false`, `reject_severity: critical`, `reject_alert_kind: safety_event_rejected`); with `apply` the response runs first, then the state update (valid) or the critical rejection. Review r8: the response runs in its own `noetl run --runtime local` process (`dispatch_safety`, `playbooks/safety/<kind>_response.yaml` relative to the working directory); `dispatch_check` → `{ok, rc, status, reason, timed_out, truncated, response, response_result, state_applied, sql}`; review r9: `dispatch_timeout_s` (trusted, default 60, 1..600) bounds the response process (portable watchdog, whole process group terminated), success is a strict allowlist, and `persist_dispatch` runs `sql` = ONE transaction holding the `safety_dispatch_failed` event + alert (when not ok) AND the state update or the critical rejection. Without a dispatch, `upsert_state` runs `normalize.sql.state_tx` and `reject` runs `normalize.sql.reject` — each also one `BEGIN; … COMMIT;` |
| `device_event_ingest_subscribe.yaml` (DRAFT) | event fields from the subscription message | calls `device_event_ingest.yaml` with `apply: "true"` and `pg_auth: pg_iot` hard-coded after binding |

Event files use the `tests/fixtures/events/*.json` format (`device_id`, `kind`, `ts`, `payload.status`,
`payload.battery_pct`, `payload.last_seen_at`, `payload.cloud_reachable`). They are a local/test input only: a sweep
apply refuses event files and reads previous statuses, open alerts (with severity) / tasks, the latest observation
per device and `device_added` registration times from Postgres in one `kind: postgres` read step (tasks.md T044,
DRAFT until run against the staging database).
