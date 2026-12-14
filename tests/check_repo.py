#!/usr/bin/env python3
"""Lightweight repo checks (stdlib + PyYAML). Exit non-zero on any failure.

- playbooks/**/*.yaml (+ tests/playbooks/**/*.yaml): apiVersion/kind/metadata.name, workflow with `start`, every
  `next` target exists, known tool kinds, DRAFT header (playbooks/ only), `kind: playbook` relative paths exist.
- subscriptions/**/*.yaml: apiVersion/kind/metadata.name, spec.stream/consumer, dispatch.playbook exists.
- config/*.yaml: parses; config/devices.example.yaml static sanity only (sections present, unique device ids,
  credentials are gsm:// references). Inventory VALIDATION lives in playbooks/inventory/inventory_validate.yaml
  (run by tests/run_local.sh), not here.
- Spec 001 is playbook-native: no Python package (`iot/`), no `tests/unit/`, no `kind: python` in
  playbooks/inventory or playbooks/ingest, no .py files besides this checker and spec-kit tooling.
- All text files: no non-placeholder value (any length) under a secret-named key (same vocabulary as `is_secret_key`
  in playbooks/inventory/inventory_validate.yaml), no token shapes, real IPv4/IPv6 addresses, real MACs, rtsp:// with
  credentials. YAML/JSON files are PARSED and every leaf under a secret-named
  key is checked — block scalars (`|`, `>`), lists and nested mappings included (review r5 P2). A generic
  `credential:` alias is allowed only where NoETL resolves it: `workflow[*].tool.auth.credential` in a Playbook, with a
  plain alias id. Other text files are scanned line by line, with the same rule for block scalars / flow collections.
  A collection embedded anywhere on a line (`{"api_key": ["..."]}` in markdown, comments, fixtures) is extracted
  (balanced brackets, quotes respected) and parsed; every leaf must be a placeholder, and an unparseable or unclosed
  embedded collection under a secret-named key fails closed (review r6 P2). Multi-line values are followed
  statefully (review r7 P2): a whole-line `key:` with a sequence at the same indentation, an indented block, or a
  flow collection opening on that / the next line and closing lines later, and keys inside a line (JSON) whose value
  continues on following lines; the secret / SSID context is kept through nested lists and maps.
- Review r13 (Codex PR #23 round 10): every DECODED string scalar of a YAML/JSON file (and every escaped JSON string
  literal in other text) gets the same text checks as a raw line; query parameter names are form-decoded ('+', %2B,
  %20 -> space). URL HOSTS in inventory / config YAML only (config/**, tests/fixtures/inventory/**, inventory-shaped
  documents): every scheme:// and // authority and bare *_host fields must name a placeholder or a documentation-
  reserved host (see host_allowed); prose and doc links elsewhere are out of scope.
- SSIDs (SC-004): any value under an SSID-named key (ssid, wifi_ssid, ssid_guest, wifiSsid, ...) must be a
  placeholder: <...>, ${...}, {{ ... }}, example-/placeholder-/dummy- prefixed names or REDACTED (structural + line).
  A built-in self-test pins the scanner on bad/good samples built at run time.
- specs/*/spec.md: mandatory spec-template sections; tests/acceptance/*.md reference an existing spec.
"""
from __future__ import annotations

import ipaddress
import json
import re
import sys
from pathlib import Path
from urllib.parse import unquote, unquote_plus

try:
    import yaml
except ImportError:  # pragma: no cover
    print("PyYAML is required: pip install pyyaml", file=sys.stderr)
    sys.exit(2)

ROOT = Path(__file__).resolve().parent.parent
errors: list[str] = []

TOOL_KINDS = {"noop", "shell", "http", "postgres", "duckdb", "python", "playbook", "sink", "rhai", "agent", "mcp", "auth"}
SPEC001_PLAYBOOK_DIRS = ("playbooks/inventory", "playbooks/ingest")  # local-runnable: no `kind: python`
# .noetl/ is the git-ignored local output dir (generated SQL, topology, test fixtures with runtime-built values)
SKIP_DIRS = {".git", "node_modules", ".venv", "__pycache__", ".noetl"}
TEXT_SUFFIXES = {".md", ".yaml", ".yml", ".json", ".sql", ".py", ".sh", ".txt", ".toml", ".cfg", ".ini", ""}

SPEC_SECTIONS = [
    "# Feature Specification:",
    "**Feature Branch**:",
    "**Created**:",
    "**Status**:",
    "## User Scenarios & Testing *(mandatory)*",
    "### User Story 1",
    "**Acceptance Scenarios**:",
    "### Edge Cases",
    "## Requirements *(mandatory)*",
    "### Functional Requirements",
    "## Success Criteria *(mandatory)*",
    "### Measurable Outcomes",
    "## Assumptions",
]


def err(path: Path, msg: str) -> None:
    errors.append(f"{path.relative_to(ROOT)}: {msg}")


def load_yaml(path: Path):
    try:
        return yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as e:
        err(path, f"invalid YAML: {e}")
        return None


def check_header(path: Path, doc, api: str, kind: str) -> bool:
    if not isinstance(doc, dict):
        err(path, "top level must be a mapping")
        return False
    if doc.get("apiVersion") != api:
        err(path, f"apiVersion must be {api!r}")
    if doc.get("kind") != kind:
        err(path, f"kind must be {kind!r}")
    if not (isinstance(doc.get("metadata"), dict) and doc["metadata"].get("name")):
        err(path, "metadata.name is required")
    return True


def next_targets(nxt) -> list[str]:
    if nxt is None:
        return []
    if isinstance(nxt, dict):
        arcs = nxt.get("arcs", [])
    elif isinstance(nxt, list):
        arcs = nxt
    else:
        return ["<invalid next>"]
    out = []
    for arc in arcs:
        out.append(arc.get("step") if isinstance(arc, dict) else "<invalid arc>")
    return out


def check_playbooks() -> int:
    files = sorted((ROOT / "playbooks").glob("**/*.yaml")) + sorted((ROOT / "tests" / "playbooks").glob("**/*.yaml"))
    for path in files:
        rel = path.relative_to(ROOT).as_posix()
        if rel.startswith("playbooks/") and "DRAFT" not in path.read_text(encoding="utf-8").splitlines()[0]:
            err(path, "first line must be the DRAFT header comment")
        doc = load_yaml(path)
        if doc is None or not check_header(path, doc, "noetl.io/v2", "Playbook"):
            continue
        wf = doc.get("workflow")
        if not isinstance(wf, list) or not wf:
            err(path, "workflow must be a non-empty list")
            continue
        names = [s.get("step") for s in wf if isinstance(s, dict)]
        if len(names) != len(set(names)):
            err(path, "duplicate step names")
        if "start" not in names:
            err(path, "workflow must contain a `start` step")
        for step in wf:
            if not isinstance(step, dict) or not step.get("step"):
                err(path, "every workflow item needs `step`")
                continue
            tool = step.get("tool") or {}
            kind = tool.get("kind")
            if kind not in TOOL_KINDS:
                err(path, f"step {step['step']}: unknown tool kind {kind!r}")
            if kind == "python" and rel.startswith(SPEC001_PLAYBOOK_DIRS):
                err(path, f"step {step['step']}: `kind: python` is not allowed in spec 001 playbooks "
                          "(must run with `noetl run --runtime local`; use kind: rhai)")
            sub = tool.get("path")
            if kind == "playbook" and isinstance(sub, str) and "{{" not in sub and sub.endswith(".yaml") \
                    and not (path.parent / sub).resolve().is_file():
                err(path, f"step {step['step']}: sub-playbook {sub!r} not found")
            for t in next_targets(step.get("next")):
                if t not in names:
                    err(path, f"step {step['step']}: next target {t!r} does not exist")
    return len(files)


def check_subscriptions() -> int:
    files = sorted((ROOT / "subscriptions").glob("**/*.yaml"))
    for path in files:
        doc = load_yaml(path)
        if doc is None or not check_header(path, doc, "noetl.io/v1", "Subscription"):
            continue
        spec = doc.get("spec") or {}
        for key in ("source", "stream", "consumer", "auth"):
            if not spec.get(key):
                err(path, f"spec.{key} is required")
        pb = (spec.get("dispatch") or {}).get("playbook")
        if not pb or not (path.parent / pb).resolve().is_file():
            err(path, f"dispatch.playbook {pb!r} not found")
    return len(files)


# --- secret / real-data scan -------------------------------------------------
# review r12 P2 (Codex PR #23 round 9): a placeholder must occupy the COMPLETE value — one <...> (no `<A><B>`, no
# prefix / suffix), one {{ ... }} template (no `{{ a }}x{{ b }}`), one ${VAR} / $VAR
PLACEHOLDER = re.compile(r"^(<[^<>]+>|\{\{(?:(?!\}\}).)*\}\}|gsm://\S+|\$\{[A-Za-z_][A-Za-z0-9_]*\}|\$[A-Za-z_][A-Za-z0-9_]*"
                         r"|\*+|x+|\.\.\.|changeme-placeholder)$", re.I)
# Secret-key vocabulary: the SAME rule as `is_secret_key` in playbooks/inventory/inventory_validate.yaml (keep the two
# in sync; selftest_scanner() pins it). The key is snake-cased first (wifiPassword -> wifi_password, api-key -> api_key).
SECRET_FRAGMENTS = (
    "passw", "passphrase", "passcode", "pwd", "secret", "token", "apikey", "api_key", "access_key", "accesskey",
    "private_key", "privatekey", "psk", "wpa", "wifi_key", "wifikey", "lock_code", "lockcode", "credential",
    "otp_seed", "client_key", "bearer",
    # Zigbee / Z-Wave / Thread / BLE key material
    "network_key", "networkkey", "encryption_key", "encryptionkey", "install_code", "installcode", "link_key", "linkkey",
)
SECRET_PARTS = {"pw", "pin", "pincode", "passwd"}
NOT_PASS = ("bypass", "compass")
# `key: value` / `key = value` / `"key": "value"` pairs anywhere on a line (YAML block + flow, JSON, env/shell)
KV = re.compile(r"""(?:^|[\s{,\[(`])["'`]?([A-Za-z][A-Za-z0-9_-]*)["'`]?\s*[:=](?![:=/])[ \t]*("[^"]*"|'[^']*'|[^\s,}\]#`]*)""")
# values that are not secret material: empty, YAML null/bool, block scalar markers, nested flow collections
NON_SECRET_VALUES = re.compile(r"^(|null|~|true|false|\||>|[\[{(].*)$", re.I)
# `credential: ha_token` names an alias the runtime resolves: allowed ONLY at workflow[*].tool.auth.credential of a
# Playbook (structural scan) and only as a plain lower-case alias id; anywhere else it is a secret-named key
ALIAS_VALUE = re.compile(r"^[a-z][a-z0-9_]*$")
# SSID values (SC-004): the generic placeholders plus example-/placeholder-/dummy- names and REDACTED
SSID_PLACEHOLDER = re.compile(r"^(?:(?:example|placeholder|dummy)[-_][A-Za-z0-9_-]*|redacted)$", re.I)
STRUCTURED_SUFFIXES = {".yaml", ".yml", ".json"}


def snake(key: str) -> str:
    out, prev = [], ""
    for c in key:
        if c.isupper() and (prev.islower() or prev.isdigit()):
            out.append("_")
        out.append(c)
        prev = c
    return "".join(out).lower().replace("-", "_")


SEPARATORS = re.compile(r"[-_. ]+")
# fragments too short to match ACROSS a camelCase word boundary in the lower-case form (rawPath -> rawpath holds `wpa`):
# there they only count at the start or end of a separator-delimited part
SHORT_FRAGMENTS = frozenset({"psk", "wpa", "pwd"})


def key_forms(key: str) -> tuple[str, str]:
    """Review r12 P2 (Codex PR #23 round 9): BOTH forms of a name are compared — the camel-to-snake form
    (wifiPassword -> wifi_password) and the plain lower-case form with separators (- _ . space) normalised to `_`
    (ToKeN -> token, aPiKeY -> apikey; the snake form of those is to_ke_n / a_pi_ke_y and matched nothing)."""
    return SEPARATORS.sub("_", snake(key)), SEPARATORS.sub("_", key.lower())


def _secret_form(s: str, lower: bool) -> bool:
    parts = s.split("_")
    for f in SECRET_FRAGMENTS:
        if lower and f in SHORT_FRAGMENTS:
            if any(p.startswith(f) or p.endswith(f) for p in parts):
                return True
        elif f in s:
            return True
    # run-together `*pass` tokens (adminpass, wifipass, rootPass) but not bypass / compass; pw / pin / passwd parts
    return any(p in SECRET_PARTS or (p.endswith("pass") and p not in NOT_PASS) for p in parts)


def is_secret_key(key: str) -> bool:
    sn, lo = key_forms(key)
    if sn == "credential_alias" or lo in ("credential_alias", "credentialalias"):
        return False
    return _secret_form(sn, False) or _secret_form(lo, True)


def is_ssid_key(key: str) -> bool:
    return "ssid" in snake(key)


def ssid_message(key: str) -> str:
    return f"SSID-like `{key}` with a real-looking value (use <SSID>, example-..., placeholder-... or REDACTED)"


TOKEN_SHAPES = re.compile(
    r"(ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|AKIA[0-9A-Z]{16}|sk-[A-Za-z0-9]{20,}|xox[bap]-[A-Za-z0-9-]{10,}"
    r"|AIza[0-9A-Za-z_\-]{30,}|-----BEGIN [A-Z ]*PRIVATE KEY-----|eyJ[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{20,})")
# dotted quads, parsed by hand (review r8 P2): an address may end a sentence (`10.1.2.3.`), but not continue a longer
# dotted number (`1.2.3.4.5`)
IPV4 = re.compile(r"(?<![\d.])(\d{1,3}(?:\.\d{1,3}){3})(?!\.?\d)")
# `v1.0.0.1` / `V10.20.30.40`: a version token (a lone v/V right before the quad), not an address
IPV4_VERSION_PREFIX = re.compile(r"(?:^|[^A-Za-z0-9_])[vV]$")
MAC = re.compile(r"(?<![0-9A-Fa-f:])((?:[0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2})(?![0-9A-Fa-f:])")
# Review r12 P2 (Codex PR #23 round 9): userinfo with a PASSWORD in any URL authority — every scheme (http, https,
# ftp, mqtt, amqp, postgres, rtsp, ...) and scheme-relative `//authority` (start of text or after a non-word,
# non-`/` `:` character) — and the unambiguous bare form `user:password@host` followed by a path or a port. The
# password part may be a complete placeholder (<...>, ${...}, {{...}}, REDACTED). E-mail addresses, `user@host` and
# ssh remotes (`git@host:org/repo`) have no password and are not reported. Same rule as userinfo_problems in
# playbooks/inventory/inventory_validate.yaml (which, at runtime, rejects ANY userinfo in a `scheme://` or `//`
# authority).
URL_AUTHORITY = re.compile(r"(?:(?<![A-Za-z0-9+.\-])[A-Za-z][A-Za-z0-9+.\-]*:|(?<![A-Za-z0-9_/:.\-]))//([^/\s?#\"'`]*)")
BARE_USERINFO = re.compile(r"(?<![A-Za-z0-9_.~+\-/:@])[A-Za-z][A-Za-z0-9_.~\-]*:([^\s/@:]+)@"
                           r"(?:[A-Za-z0-9][A-Za-z0-9.\-]*|<[^<>\s]+>)(?=:\d{1,5}(?!\d)|/)")
DOC_PREFIXES = ((192, 0, 2), (198, 51, 100), (203, 0, 113))  # RFC 5737 documentation ranges, as octets
DOC_NETS6 = (ipaddress.ip_network("2001:db8::/32"),)  # RFC 3849
# IPv6 candidates: hex groups with >= 2 colons, validated with ipaddress (MACs and clock times are not valid IPv6)
IPV6 = re.compile(r"(?<![0-9A-Za-z_:.])((?:[0-9A-Fa-f]{0,4}:){2,7}[0-9A-Fa-f]{0,4})(?![0-9A-Za-z_:])")
# Review r11 P2 (Codex PR #23 round 8): credentials in URL QUERY parameters / FRAGMENTS. Every `name=value` after the
# first `?` or `#` on a line (separators ? # & ;, so form-encoded fields inside a fragment count too) is checked; the
# SAME rule as query_secret_params in playbooks/inventory/inventory_validate.yaml (keep both in sync): a secret-named
# parameter (is_secret_key vocabulary + QUERY_SECRET_NAMES + *_sig / *_signature; case-insensitive, '-' read as '_',
# percent-decoded) whose value is not an approved placeholder is reported by NAME, never by value.
# Review r13 P2 (Codex PR #23 round 10): '+' belongs to a parameter name, and names are FORM-decoded (form_name)
QUERY_PARAM = re.compile(r"[?#&;]([A-Za-z0-9_.%+\[\]-]{1,64})=(\{\{.*?\}\}[^&#;?\s\"'`]*|[^&#;?\s\"'`]*)")
QUERY_SECRET_NAMES = frozenset({
    "key", "sig", "signature", "auth", "authorization", "session", "sessionid", "session_id", "sid", "pass", "passwd",
    "pwd", "credential", "credentials", "bearer", "secret", "password"})
QUERY_PLACEHOLDER_PREFIXES = ("example-", "example_", "placeholder-", "placeholder_", "dummy-", "dummy_")
FIELD_NAME = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def form_name(name: str) -> str:
    """A query parameter name as a form decoder reads it (review r13 P2): '+' is a space, percent escapes decoded, and
    a decoded '+' (%2B) is read as a space too — `access+token`, `access%2Btoken`, `access%20token` all become
    `access token`, which key_forms normalises to `access_token`."""
    return unquote_plus(name).replace("+", " ")


def is_secret_param(name: str) -> bool:
    raw = form_name(name).replace("[]", "")
    if not raw:
        return False
    return is_secret_key(raw) or any(n in QUERY_SECRET_NAMES or n.endswith(("_sig", "_signature")) for n in key_forms(raw))


# a COMPLETE placeholder (review r12 P2): exactly one <...>, ${...} or {{ ... }} occupying the whole value
FULL_PLACEHOLDER = re.compile(r"^(<[^<>]+>|\$\{[^{}]+\}|\{\{(?:(?!\}\}).)*\}\}|gsm://\S+)$")


def is_full_placeholder(s: str) -> bool:
    return bool(FULL_PLACEHOLDER.match(s)) or s.lower() == "redacted"


def is_query_placeholder(value: str) -> bool:
    """Approved placeholder values: empty, <...>, ${...}, {{ ... }}, gsm://..., REDACTED — each occupying the
    COMPLETE value (review r12 P2: `<TOKEN>suffix`, `${X}tail`, `<A><B>` are literals) — and the example- /
    placeholder- / dummy- prefixes (percent-decoded first)."""
    s = unquote(value).strip()
    if not s or is_full_placeholder(s):
        return True
    return s.lower().startswith(QUERY_PLACEHOLDER_PREFIXES)


def userinfo_problems(line: str) -> list[str]:
    out = []
    for m in URL_AUTHORITY.finditer(line):
        auth = m.group(1)
        at = auth.rfind("@")
        if at < 0 or ":" not in auth[:at]:
            continue
        pw = auth[:at].split(":", 1)[1]
        if pw and not is_full_placeholder(unquote(pw)):
            out.append("URL with embedded credentials (user:password@ in the authority; use a credential alias)")
            return out
    for m in BARE_USERINFO.finditer(line):
        if not is_full_placeholder(unquote(m.group(1))):
            out.append("user:password@host with a literal password (use a credential alias)")
            return out
    return out


def query_secret_params(line: str) -> list[str]:
    starts = [i for i in (line.find("?"), line.find("#")) if i >= 0]
    if not starts:
        return []
    names: list[str] = []
    for m in QUERY_PARAM.finditer(line, min(starts)):
        name = form_name(m.group(1))
        if is_secret_param(name) and not is_query_placeholder(m.group(2)):
            label = name if FIELD_NAME.match(name) else "<param>"
            if label not in names:
                names.append(label)
    return names


def ipv4_problem(line: str, m) -> str | None:
    """Review r8 P2 (Codex PR #23 round 5): EVERY valid dotted quad is a real-looking address except the explicit
    allowlist — RFC 5737 documentation ranges, loopback 127.0.0.0/8 and the unspecified 0.0.0.0. Parsed by hand, so
    CGNAT 100.64.0.0/10 (neither `is_private` nor `is_global` for ipaddress), multicast / reserved ranges and
    leading-zero forms (`010.000.000.001`, which ipaddress refuses) are no longer skipped. A leading-zero octet is
    rejected even inside the allowlist (ambiguous: some parsers read it as octal). Not addresses: an octet > 255
    (`1.2.3.400`), five or more parts (`1.2.3.4.5`), a `v`/`V` version token (`v1.0.0.1`)."""
    parts = m.group(1).split(".")
    octs = [int(p) for p in parts]
    if any(n > 255 for n in octs) or IPV4_VERSION_PREFIX.search(line[:m.start(1)]):
        return None
    if any(len(p) > 1 and p[0] == "0" for p in parts):
        return "non-canonical IPv4 address with leading-zero octets (use 192.0.2.x / 198.51.100.x / 203.0.113.x or 10.0.X.Y)"
    if tuple(octs[:3]) in DOC_PREFIXES or octs[0] == 127 or octs == [0, 0, 0, 0]:
        return None
    return f"real-looking IP {m.group(1)} (use 192.0.2.x / 198.51.100.x / 203.0.113.x or 10.0.X.Y)"


def kv_message(key: str) -> str:
    return f"credential-like `{key}` with a non-placeholder value (use <PLACEHOLDER> or gsm://<GCP_PROJECT>/...)"


def kv_matches(line: str):
    """Every `key: value` pair, overlapping ones included: the search resumes at the START of each value, so the keys
    inside an embedded collection (`example: {"token": ...}`) are matched too (review r6 P2)."""
    pos = 0
    while True:
        m = KV.search(line, pos)
        if not m:
            return
        yield m
        pos = max(m.start(2), m.start() + 1)


def scan_line(line: str, alias_ok: frozenset = frozenset(), multiline: bool = False) -> list[str]:
    """Problems on one text line. Messages name the key, never the value. `alias_ok`: alias ids the structural pass
    saw at a validated NoETL auth location of the same file (only those may follow `credential:` on a line).
    `multiline`: the caller follows collections that do not close on this line (block_problems /
    continuation_problems); otherwise such a collection fails closed here, unless it is a whole-line `key: [`."""
    out: list[str] = []
    for m in kv_matches(line):
        key, raw = m.group(1), m.group(2).strip()
        secret, ssid = is_secret_key(key), is_ssid_key(key)
        if not (secret or ssid):
            continue
        quoted = len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in "\"'"
        val = raw[1:-1].strip() if quoted else raw
        if not quoted and opens_flow(raw):
            # an embedded flow collection (review r6 P2): extract it (balanced, quotes respected) and check every leaf
            verdict = embedded_collection_ok(line, m.start(2), leaves_check(key, secret))
            if verdict is None:
                # unclosed on this line: followed across lines by block_problems / continuation_problems
                bm = BLOCK_KEY.match(line)
                if multiline or (bm and bm.group(3) == key):
                    continue
                out.append((kv_message(key) if secret else ssid_message(key)) + " (unparseable embedded collection)")
            elif not verdict:
                out.append((kv_message(key) if secret else ssid_message(key)) + " (embedded collection)")
            continue
        if not quoted and NON_SECRET_VALUES.match(val):
            continue
        if quoted and val == "":
            continue
        if secret:
            if PLACEHOLDER.match(val) or (snake(key) == "credential" and val in alias_ok):
                continue
            # any non-placeholder value under a secret-named key, regardless of length (PIN 1234, short tokens)
            out.append(kv_message(key))
        elif not is_ssid_placeholder(val):
            out.append(ssid_message(key))
    if TOKEN_SHAPES.search(line):
        out.append("string looks like a real credential/token")
    out += userinfo_problems(line)
    for name in query_secret_params(line):
        out.append(f"literal credential in URL query/fragment parameter `{name}` (use <PLACEHOLDER>, ${{VAR}} or a gsm:// alias)")
    for m in IPV4.finditer(line):
        problem = ipv4_problem(line, m)
        if problem:
            out.append(problem)
    for m in IPV6.finditer(line):
        try:
            ip6 = ipaddress.IPv6Address(m.group(1))
        except ValueError:
            continue
        if any(ip6 in net for net in DOC_NETS6) or ip6.is_loopback or ip6.is_unspecified:
            continue
        out.append("real-looking IPv6 address (use the 2001:db8::/32 documentation range)")
    for m in MAC.finditer(line):
        if not m.group(1).lower().replace("-", ":").startswith("aa:bb:cc"):
            out.append(f"MAC {m.group(1)} must use aa:bb:cc:.. placeholder prefix")
    return out


# --- structural secret scan (review r5 P2) -----------------------------------------------------------------
def is_placeholder_scalar(v) -> bool:
    """A leaf under a secret-named key: null / bool / empty / <PLACEHOLDER> / {{ template }} / gsm:// / ${VAR}.
    Numbers are NOT placeholders (PIN 1234); a multi-line block scalar is checked as one stripped string."""
    if v is None or isinstance(v, bool):
        return True
    if isinstance(v, (int, float)):
        return False
    s = str(v).strip()
    return s == "" or bool(PLACEHOLDER.match(s))


def is_ssid_placeholder(v) -> bool:
    if v is None or isinstance(v, bool):
        return True
    if isinstance(v, (int, float)):
        return False
    s = str(v).strip()
    return s == "" or bool(PLACEHOLDER.match(s)) or bool(SSID_PLACEHOLDER.match(s))


# Review r8 P2 (Codex PR #23 round 5): mapping KEYS under an SSID- or secret-named key are data too (`ssid_map:
# {<real SSID>: ...}`, `api_keys: {<short key>: ...}`), at any depth. Review r9 P2 (Codex PR #23 round 6): the
# exceptions are PATH-SPECIFIC, each valid only in its own declared field (keep in sync with `ssid_leaves_bad` in
# playbooks/inventory/inventory_validate.yaml, which checks ssid_by_vlan keys against the inventory's DECLARED VLANs):
#   - VLAN names (mgmt, iot, cameras, guest) only as the DIRECT keys of `ssid_by_vlan`;
#   - radio band ids only as the DIRECT keys of `ssid_by_band`;
#   - credential metadata names (`ref`, `value`, `type`, ...) only inside a REFERENCE OBJECT: a mapping made of those
#     names alone, with placeholder values, whose `ref` / `value` is a reference (gsm://..., {{ template }}, ${VAR});
#   - alias ids only as the keys of the declared credential-alias map `credentials:` whose value is a gsm:// reference
#     or a reference object.
# Every other key below an SSID- or secret-named key must itself be a placeholder (<...>, {{...}}, ${...}, example-,
# placeholder-, dummy-, REDACTED).
VLAN_KEYS = frozenset({"mgmt", "iot", "cameras", "guest"})
BAND_KEYS = frozenset({"b24", "b5", "b6", "2g", "5g", "6g", "2ghz", "24ghz", "2_4ghz", "5ghz", "6ghz"})
SSID_FIELD_KEYS = {"ssid_by_vlan": VLAN_KEYS, "ssid_by_band": BAND_KEYS}
SECRET_META_KEYS = frozenset({"value", "ref", "type", "kind", "alias", "source", "provider", "format", "name", "env",
                              "path", "version"})
REF_FIELDS = frozenset({"ref", "value"})
REFERENCE = re.compile(r"^(\{\{.*\}\}|gsm://\S+|\$\{?[A-Z_][A-Z0-9_]*\}?)$")
ALIAS_MAP_KEYS = frozenset({"credentials"})


def is_reference_object(v) -> bool:
    """A credential reference object: only metadata keys, placeholder values, and a `ref` / `value` that IS a
    reference (gsm://..., {{ template }}, ${VAR}) — not merely a <PLACEHOLDER>."""
    if not isinstance(v, dict) or not v:
        return False
    if not all(isinstance(k, str) and snake(k) in SECRET_META_KEYS and is_placeholder_scalar(x) for k, x in v.items()):
        return False
    return any(snake(k) in REF_FIELDS and isinstance(x, str) and bool(REFERENCE.match(x.strip())) for k, x in v.items())


def ssid_leaves_ok(v, field=None) -> bool:
    """Every key and leaf below the SSID-named key `field` is a placeholder; the direct keys of ssid_by_vlan /
    ssid_by_band may also be VLAN names / band ids (and only those)."""
    allowed = SSID_FIELD_KEYS.get(snake(field), frozenset()) if isinstance(field, str) else frozenset()
    if isinstance(v, dict):
        return all((is_ssid_placeholder(k) or (isinstance(k, str) and snake(k) in allowed)) and ssid_leaves_ok(x)
                   for k, x in v.items())
    if isinstance(v, list):
        return all(ssid_leaves_ok(x) for x in v)
    return is_ssid_placeholder(v)


def balanced_collection(line: str, start: int):
    """The flow collection starting at line[start] ('[' or '{'), up to its matching close bracket, quotes respected;
    None when it is not closed on this line."""
    depth, quote, i = 0, "", start
    while i < len(line):
        c = line[i]
        if quote:
            if c == "\\" and quote == '"':
                i += 2
                continue
            if c == quote:
                quote = ""
        elif c in "\"'":
            quote = c
        elif c in "[{":
            depth += 1
        elif c in "]}":
            depth -= 1
            if depth == 0:
                return line[start:i + 1]
        i += 1
    return None


def embedded_collection_ok(line: str, start: int, leaves_ok):
    """True / False for a parsed embedded collection, None when it is unclosed on the line. Unparseable => False
    (fail closed)."""
    sub = balanced_collection(line, start)
    if sub is None:
        return None
    try:
        val = yaml.safe_load(sub)
    except yaml.YAMLError:
        return False
    return leaves_ok(val)


def secret_leaves_ok(v, parent=None) -> bool:
    """Every key and leaf below the secret-named key `parent` is a placeholder; reference objects and the declared
    credential-alias map are the only places where non-placeholder keys are allowed (see is_reference_object)."""
    if isinstance(v, dict):
        if is_reference_object(v):
            return True
        alias_map = isinstance(parent, str) and snake(parent) in ALIAS_MAP_KEYS
        for k, x in v.items():
            if alias_map and isinstance(k, str) and ALIAS_VALUE.match(k) and (
                    (isinstance(x, str) and x.startswith("gsm://")) or is_reference_object(x)):
                continue
            if not is_placeholder_scalar(k) or not secret_leaves_ok(x):
                return False
        return True
    if isinstance(v, list):
        return all(secret_leaves_ok(x) for x in v)
    return is_placeholder_scalar(v)


def leaves_check(key: str, secret: bool):
    """The key/leaf check for the value of `key` (secret wins over SSID, as everywhere in this scanner)."""
    return (lambda val: secret_leaves_ok(val, key)) if secret else (lambda val: ssid_leaves_ok(val, key))


def is_auth_alias_location(doc, path: tuple) -> bool:
    """`credential` is resolved as an alias by NoETL only at workflow[i].tool.auth.credential of a Playbook."""
    return (isinstance(doc, dict) and doc.get("kind") == "Playbook" and len(path) == 5 and path[0] == "workflow"
            and isinstance(path[1], int) and path[2:] == ("tool", "auth", "credential"))


def dotted(path: tuple) -> str:
    return "".join(f"[{p}]" if isinstance(p, int) else (f".{p}" if i else str(p)) for i, p in enumerate(path))


def structural_problems(doc) -> tuple[list[str], set[str]]:
    """Every value under a secret-named key (any depth; block scalars and collections included) must consist of
    placeholders only. Returns (problems naming the key path, alias ids seen at validated auth locations)."""
    problems: list[str] = []
    aliases: set[str] = set()

    def walk(node, path):
        if isinstance(node, dict):
            for k, v in node.items():
                kp = path + (k,)
                if isinstance(k, str) and is_ssid_key(k) and not is_secret_key(k):
                    if not ssid_leaves_ok(v, k):
                        problems.append(ssid_message(dotted(kp)) + " (structural)")
                    continue
                if isinstance(k, str) and is_secret_key(k):
                    if snake(k) == "credential" and is_auth_alias_location(doc, kp) and isinstance(v, str) \
                            and ALIAS_VALUE.match(v):
                        aliases.add(v)
                        continue
                    if not secret_leaves_ok(v, k):
                        problems.append(kv_message(dotted(kp)) + " (structural)")
                    continue
                walk(v, kp)
        elif isinstance(node, list):
            for i, x in enumerate(node):
                walk(x, path + (i,))

    walk(doc, ())
    return problems, aliases


# line mode (non-YAML text): a secret-named key whose value is a block scalar, a block collection or a flow collection
BLOCK_KEY = re.compile(r"""^(\s*)(-\s+)?["']?([A-Za-z][A-Za-z0-9_-]*)["']?\s*:(?:\s+(.*?))?\s*$""")
BLOCK_START = re.compile(r"^([|>][+-]?[0-9]?\s*(#.*)?|[\[{].*|#.*)?$")
# a multi-line value is followed for at most this many lines; an unclosed collection beyond it fails closed
MAX_CONTINUATION_LINES = 400


def indent_of(line: str) -> int:
    return len(line) - len(line.lstrip())


def opens_flow(s: str) -> bool:
    """`s` (left-stripped) starts a flow collection ('[' / '{'), not a `{{ template }}`."""
    return s[:1] != "" and s[:1] in "[{" and not s.startswith("{{")


def next_nonblank(lines: list[str], i: int):
    for j in range(i + 1, min(len(lines), i + 1 + MAX_CONTINUATION_LINES)):
        if lines[j].strip():
            return j
    return None


def multiline_flow(lines: list[str], i: int, col: int):
    """The flow collection starting at lines[i][col], possibly spanning lines (balanced brackets, quotes respected).
    (True, value) when it parses, (False, None) when unclosed or unparseable (callers fail closed)."""
    text = "\n".join([lines[i][col:]] + lines[i + 1:i + 1 + MAX_CONTINUATION_LINES])
    sub = balanced_collection(text, 0)
    if sub is None:
        return False, None
    for cand in (sub, " ".join(x.strip() for x in sub.splitlines())):
        try:
            return True, yaml.safe_load(cand)
        except yaml.YAMLError:
            continue
    return False, None


def flow_verdict(lines: list[str], i: int, col: int, key: str, msg, leaves_ok) -> list[str]:
    ok, val = multiline_flow(lines, i, col)
    if not ok:
        return [msg(key) + " (unclosed or unparseable multi-line collection)"]
    return [] if leaves_ok(val) else [msg(key) + " (multi-line collection value)"]


QUOTED_HEAD = re.compile(r"""^("(?:[^"\\]|\\.)*"|'[^']*')""")


def next_line_value(lines: list[str], i: int, key: str, msg, leaves_ok) -> list[str]:
    """The value of a key that ends line i: a flow collection or a quoted scalar starting the next non-blank line."""
    j = next_nonblank(lines, i)
    if j is None:
        return []
    nxt = lines[j].lstrip()
    if opens_flow(nxt):
        return flow_verdict(lines, j, indent_of(lines[j]), key, msg, leaves_ok)
    if nxt[:1] not in "\"'":
        return []
    q = QUOTED_HEAD.match(nxt)
    if not q:
        return [msg(key) + " (unclosed quoted value on the next line)"]
    try:
        val = yaml.safe_load(q.group(1))
    except yaml.YAMLError:
        return [msg(key) + " (unparseable quoted value on the next line)"]
    return [] if leaves_ok(val) else [msg(key) + " (value on the next line)"]


def block_problems(lines: list[str], i: int) -> list[str]:
    """Whole-line `key:` (YAML-ish) with a secret/SSID-named key: the value is followed statefully across lines —
    a block scalar, an indented block, a sequence at the SAME indentation as the key (`api_key:\\n- x`, valid YAML),
    or a flow collection that opens on this or the next line and closes lines later (review r7 P2)."""
    m = BLOCK_KEY.match(lines[i])
    if not m or not (is_secret_key(m.group(3)) or is_ssid_key(m.group(3))):
        return []
    key = m.group(3)
    secret = is_secret_key(key)
    msg = kv_message if secret else ssid_message
    leaves_ok = leaves_check(key, secret)
    rest = m.group(4) or ""
    if not BLOCK_START.match(rest):
        return []  # a plain scalar: scan_line's KV rule handles it
    if opens_flow(rest):
        return flow_verdict(lines, i, lines[i].rindex(rest), key, msg, leaves_ok)
    base = len(m.group(1))
    item = bool(m.group(2))  # `- key:` — a same-indent `- ` line is the NEXT item of the outer list, not our value
    block: list[str] = []
    same_seq = False
    for nxt in lines[i + 1:i + 1 + MAX_CONTINUATION_LINES]:
        if nxt.strip():
            ind = indent_of(nxt)
            if ind < base or (ind == base and (item or not re.match(r"-(\s|$)", nxt.lstrip()))):
                break
            if ind == base:
                same_seq = True
        block.append(nxt[base:] if len(nxt) > base else "")
    while block and not block[-1].strip():
        block.pop()
    if not block and not rest.strip().startswith(("|", ">")):
        # `"api_key":` then the collection / quoted scalar on the next line at any indentation (JSON-ish)
        return next_line_value(lines, i, key, msg, leaves_ok)
    head = (" " * len(m.group(2) or "")) + key + ": " + rest
    try:
        doc = yaml.safe_load("\n".join([head] + block))
    except yaml.YAMLError:
        return [msg(key) + " (unparseable block value)"]
    val = doc.get(key) if isinstance(doc, dict) else None
    if same_seq and not isinstance(val, list):
        return [msg(key) + " (unparseable block value)"]
    return [] if leaves_ok(val) else [msg(key) + " (block/collection value)"]




def continuation_problems(lines: list[str], i: int) -> list[str]:
    """Secret/SSID-named keys INSIDE a line (JSON / flow text, `{"auth": {"token":` ...) whose value does not end on
    this line: an unclosed collection is followed to its closing bracket; an empty value takes the collection or the
    quoted scalar that starts the next non-blank line. Context is kept through nested lists / maps (review r7 P2)."""
    out: list[str] = []
    line = lines[i]
    bm = BLOCK_KEY.match(line)
    whole = bm.group(3) if bm else None
    for m in kv_matches(line):
        key = m.group(1)
        if key == whole and m.start(1) <= len(bm.group(1)) + len(bm.group(2) or "") + 1:
            continue  # the whole-line key: block_problems
        secret, ssid = is_secret_key(key), is_ssid_key(key)
        if not (secret or ssid):
            continue
        msg = kv_message if secret else ssid_message
        leaves_ok = leaves_check(key, secret)
        rest = line[m.start(2):].strip()
        if opens_flow(rest):
            if balanced_collection(line, m.start(2)) is None:
                out += flow_verdict(lines, i, m.start(2), key, msg, leaves_ok)
            continue
        if rest and not rest.startswith("#"):
            continue  # a value on this line: scan_line
        out += next_line_value(lines, i, key, msg, leaves_ok)
    return out


# --- decoded string scalars (review r13 P2, Codex PR #23 round 10) ------------------------------------------------
# A credential may only be visible AFTER YAML / JSON escape decoding (`to\u006ben=...`, `admin:...\u0040host/`). Every
# decoded string scalar (keys and values, any depth) of a YAML / JSON file — and every escaped JSON string literal on a
# line of other text — gets the same text checks as a raw line (scan_line: secret key/value pairs, token shapes, URL
# userinfo, query / fragment secret parameters, IPv4 / IPv6 / MAC). Raw-text scanning is kept. A decoded line that
# also appears verbatim in the raw text was already scanned there and is skipped, and identical decoded findings are
# reported once, so a value is never double counted.
JSON_STRING = re.compile(r'"((?:[^"\\]|\\.)*)"')


def iter_strings(node):
    if isinstance(node, dict):
        for k, v in node.items():
            if isinstance(k, str):
                yield k
            yield from iter_strings(v)
    elif isinstance(node, list):
        for x in node:
            yield from iter_strings(x)
    elif isinstance(node, str):
        yield node


def escaped_literals(line: str):
    """Decoded JSON (or YAML double-quoted) string literals on a line of non-structured text that hold an escape."""
    if "\\" not in line:
        return
    for m in JSON_STRING.finditer(line):
        if "\\" not in m.group(1):
            continue
        try:
            val = json.loads(m.group(0))
        except ValueError:
            try:
                val = yaml.safe_load(m.group(0))
            except yaml.YAMLError:
                continue
        if isinstance(val, str):
            yield val


def decoded_problems(strings, text: str, aliases: frozenset) -> list[tuple[int, str]]:
    out: list[tuple[int, str]] = []
    seen: set[str] = set()
    for s in strings:
        for ln in s.splitlines():
            t = ln.strip()
            if not t or t in text:
                continue
            for p in scan_line(t, aliases):
                msg = p + " (decoded string value)"
                if msg not in seen:
                    seen.add(msg)
                    out.append((0, msg))
    return out


# --- URL hosts in inventory / config YAML (review r13 P2, Codex PR #23 round 10) ------------------------------------
# The same rule as url_host_problems in playbooks/inventory/inventory_validate.yaml (git mode). SCOPE (no false
# positives on documentation links): YAML / JSON files under config/ and tests/fixtures/inventory/, and any other
# YAML / JSON document that is inventory-shaped (a mapping with a `devices` list and a zones / rooms / vlans /
# network_links list). README / spec / docs prose, playbooks and event fixtures are out of scope (github.com links stay
# fine there). In scope, every decoded string (keys and values, lists / maps at any depth) is searched for
# `scheme://authority` and scheme-relative `//authority` (at the start or after whitespace, a quote, ( [ { = ,); the
# HOST — userinfo and port stripped, IPv6 brackets kept — must be allowed on its own: a placeholder in the path /
# query / fragment / userinfo never exempts it. Bare host fields (host, hostname, fqdn, *_host, *_hostname, *_fqdn)
# without `//` are checked as host[:port]. gsm:// credential aliases are not hosts.
# Allowed hosts: a complete placeholder (<...>, ${...}, {{ ... }}, REDACTED), 10.0.X.Y, RFC 5737 IPv4 (no leading
# zeros), loopback 127.0.0.0/8 and localhost, RFC 2606 / 6761 names (example.com / .net / .org and subdomains,
# *.example, *.invalid, *.test), a bracketed IPv6 literal (judged by the IPv6 rule: 2001:db8::/32, ::1 — never twice).
HOST_SCOPE_DIRS = ("config/", "tests/fixtures/inventory/")
HOST_AUTHORITY = re.compile(r"(?:(?<![A-Za-z0-9+.\-])([A-Za-z][A-Za-z0-9+.\-]*):|^|(?<=[\s\"'(\[{=,`]))//"
                            r"((?:\{\{(?:(?!\}\}).)*\}\}|[^/?#\s\"'`\\])*)")
PORT_TAIL = re.compile(r"^(?::(?:\d{0,5}|<[^<>]+>|\$\{[^{}]+\}|\{\{(?:(?!\}\}).)*\}\}))?$")
TEN_X = re.compile(r"^10\.0\.[A-Za-z]+\.[A-Za-z]+$")
DOTTED_QUAD = re.compile(r"^\d{1,3}(?:\.\d{1,3}){3}$")
RESERVED_HOSTS = frozenset({"localhost", "example.com", "example.net", "example.org", "example", "invalid", "test"})
RESERVED_SUFFIXES = (".example.com", ".example.net", ".example.org", ".example", ".invalid", ".test")
HOST_KEYS = frozenset({"host", "hostname", "fqdn"})


def split_host(hp: str) -> tuple[str, str]:
    """host[:port] (userinfo already removed) -> (host, ':port' tail)."""
    if hp.startswith("["):
        e = hp.find("]")
        return (hp[:e + 1], hp[e + 1:]) if e >= 0 else (hp, "")
    for o, c in (("<", ">"), ("${", "}"), ("{{", "}}")):
        if hp.startswith(o):
            e = hp.find(c, len(o))
            if e >= 0:
                return hp[:e + len(c)], hp[e + len(c):]
    i = hp.find(":")
    return (hp, "") if i < 0 else (hp[:i], hp[i:])


def host_allowed(h: str) -> bool:
    if h == "" or is_full_placeholder(h):
        return True
    if h.startswith("[") and h.endswith("]"):
        inner = h[1:-1]
        if is_full_placeholder(inner):
            return True
        try:
            ipaddress.IPv6Address(inner.split("%")[0])
        except ValueError:
            return False
        return True  # an IPv6 literal: the IPv6 rule decides (2001:db8::/32, ::1), never reported twice
    if TEN_X.match(h):
        return True
    low = h.lower().rstrip(".")
    if DOTTED_QUAD.match(low):
        parts = low.split(".")
        octs = [int(x) for x in parts]
        if any(len(x) > 1 and x[0] == "0" for x in parts) or any(n > 255 for n in octs):
            return False
        return tuple(octs[:3]) in DOC_PREFIXES or octs[0] == 127
    return low in RESERVED_HOSTS or low.endswith(RESERVED_SUFFIXES)


def hostport_ok(hp: str) -> bool:
    at = hp.rfind("@")
    host, tail = split_host(hp[at + 1:] if at >= 0 else hp)
    return host_allowed(host) and bool(PORT_TAIL.match(tail))


def url_host_bad(s: str) -> bool:
    for m in HOST_AUTHORITY.finditer(s):
        if m.group(1) and m.group(1).lower() == "gsm":
            continue
        auth = m.group(2).rstrip(",;)")
        if auth.endswith("]") and "[" not in auth:
            auth = auth[:-1]
        if auth and not hostport_ok(auth):
            return True
    return False


def is_host_key(k: str) -> bool:
    return any(n in HOST_KEYS or n.endswith(("_host", "_hostname", "_fqdn")) for n in key_forms(k))


def bare_host_bad(v: str) -> bool:
    t = v.strip()
    if not t or "//" in t or is_full_placeholder(t):
        return False
    return not hostport_ok(t.split("/", 1)[0])


def is_inventory_doc(d) -> bool:
    return isinstance(d, dict) and isinstance(d.get("devices"), list) and any(
        isinstance(d.get(k), list) for k in ("zones", "rooms", "vlans", "network_links"))


def host_scope_for(rel: str, docs) -> bool:
    if not rel.endswith(tuple(STRUCTURED_SUFFIXES)):
        return False
    return rel.startswith(HOST_SCOPE_DIRS) or any(is_inventory_doc(d) for d in docs)


HOST_MESSAGE = ("real-looking URL host at `{}` (inventory/config scope: use <HOST>, ${{HOST}}, 10.0.X.Y, example.com / "
                "*.example / *.invalid / *.test names or RFC 5737 / 2001:db8:: addresses)")


def host_problems(doc) -> list[str]:
    out: list[str] = []

    def label(k) -> str:
        return k if isinstance(k, str) and FIELD_NAME.match(k) else ("<key>" if not isinstance(k, int) else str(k))

    def walk(node, path, key):
        if isinstance(node, dict):
            for k, v in node.items():
                kp = path + (label(k),)
                if isinstance(k, str) and url_host_bad(k):
                    out.append(HOST_MESSAGE.format(dotted(kp)) + " (key)")
                walk(v, kp, k)
        elif isinstance(node, list):
            for i, x in enumerate(node):
                walk(x, path + (i,), key)
        elif isinstance(node, str):
            if url_host_bad(node) or (isinstance(key, str) and is_host_key(key) and bare_host_bad(node)):
                out.append(HOST_MESSAGE.format(dotted(path)))

    walk(doc, (), None)
    return out


def scan_text(text: str, structured: bool, host_scope: bool = False, rel: str | None = None) -> list[tuple[int, str]]:
    """(line, problem) for one file; line 0 = structural finding. YAML/JSON files are parsed (structural rule) and also
    scanned line by line (comments, embedded scripts, token shapes, IPs, MACs); other text is scanned line by line,
    including block / collection values under secret-named keys. Review r13: decoded string scalars get the line
    checks too (decoded_problems); in host scope (`rel` -> host_scope_for, or host_scope=True) URL hosts are checked."""
    out: list[tuple[int, str]] = []
    lines = text.splitlines()
    aliases: frozenset = frozenset()
    docs: list = []
    if structured:
        try:
            docs = list(yaml.safe_load_all(text))
        except yaml.YAMLError:
            structured = False
            docs = []
        else:
            seen: set[str] = set()
            for doc in docs:
                probs, al = structural_problems(doc)
                out += [(0, p) for p in probs]
                seen |= al
            aliases = frozenset(seen)
    for i, line in enumerate(lines):
        for problem in scan_line(line, aliases, multiline=not structured):
            out.append((i + 1, problem))
        if not structured:
            # stateful multi-line values (review r7 P2): block / same-indent sequences / flow collections spanning
            # lines, both for whole-line `key:` (YAML-ish) and keys inside a line (JSON / flow text)
            for problem in block_problems(lines, i) + continuation_problems(lines, i):
                out.append((i + 1, problem))
    if structured:
        out += decoded_problems((s for d in docs for s in iter_strings(d)), text, aliases)
    else:
        out += decoded_problems((s for ln in lines for s in escaped_literals(ln)), text, aliases)
    if rel is not None:
        host_scope = host_scope_for(rel, docs)
    if host_scope and structured:
        for d in docs:
            out += [(0, p) for p in host_problems(d)]
    return out


def selftest_scanner() -> int:
    """The scanner must flag the `bad` samples and pass the `good` ones. Bad samples are assembled at run time from
    harmless parts, so no secret- or address-shaped literal is committed (this file is also excluded from the scan)."""
    v = "-".join(["not", "a", "real", "value"])

    def q(*parts) -> str:
        return ".".join(str(x) for x in parts)

    bad = [
        f"wifi_psk: {v}", f"psk: {v}", f"doorPin: {12 * 100 + 34}", f"pin: '{40 + 2}'", f"lock_code: {v}",
        f"wifi_key: {v}", f"apiToken: ab{1}", f"token: {'x' + 'y9'}", f'"client_secret": "{v}"', f"adminpass: {v}",
        f"network_key: {v}", f"rootPass={v}", f"  - {{ device_id: d1, wpa_passphrase: {v} }}", f"credential: {v}",
        f"api-key: {v}", "host: " + ":".join(["fe80", "", "1"]), "ip: " + ":".join(["2600", "1f18", "", "7"]),
        "credential: " + "ha_" + "token",
        # review r8 P2 (Codex PR #23 round 5): CGNAT 100.64.0.0/10 (both ends + inside), its neighbours, leading-zero
        # (non-canonical) dotted quads, also of a documentation address, and an address ending a sentence
        "ip: " + q(100, 64, 0, 0), "ip: " + q(100, 127, 255, 255), "host " + q(100, 100, 12, 34), "ip: " + q(100, 63, 255, 255),
        "ip: " + q(100, 128, 0, 0), "ip: " + q("010", "000", "000", "001"), "ip: " + q("192", "000", "002", "010"),
        "see " + q(100, 64, 12, 34) + ".", "gw=" + q(100, "064", 1, 1), "x " + q(224, 0, 0, 1),
        # review r8 P2: mapping KEYS under secret-named keys are data (flow collection on one line)
        "api_keys: {actualshortkey: <VALUE>}", '{"token": {"' + "actual" + 'shortkey": "<VALUE>"}}', "pin_codes: {1234: <VALUE>}",
        "ssid_map: {" + "Ranch" + 'Wifi: "<IOT_SSID>"}',
        # review r9 P2 (Codex PR #23 round 6): the exceptions are path-specific — exact probes, then neighbours
        'ssid_map: {guest: "<IOT_SSID>"}', "api_keys: {name: <VALUE>}", "ssid_by_vlan: {staff: <SSID>}",
        "ssid_by_vlan: {b5: <SSID>}", "ssid_by_band: {guest: <SSID>}", "ssid_by_band: {b5: {primary: <SSID>}}",
        "ssid_map: {primary: <SSID>}", "wifi_ssid: [{name: <SSID>}]", "token: {type: <TOKEN_TYPE>}",
        "api_keys: {value: <VALUE>}", "token: {ref: <NOT_A_REFERENCE>}", "secrets: {name: '{{ secret.x }}'}",
        "credentials: {lock_api: {name: <VALUE>}}", "ssid_by_vlan: {guest: {name: <SSID>}}",
    ]
    # review r11 P2 (Codex PR #23 round 8): literal credentials in URL query parameters / fragments — the exact Codex
    # probe, multi-parameter, fragment, form-encoded fields in a fragment, case / '-' normalisation, percent-encoded
    # names, ';' separators, and every supported secret parameter name
    lit = "short" + "secret"
    host = "http://" + q(192, 0, 2, 36)
    bad += [
        f"stream_url: {host}/live?token={lit}", f"url: {host}/snap?channel=1&api_key={lit}&size=hd",
        f"url: https://<NVR_HOST>/view#access_token={lit}&expires_in=3600", f"url: {host}/cgi#/callback?state=1&id_token={lit}",
        f"url: {host}/s?Client-Secret={lit}", f"url: {host}/s?X-Amz-Signature={lit}", f"see {host}/x?%74oken={lit} for more",
        f'"{host}/x?a=1;sid={lit}"', f"u: /api/v1?page=2&key={lit}",
    ]
    bad += [f"u: {host}/x?{n}={lit}" for n in (
        "token", "Token", "access_token", "refresh_token", "id_token", "api_key", "apikey", "api-key", "key", "secret",
        "client_secret", "password", "passwd", "pwd", "pass", "auth", "authorization", "sig", "signature", "session",
        "sessionid", "session_id", "sid", "credential", "credentials", "bearer", "pin", "x_amz_sig")]
    # review r11 P3: raw IPv6 (the runtime validator now mirrors this rule in git mode)
    bad += ["notes: " + ":".join(["fd00", "", "1"]), "ip6: " + ":".join(["2001", "4860", "", "1"]),
            "m: " + ":".join(["", "", "ffff", q(198, 51, 100, 7)]), "u: http://[" + ":".join(["fd00", "", "1"]) + "]:80/live",
            "z: " + ":".join(["fe80", "", "1"]) + "%eth0", "f: " + ":".join(["2001", "4860", "4860", "0", "0", "0", "0", "8888"])]
    # review r12 P2 (Codex PR #23 round 9): (a) mixed-case secret names — the snake form of `ToKeN` is `to_ke_n`, so
    # names are ALSO compared lower-cased with separators normalised; (b) a placeholder must occupy the COMPLETE value;
    # (c/d) userinfo with a password in ANY authority: every scheme, scheme-relative `//`, bare `user:pass@host/path`
    bad += [
        f"ToKeN: {lit}", f"  - {{ service_id: x, ToKeN: {lit} }}", f"ToKen: {lit}", f"TOKEN: {lit}", f"ApiKey: {lit}",
        f"API_KEY: {lit}", f"aPiKeY: {lit}", f"PsK: {lit}", f"WiFiPaSsWoRd: {lit}", f"Api-KEY: {lit}",
        f"u: https://<MRCOOL_HOST>/v1?ToKeN={lit}", f"u: {host}/x?aPiKeY={lit}", f"u: {host}/x?TOKEN={lit}",
        f"u: {host}/x?Api.Key={lit}",
        "u: https://<H>/a?token=<TOKEN>suffix", "u: https://<H>/a?token=prefix<TOKEN>", "u: https://<H>/a?token=<A><B>",
        "u: https://<H>/a?token=${X}tail", "u: https://<H>/a?token={{ x }}tail", "u: https://<H>/a?token={{ a }}x{{ b }}",
        "u: https://<H>/a?token={{x}}tail&page=1", "u: https://<H>/a#access_token=<A>x",
        "token: '{{ a }}x{{ b }}'", "token: <TOKEN>suffix", "token: prefix<TOKEN>", "token: '<A><B>'", "token: '${X}tail'",
        "token: '{{ x }}tail'",
        f"u: //admin:{lit}@host/live", f"stream: http://admin:{lit}@<CAM_HOST>/live", f"u: https://viewer:{lit}@<H>/x",
        f"u: ftp://ops:{lit}@<H>/pub", f"u: mqtt://iot:{lit}@<BROKER_HOST>:1883", f"u: amqp://svc:{lit}@<H>:5672/vh",
        f"dsn: postgres://iot:{lit}@<DB_HOST>:5432/iot", f"u: rtsp://admin:{lit}@<CAM_HOST>:554/s1",
        f'"url": "//admin:{lit}@<CAM_HOST>/live"', f"see (//admin:{lit}@<H>/x) here", f"u: admin:{lit}@cam-gw.local/live",
        f"u: admin:{lit}@<CAM_HOST>:554/live", f"u: https://admin:<A>x@<H>/live",
    ]
    good = [
        # review r12 P2: mixed-case NON-secret names, complete placeholders, e-mail / user@host / ssh remotes without a
        # password, placeholder passwords in an authority
        "DisplayName: <NAME>", "PollIntervalSeconds: 60", "rawPath: /v1/units", "UpsKw: 3", "RegionCode: <REGION>",
        "swPath: /x", "drawPanel: 1", "HopsKey: 3", "SpinRate: 2", "ByPassive: 1",
        "u: https://<H>/a?token=<TOKEN>", "u: https://<H>/a?api_key={{ secret.k }}&x=1", "u: https://<H>/a?sig=${SIG}",
        "u: https://<H>/a?password=REDACTED&key=example-key", "u: https://<H>/a?ToKeN=<TOKEN>", "token: '{{ secret.x }}'",
        "token: '${TOKEN}'", "token: <TOKEN>",
        "contact: ops@example.com", "mailto:ops@example.com", "repo: git@<GIT_HOST>:org/repo.git", "u: https://user@<H>/x",
        "u: ssh://git@<GIT_HOST>/org/repo", "u: http://<USER>:<PASS>@<HOST>/live", "u: //cam:${CAM_PASS}@<HOST>/x",
        "u: rtsp://<USER>:<PASSWORD>@<CAM_HOST>:554/s1", "u: https://user:REDACTED@<H>/x", "u: https://u:{{secret.p}}@<H>/x",
        "time 12:30 at home", "image@sha256:<DIGEST>", "u: http://<HOST>//double/slash@2x.png", "user@host",
        "admin:pw@host", "ratio 16:9@60hz",
        "wifi_psk: <DUMMY_PSK>", "credential_alias: lock_api", 'token: "{{ secret.x }}"',
        'lock_api: "gsm://<GCP_PROJECT>/iot-lock-api"', "bypass_mode: false", "ping_ms: 5", "compass: 90",
        "spin_rate: 3", 'ip: "2001:db8::10"', "time: 04:15:00", 'mac: "aa:bb:cc:00:01:01"', "pin:",
        'doorPin: "<DUMMY_VALUE_5>"', "std::fs", "'[\"cloud_reachable\"]'::jsonb", "passive: true", "x = ::1",
        # review r8 P2: non-IP dotted numbers stay allowed (versions, dates, identifiers, out-of-range / 5-part numbers),
        # and the explicit allowlist (RFC 5737 documentation, loopback, unspecified, 10.0.X.Y)
        "version: 1.2.3", "firmware: v1.0.0.1", "release V10.20.30.40", "date: 2026.12.11", "oid 1.2.3.4.5",
        "build 1.2.3.400", "x 999.1.1.1", "ip: 192.0.2.10", "ip: 198.51.100.7", "ip: 203.0.113.250", "lo 127.0.0.1",
        "any 0.0.0.0", "ip: 10.0.X.Y", "section 4.1.2.", "id: sensor_v2.3.4",
        # review r8 P2: placeholder / metadata / declared-alias keys under secret / SSID keys
        'ssid_map: {"<IOT_SSID>": "<IOT_SSID>"}', '{"ssid_map": {"<IOT_SSID>": "<IOT_SSID>"}}',
        "ssid_by_vlan: {guest: <GUEST_SSID>, iot: <IOT_SSID>}", "ssid_by_band: {b24: <SSID>, b5: [<SSID>]}",
        'api_keys: {"<KEY_NAME>": "<VALUE>"}', "credentials: {mrcool_api: 'gsm://<GCP_PROJECT>/x'}",
        "token: {value: '{{ secret.x }}'}",
        # review r9 P2 (Codex PR #23 round 6): metadata keys only in their own field — VLAN names directly under
        # ssid_by_vlan, band ids directly under ssid_by_band, credential metadata only inside a reference object
        "ssidByVlan: {mgmt: <SSID>, cameras: example-cam}", "ssid_by_band: {6ghz: REDACTED, 2_4ghz: '${SSID_IOT}'}",
        "token: {ref: 'gsm://<GCP_PROJECT>/t', type: <TOKEN_TYPE>}", "api_keys: {'<KEY_NAME>': {ref: 'gsm://<GCP_PROJECT>/k'}}",
        "credentials: {lock_api: {ref: 'gsm://<GCP_PROJECT>/lock', version: <VERSION>}}",
        # review r11 P2: placeholder / template / REDACTED / example- values and non-secret parameters stay allowed
        "u: http://192.0.2.36/live?token=<CAMERA_TOKEN>", "u: http://192.0.2.36/s?api_key={{ secret.cam }}&x=1",
        "u: http://192.0.2.36/s?key=${CAM_KEY}", "u: http://192.0.2.36/s?password=REDACTED&sid=example-session",
        "u: http://192.0.2.36/s?page=2&sort=asc", "u: http://192.0.2.36/s?token=", "u: http://192.0.2.36/s?token=%3CTOKEN%3E",
        "u: http://192.0.2.36/s#section-2", "u: http://192.0.2.36/s?monkey=1&spin=3&channel=1",
        "u: https://<NVR_HOST>/v#access_token=dummy-token", "a && token=x is not a URL query",
        # review r11 P3: documentation range (also bracketed in a URL), loopback, MACs, times, ratios, C++ scopes
        "notes: 2001:db8::1", "u: http://[2001:db8::10]:8080/x", "mac: aa:bb:cc:00:00:01", "at 12:30:45", "ratio 16:9",
        "lo ::1", "see std::fs", "tag: 2001:db8:0:0:0:0:0:1",
    ]
    # review r5 P2: structural (YAML/JSON, True) and line-mode (False) block / collection / alias-location samples
    alias = "ha_" + "token"
    ssid = "Ranch" + "Wifi"
    pb = "kind: Playbook\nworkflow:\n  - step: s\n    tool: {kind: http, auth: {type: bearer, credential: %s}}\n"
    bad_docs = [
        (f"api_key: |\n  {v}\n", True), (f"password: >-\n  {v}\n", True), (f"api_key:\n  - {v}\n", True),
        (f"token:\n  inner:\n    deeper: {v}\n", True), (f"settings: {{credential: {alias}}}\n", True),
        (pb % v, True), (f"workload:\n  credential: {alias}\n", True), (f"apiKey: [{v}]\n", True),
        ('{"auth": {"client_secret": ["%s"]}}' % v, True), (f"pin: {40 + 2}\n", True),
        (f"secret_block: |\n  {v}\n", False), (f"api_key:\n  - {v}\n", False), (f"token: [<A>, {v}]\n", False),
        (f"  - lock_code: >\n      {v}\n", False), (f"psk: {{inner: {v}}}\n", False),
        # review r6 P2: collections embedded in non-YAML text (JSON in markdown, comments, fixtures) — exact probes
        ('{"api_key": ["not-a-placeholder"]}\n', False), ('{"token": {"inner": "not-a-placeholder"}}\n', False),
        ('See `{"api_key": ["not-a-placeholder"]}` in the log.\n', False),
        ('# example: {"token": {"inner": "not-a-placeholder"}}\n', False),
        ('    payload = {"client_secret": [1, {"x": "%s"}]}\n' % v, False), ('{"api_key": "[%s]"}\n' % v, False),
        ('{"token": {"inner": "not-a-placeholder"\n', False), ('{"token": [unclosed: "x"}\n', False),
        ('{"api_key": ["not-a-placeholder"]}\n', True),
        # SC-004 SSIDs: structured and text
        ("ssid: Ranch" + "Wifi\n", True), ("ssid: Ranch" + "Wifi\n", False), ('{"wifi_ssid": "Ranch' + 'Wifi"}\n', True),
        ('Join `wifiSsid = Ranch' + 'Guest` first.\n', False), ("network:\n  ssid_guest: Ranch" + "Guest\n", True),
        ('{"ssid": ["<SSID>", "Ranch' + 'Wifi"]}\n', False), ("ssid: 12345\n", True),
        # review r7 P2 (Codex PR #23 round 4): multi-line JSON / YAML-like values, continuation at the SAME indentation,
        # secret / SSID context kept through nested lists and maps — exact probes, built at run time
        (f"api_key:\n- {v}\n", False), (f"api_key:\n- {v}\n", True),
        ('{\n  "api_key":\n  [\n    "%s"\n  ]\n}\n' % v, False), ('{\n"api_key": [\n"%s"\n]\n}\n' % v, False),
        ('{"auth": {"token": {\n  "inner": {\n    "deeper": "%s"\n  }\n}}}\n' % v, False),
        ('"token": {\n"inner": [\n{"x": "%s"}\n]\n}\n' % v, False), (f"auth:\n  token:\n  - inner: {v}\n", False),
        ('{"api_key":\n  "%s"}\n' % v, False), ('{"token": [\n  "%s"\n' % v, False),
        ('# config: {"client_secret": {\n#   "x": "%s"\n# }}\n' % v, False),
        ("wifi_ssid:\n- " + ssid + "\n", False), ("wifi_ssid:\n- " + ssid + "\n", True),
        ('{"wifi_ssid":\n  ["%s"]}\n' % ssid, False), ('{"network": {"wifi_ssid": [\n  {"name": "%s"}\n]}}\n' % ssid, False),
        ("radio:\n  ssid_by_band:\n    b24:\n    - " + ssid + "\n", False),
        # review r8 P2 (Codex PR #23 round 5): mapping KEYS under SSID / secret contexts are data — exact probes
        ("ssid_map: {%s: \"<IOT_SSID>\"}\n" % ssid, True), ("ssid_map: {%s: \"<IOT_SSID>\"}\n" % ssid, False),
        ('{"ssid_map": {"%s": "<IOT_SSID>"}}\n' % ssid, True), ('{"ssid_map": {"%s": "<IOT_SSID>"}}\n' % ssid, False),
        ("ssid_map:\n  %s: <IOT_SSID>\n" % ssid, True), ("ssid_map:\n  %s: <IOT_SSID>\n" % ssid, False),
        ("radio:\n  ssid_by_band:\n    b5:\n      %s: <SSID>\n" % ssid, True),
        ("radio:\n  ssid_by_band:\n    b5:\n      %s: <SSID>\n" % ssid, False),
        ("wifi_ssid:\n- {%s: <SSID>}\n" % ssid, False), ('{"ssid_map": {\n  "%s":\n    "<IOT_SSID>"\n}}\n' % ssid, False),
        ("api_keys: {actualshortkey: <VALUE>}\n", True), ("api_keys: {actualshortkey: <VALUE>}\n", False),
        ('{"api_keys": {"actualshortkey": "<VALUE>"}}\n', True), ('{"token": {\n  "actualshortkey": "<VALUE>"\n}}\n', False),
        ("api_keys:\n  actualshortkey: <VALUE>\n", True), ("api_keys:\n  actualshortkey: <VALUE>\n", False),
        ("auth:\n  token:\n  - {actualshortkey: <A>}\n", False), ("credentials:\n  actualshortkey: <VALUE>\n", True),
        ("lock_codes:\n  %d: <VALUE>\n" % (1200 + 34), True), ("token:\n  inner: '{{ secret.x }}'\n", True),
        # review r9 P2 (Codex PR #23 round 6): context-free exceptions are gone — exact probes, structured + line mode,
        # flow, block and multi-line JSON
        ('ssid_map: {guest: "<IOT_SSID>"}\n', True), ('ssid_map: {guest: "<IOT_SSID>"}\n', False),
        ('ssid_map:\n  guest: "<IOT_SSID>"\n', True), ('ssid_map:\n  guest: "<IOT_SSID>"\n', False),
        ('{"ssid_map": {\n  "guest": "<IOT_SSID>"\n}}\n', False), ('{"ssid_map": {"guest": "<IOT_SSID>"}}\n', True),
        ("api_keys: {name: <VALUE>}\n", True), ("api_keys: {name: <VALUE>}\n", False),
        ("api_keys:\n  name: <VALUE>\n", True), ("api_keys:\n  name: <VALUE>\n", False),
        ('{"api_keys": {\n  "name": "<VALUE>"\n}}\n', False), ('{"api_keys": {"name": "<VALUE>"}}\n', True),
        ("ssid_by_vlan:\n  staff: <SSID>\n", True), ("ssid_by_vlan:\n  b5: <SSID>\n", False),
        ("radio:\n  ssid_by_band:\n    guest: <SSID>\n", True), ("radio:\n  ssid_by_band:\n    guest: <SSID>\n", False),
        ("radio:\n  ssid_by_band:\n    b5:\n    - {primary: <SSID>, hidden: false}\n", True),
        ("radio:\n  ssid_by_band:\n    b5:\n      primary: <SSID>\n", False),
        ("token:\n  type: <TOKEN_TYPE>\n", True), ("credentials:\n  lock_api:\n    name: <VALUE>\n", True),
        ("wifi:\n  ssid_by_vlan:\n    lobby: <SSID>\n", True),
    ]
    good_docs = [
        (pb % alias, True), ("api_key: '<API_KEY>'\n", True), ("token: ['<A>', '{{ secret.x }}']\n", True),
        ("password: null\n", True), ("credentials: {mrcool_api: 'gsm://<GCP_PROJECT>/x'}\n", True),
        ("secret_block: |\n  <PLACEHOLDER>\n", True), ("bypass_mode: false\npin:\n", True),
        ("secret_block: |\n  <PLACEHOLDER>\nnext: 1\n", False),
        ("api_key:\n  - <A>\n  - gsm://<GCP_PROJECT>/k\n", False), ("token: [<A>, '{{ x }}']\npin:\nother: 1\n", False),
        ('{"api_key": ["<API_KEY>"]}\n', False), ('{"token": {"value": "{{ secret.x }}"}}\n', False),
        ('See `{"api_key": ["<A>", "gsm://<GCP_PROJECT>/k"]}` here.\n', False), ('token: "{{ workload.t }}"\n', False),
        ("ssid: <GUEST_SSID>\n", True), ("ssid: <GUEST_SSID>\n", False), ("wifi_ssid: example-guest\n", False),
        ('{"ssid": "placeholder-iot"}\n', True), ("ssid_iot: REDACTED\n", True), ('ssid: "${WIFI_SSID}"\n', False),
        ('{"ssid": ["<A>", "example-b"]}\n', False), ("ssid:\n", True),
        # review r7 P2: the same multi-line shapes with placeholders only, and prose that merely ends with `token:`
        ("api_key:\n- <A>\n- gsm://<GCP_PROJECT>/k\nnext: 1\n", False), ('{\n  "api_key":\n  [\n    "<API_KEY>"\n  ]\n}\n', False),
        ('{"auth": {"token": {\n  "value": "{{ secret.x }}"\n}}}\n', False), ('{"api_key":\n  "<API_KEY>"}\n', False),
        ("wifi_ssid:\n- example-guest\n- <IOT_SSID>\n", False), ('{"wifi_ssid":\n  ["<SSID>", "REDACTED"]}\n', False),
        ("- api_key:\n- other: 1\n", False), ("The token:\n- is stored in Secret Manager\n", False),
        ("api_key:\n\nnext: 1\n", False), ("radio:\n  ssid_by_band:\n    b24:\n    - <SSID>\n", False),
        # review r8 P2: placeholder keys, the declared credential-alias map (alias id -> gsm:// reference) and the
        # metadata keys in their own field (review r9: VLAN names under ssid_by_vlan, bands under ssid_by_band,
        # `value` / `ref` ... inside a reference object) stay allowed
        ('ssid_map: {"<IOT_SSID>": "<IOT_SSID>"}\n', True), ('ssid_map: {"<IOT_SSID>": "<IOT_SSID>"}\n', False),
        ('{"ssid_map": {"<IOT_SSID>": "<IOT_SSID>"}}\n', True), ('{"ssid_map": {"<IOT_SSID>": "<IOT_SSID>"}}\n', False),
        ('ssid_map:\n  "<IOT_SSID>": "<IOT_SSID>"\n', False), ("ssid_by_vlan:\n  guest: <GUEST_SSID>\n  iot: <IOT_SSID>\n", True),
        ('api_keys: {"<KEY_NAME>": "<VALUE>"}\n', True), ('{"api_keys": {"<KEY_NAME>": "<VALUE>"}}\n', False),
        ("credentials:\n  mrcool_api: gsm://<GCP_PROJECT>/iot-mrcool\n  lock_api: gsm://<GCP_PROJECT>/iot-lock\n", False),
        ('{"token": {"value": "{{ secret.x }}"}}\n', False), ("token:\n  ref: gsm://<GCP_PROJECT>/t\n", True),
        # review r9 P2: each exception inside its own field, structured + line mode
        ("ssid_by_vlan:\n  guest: <GUEST_SSID>\n  iot: <IOT_SSID>\n", False), ('{"ssid_by_vlan": {"guest": "<SSID>"}}\n', True),
        ("radio:\n  ssid_by_band:\n    b5:\n    - <SSID>\n    b24: example-iot\n", True),
        ("radio:\n  ssid_by_band:\n    b5: [<SSID>]\n", False),
        ("credentials:\n  lock_api:\n    ref: gsm://<GCP_PROJECT>/lock\n    type: <TYPE>\n", True),
        ("credentials:\n  lock_api:\n    ref: gsm://<GCP_PROJECT>/lock\n", False),
        ('{"token": {"ref": "gsm://<GCP_PROJECT>/t", "version": "<V>"}}\n', True),
        ("ssid_map:\n  '<IOT_SSID>': '<IOT_SSID>'\n", True),
    ]
    # review r13 P2 (Codex PR #23 round 10): query parameter names are FORM-decoded ('+', %2B and %20 read as a space,
    # then the usual case / separator normalisation) and '+' is part of a name; ordinary '+' in values stays allowed
    bad += [f"u: {host}/x?{n}={lit}" for n in (
        "access+token", "access%2Btoken", "access%2btoken", "access%20token", "api+key", "api%2Bkey", "api%20key",
        "client+secret", "Access+Token", "session+id")]
    good += ["u: https://<H>/search?q=a+b&page=2", "u: https://<H>/s?tags=c%2B%2B&x=a+b", "note: c++ and a+b=c",
             "contact: ops+alerts@example.com", "u: https://<H>/a?api+key=<API_KEY>", "u: https://<H>/a?access+token=${T}",
             "u: https://<H>/a?page+size=20"]
    # review r13 P2: generic credential checks also on DECODED YAML / JSON string scalars (escapes) — the exact Codex
    # probes first — and on JSON string literals inside other text; raw-text scanning is kept
    rh = "cam-gw" + ".local"
    bad_docs += [
        ('u: "https://<H>/x?to\\u006ben=%s"\n' % lit, True), ('note: "to\\u006ben=%s"\n' % lit, True),
        ('u: "admin:%s\\u0040%s/live"\n' % (lit, rh), True), ('u: "https://admin:%s\\u0040<H>/x"\n' % lit, True),
        ('u: "//admin:%s\\x40<H>/x"\n' % lit, True), ('{"u": "https://<H>/x?to\\u006ben=%s"}\n' % lit, True),
        ('u: "https://<H>/x?access+token=%s"\n' % lit, True), ('items: ["https://<H>/x?api\\u002bkey=%s"]\n' % lit, True),
        ('See `{"u": "//admin:%s\\u0040<H>/x"}` in the log.\n' % lit, False),
        ('payload = {"u": "https://<H>/x?to\\u006ben=%s"}\n' % lit, False),
    ]
    good_docs += [
        ('contact: "ops\\u0040example.com"\n', True), ('repo: "git\\u0040<GIT_HOST>:org/repo.git"\n', True),
        ('u: "https://<H>/search?q=a+b&page=2"\n', True), ('{"u": "https://<H>/x?to\\u006ben=<TOKEN>"}\n', True),
        ('msg: "line one\\nline two: ok"\n', True), ('See `{"note": "caf\\u00e9 + tea"}` here.\n', False),
    ]
    # a decoded string that also appears verbatim in the raw text is reported ONCE (by the raw line scan); an escaped
    # duplicate of a raw finding is its own finding (2), never more
    dup_one = scan_text('u: "https://<H>/x?token=%s"\n' % lit, True)
    dup_two = scan_text('a: "https://<H>/x?token=%s"\nb: "https://<H>/y?to\\u006ben=%s"\n' % (lit, lit), True)
    if len(dup_one) != 1 or len(dup_two) != 2:
        errors.append(f"tests/check_repo.py self-test: decoded-vs-raw duplicates counted {len(dup_one)} / {len(dup_two)}, want 1 / 2")
    # review r13 P2: URL HOSTS in inventory / config YAML (host_scope): every scheme:// and // authority in any decoded
    # string (lists / maps included) and bare host fields; a placeholder in the path / query / fragment / userinfo never
    # exempts the host. Out of scope (README / spec prose, playbooks, events) real hosts in doc links stay allowed.
    host_bad = [
        f'u: "https://{rh}/live?token=<TOKEN>"', f'u: "//{rh}/live"', f'u: "http://{rh}:8080/x"', f'u: "rtsp://{rh}:554/s1"',
        f'u: "ws://{rh}/socket"', f'u: "HTTPS://{rh.upper()}/live"', f'u: "https://<USER>:<PASS>@{rh}/live"',
        f'u: "https://{rh}/x?a=1#frag=<FRAG>"', f'u: "https://{rh}/<PATH>/live"', f'u: "primary https://<H>/a, fallback //{rh}/b"',
        f'links: ["https://<H>/ok", "https://{rh}/x"]', f'endpoints: {{primary: "https://{rh}/x"}}', f'api_host: "{rh}:8443"',
        f'hostname: {rh}', f'u: "https://example.com.{rh}/x"', 'u: "https://notexample.com/x"', f'u: "https://<HOST>.{rh}/x"',
        'u: "http://[' + ":".join(["fd00", "", "1"]) + ']:80/live"', 'u: "https://cam-gw\\u002elocal/x"',
        f'u: "mqtt://{rh}:1883"', f'u: "https://{q(8, 8, 4, 4)}/x?token=<TOKEN>"',
        f'u: "https://[<H>].{rh}/x"',
    ]
    host_good = [
        'u: "https://<HOST>/live"', 'u: "https://example.com/x"', 'u: "https://camera.example.invalid/"',
        'u: "http://192.0.2.10/x http://198.51.100.7:8080/y rtsp://203.0.113.5/z"', 'api_host: "<HOST>"',
        'u: "https://cam.example.org:8443/x and http://cam.example/y and //nvr.test/z and https://a.example.net"',
        'u: "http://localhost:8123/ http://127.0.0.1/ http://[::1]:8123/ http://[2001:db8::10]:8080/x"',
        'u: "https://${CAM_HOST}/x"', 'u: "https://REDACTED/x"', 'u: "http://10.0.X.Y:8123/api"', "u: 'https://{{ workload.host }}/x'",
        'u: "gsm://<GCP_PROJECT>/iot-cam"', 'u: "http://<HOST>//double/slash and a path /var//lib"', 'contact: ops@example.com',
        'repo: "git@<GIT_HOST>:org/repo.git"', 'u: "rtsp://<USER>:<PASS>@<CAMERA_HOST>:554/s1"', 'host: cam.example.com:8443',
        'u: "https://<H>/search?q=a+b"', 'note: "a // comment"', 'u: "https://EXAMPLE.COM./x"',
    ]
    for s in host_bad:
        if not scan_text(s + "\n", True, host_scope=True):
            errors.append(f"tests/check_repo.py self-test: URL-host rule missed {s!r}")
    for s in host_good:
        if scan_text(s + "\n", True, host_scope=True):
            errors.append(f"tests/check_repo.py self-test: URL-host false positive on {s!r}: {scan_text(s + chr(10), True, host_scope=True)}")
    # out of scope: the same real host in prose / doc links / non-inventory YAML is not a URL-host finding
    out_scope = [(f'url: "https://{rh}/live?token=<TOKEN>"\n', True), (f"See https://{rh}/live and //{rh}/x\n", False),
                 ("Upstream: https://github.com/noetl/noetl and [docs](https://noetl.io/docs)\n", False),
                 ('repo: "https://github.com/noetl/noetl"\n', True)]
    for text, structured in out_scope:
        if scan_text(text, structured):
            errors.append(f"tests/check_repo.py self-test: URL-host rule applied out of scope to {text!r}")
    inv_doc = {"devices": [], "vlans": []}
    scope_cases = [("config/devices.example.yaml", [None], True), ("config/x.json", [{}], True),
                   ("tests/fixtures/inventory/a.yaml", [{}], True), ("docs/site/inventory.yaml", [inv_doc], True),
                   ("playbooks/inventory/inventory_validate.yaml", [{"workflow": []}], False),
                   ("tests/fixtures/events/e.json", [{"device_id": "x"}], False), ("README.md", [], False),
                   ("specs/001-device-inventory-topology/spec.md", [], False), ("docs/notes.yaml", [{"devices": "x"}], False)]
    for rel, docs, want in scope_cases:
        if host_scope_for(rel, docs) != want:
            errors.append(f"tests/check_repo.py self-test: host_scope_for({rel!r}) != {want}")
    n_host = len(host_bad) + len(host_good) + len(out_scope) + len(scope_cases) + 2
    for i, line in enumerate(bad):
        if not scan_line(line):
            errors.append(f"tests/check_repo.py self-test: scanner missed bad sample #{i}")
    for line in good:
        if scan_line(line):
            errors.append(f"tests/check_repo.py self-test: false positive on {line!r}: {scan_line(line)}")
    for i, (text, structured) in enumerate(bad_docs):
        if not scan_text(text, structured):
            errors.append(f"tests/check_repo.py self-test: scanner missed bad document #{i}")
    for text, structured in good_docs:
        if scan_text(text, structured):
            errors.append(f"tests/check_repo.py self-test: false positive on document {text!r}: {scan_text(text, structured)}")
    return len(bad) + len(good) + len(bad_docs) + len(good_docs) + n_host


def scan_secrets() -> int:
    n = 0
    for path in sorted(ROOT.rglob("*")):
        if not path.is_file() or any(p in SKIP_DIRS for p in path.relative_to(ROOT).parts):
            continue
        if path.suffix not in TEXT_SUFFIXES or path.resolve() == Path(__file__).resolve():
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        n += 1
        rel = path.relative_to(ROOT).as_posix()
        for lineno, problem in scan_text(text, path.suffix in STRUCTURED_SUFFIXES, rel=rel):
            err(path, f"line {lineno}: {problem}" if lineno else problem)
    return n


# --- specs & acceptance ------------------------------------------------------
def check_specs() -> set[str]:
    names = set()
    for spec in sorted((ROOT / "specs").glob("*/spec.md")):
        d = spec.parent.name
        names.add(d)
        if not re.fullmatch(r"\d{3}-[a-z0-9-]+", d):
            err(spec, "spec directory must be NNN-short-name")
        text = spec.read_text(encoding="utf-8")
        for s in SPEC_SECTIONS:
            if s not in text:
                err(spec, f"missing mandatory section {s!r}")
        if f"`{d}`" not in text:
            err(spec, f"Feature Branch must be `{d}`")
        if not re.search(r"\*\*FR-\d{3}\*\*", text):
            err(spec, "no FR-xxx requirements")
        if not re.search(r"\*\*SC-\d{3}\*\*", text):
            err(spec, "no SC-xxx success criteria")
        if not re.search(r"\*\*Given\*\*.*\*\*When\*\*.*\*\*Then\*\*", text):
            err(spec, "no Given/When/Then scenario")
    if not names:
        errors.append("specs/: no spec.md files found")
    return names


def check_acceptance(spec_names: set[str]) -> int:
    files = sorted((ROOT / "tests" / "acceptance").glob("*.md"))
    covered = set()
    for f in files:
        text = f.read_text(encoding="utf-8")
        refs = set(re.findall(r"specs/(\d{3}-[a-z0-9-]+)/spec\.md", text))
        if not refs:
            err(f, "does not reference any specs/NNN-name/spec.md")
        for r in refs - spec_names:
            err(f, f"references missing spec {r}")
        covered |= refs
        if not re.search(r"TC-\d{3}-\d{2}", text):
            err(f, "no TC-NNN-xx test cases")
    for s in sorted(spec_names - covered):
        errors.append(f"tests/acceptance: no acceptance file for spec {s}")
    return len(files)


# --- spec 001 inventory -----------------------------------------------------------------------------------
def check_inventory_example() -> int:
    """Static sanity only. The real validation is playbooks/inventory/inventory_validate.yaml (tests/run_local.sh)."""
    path = ROOT / "config" / "devices.example.yaml"
    if not path.is_file():
        err(path, "missing inventory template")
        return 0
    inv = load_yaml(path)
    if not isinstance(inv, dict):
        err(path, "inventory template must be a mapping")
        return 0
    for section in ("zones", "rooms", "vlans", "devices", "network_links"):
        if not isinstance(inv.get(section), list) or not inv[section]:
            err(path, f"section {section!r} must be a non-empty list")
    ids = [d.get("device_id") for d in inv.get("devices") or [] if isinstance(d, dict)]
    if len(ids) != len(set(ids)):
        err(path, "duplicate device_id")
    for alias, ref in (inv.get("credentials") or {}).items():
        if not (isinstance(ref, str) and ref.startswith("gsm://<GCP_PROJECT>/")):
            err(path, f"credentials {alias}: must be a gsm://<GCP_PROJECT>/... reference")
    return len(ids)


def check_no_python_package() -> None:
    """Spec 001 is implemented as NoETL playbooks (owner, 2026-12-11): keep a Python package from sneaking back."""
    for d in ("iot", "tests/unit"):
        if (ROOT / d).exists() and any((ROOT / d).rglob("*.py")):
            errors.append(f"{d}/: Python code for spec 001 is not allowed (implement it as playbooks)")
    allowed = {Path(__file__).resolve()}
    for path in ROOT.rglob("*.py"):
        rel = path.relative_to(ROOT)
        if any(p in SKIP_DIRS for p in rel.parts) or rel.parts[0] == ".specify" or path.resolve() in allowed:
            continue
        err(path, "unexpected Python file (spec 001 logic lives in playbooks/inventory/*.yaml)")
    for name in ("inventory_validate.yaml", "topology_check.yaml", "health_evaluate.yaml", "inventory_load.yaml",
                 "device_health_sweep.yaml"):
        if not (ROOT / "playbooks" / "inventory" / name).is_file():
            errors.append(f"playbooks/inventory/{name}: missing spec 001 playbook")
    for f in ("tests/playbooks/spec001_suite.yaml", "tests/run_local.sh"):
        if not (ROOT / f).is_file():
            errors.append(f"{f}: missing spec 001 test entry point")
    check_shell_args()


# A shell step's command is one argv entry of `bash -c` (Linux: max 128 KiB per argument). Step results that grow
# with the inventory (SQL, JSON, Mermaid) must be written with `kind: sink`, never rendered into a shell command.
BIG_IN_SHELL = re.compile(r"\{\{\s*[a-z_]+\.(sql|data|mermaid|result)\b")


def check_shell_args() -> None:
    for path in sorted((ROOT / "playbooks").rglob("*.yaml")):
        doc = load_yaml(path)
        if not isinstance(doc, dict):
            continue
        for step in doc.get("workflow") or []:
            tool = step.get("tool") if isinstance(step, dict) else None
            if isinstance(tool, dict) and tool.get("kind") == "shell":
                m = BIG_IN_SHELL.search(str(tool.get("command") or ""))
                if m:
                    err(path, f"step {step.get('step')!r}: shell command renders step output `{m.group(0)}...`; "
                              "write it with kind: sink instead (argv size limit)")


def main() -> int:
    n_pb = check_playbooks()
    n_sub = check_subscriptions()
    for cfg in sorted((ROOT / "config").glob("*.yaml")):
        load_yaml(cfg)
    n_dev = check_inventory_example()
    check_no_python_package()
    n_self = selftest_scanner()
    n_txt = scan_secrets()
    specs = check_specs()
    n_acc = check_acceptance(specs)
    print(f"checked: {n_pb} playbooks, {n_sub} subscriptions, {len(specs)} specs, {n_acc} acceptance files, "
          f"{n_dev} example devices, {n_txt} text files scanned, {n_self} scanner self-test samples")
    if errors:
        print(f"FAIL: {len(errors)} problem(s)")
        for e in errors:
            print(f"  - {e}")
        return 1
    print("OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
