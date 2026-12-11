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
- All text files: no secret-looking strings, real private IPs, real MACs, rtsp:// with credentials.
- specs/*/spec.md: mandatory spec-template sections; tests/acceptance/*.md reference an existing spec.
"""
from __future__ import annotations

import ipaddress
import re
import sys
from pathlib import Path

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
PLACEHOLDER = re.compile(r"^(<[^>]*>|\{\{.*\}\}|gsm://.*|\$\{?[A-Z_]+\}?|\*+|x+|\.\.\.|changeme-placeholder)$", re.I)
# The key may carry a prefix/suffix (wifiPassword, wifi_password, wifi_passphrase, admin_passcode, apiKey) or be a
# run-together `*pass` (adminpass, wifipass, rootPass) or radio key material (network_key, encryption_key,
# install_code, link_key). Same rule as playbooks/inventory/inventory_validate.yaml `is_secret_key`.
SECRET_KV = re.compile(
    r"""(?ix)\b([a-z0-9_-]*?(?:password|passwd|passphrase|passcode|pwd|secret|api[_-]?key|access[_-]?key|token|bearer
    |pass|network[_-]?key|encryption[_-]?key|install[_-]?code|link[_-]?key)
    [a-z0-9_-]*)["']?\s*[:=]\s*["']?([^\s"',}]+)""")
PASSWORD_KEY = re.compile(r"passw|passphrase|passcode|pwd|network_?key|encryption_?key|install_?code|link_?key", re.I)
NOT_PASS = ("bypass", "compass")


def is_password_key(key: str) -> bool:
    if PASSWORD_KEY.search(key.replace("-", "_")):
        return True
    # tokens of the (already lower-cased) key: a token ending in "pass" is a password field, bypass/compass are not
    return any(t.endswith("pass") and t not in NOT_PASS for t in re.split(r"[_\-]", key))
TOKEN_SHAPES = re.compile(
    r"(ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|AKIA[0-9A-Z]{16}|sk-[A-Za-z0-9]{20,}|xox[bap]-[A-Za-z0-9-]{10,}"
    r"|AIza[0-9A-Za-z_\-]{30,}|-----BEGIN [A-Z ]*PRIVATE KEY-----|eyJ[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{20,})")
IPV4 = re.compile(r"(?<![\d.])(\d{1,3}(?:\.\d{1,3}){3})(?![\d.])")
MAC = re.compile(r"(?<![0-9A-Fa-f:])((?:[0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2})(?![0-9A-Fa-f:])")
RTSP_CRED = re.compile(r"rtsps?://[^/\s:@]+:[^/\s@]+@", re.I)
DOC_NETS = tuple(ipaddress.ip_network(n) for n in ("192.0.2.0/24", "198.51.100.0/24", "203.0.113.0/24"))  # RFC 5737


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
        for lineno, line in enumerate(text.splitlines(), 1):
            where = f"line {lineno}"
            for m in SECRET_KV.finditer(line):
                val = m.group(2).strip()
                key = m.group(1).lower()
                if is_password_key(key) and not PLACEHOLDER.match(val):
                    err(path, f"{where}: credential-like `{key}:` with non-placeholder value")
                elif len(val) >= 16 and re.fullmatch(r"[A-Za-z0-9_\-./+=]+", val) and re.search(r"\d", val) \
                        and re.search(r"[A-Za-z]", val) and not PLACEHOLDER.match(val):
                    err(path, f"{where}: token-like value for `{key}`")
            if TOKEN_SHAPES.search(line):
                err(path, f"{where}: string looks like a real credential/token")
            if RTSP_CRED.search(line):
                err(path, f"{where}: rtsp:// URL with embedded credentials")
            for m in IPV4.finditer(line):
                try:
                    ip = ipaddress.ip_address(m.group(1))
                except ValueError:
                    continue  # version strings etc.
                if any(ip in net for net in DOC_NETS) or ip.is_loopback or ip.is_unspecified:
                    continue
                if ip.is_private or ip.is_global:
                    err(path, f"{where}: real-looking IP {ip} (use 192.0.2.x / 198.51.100.x / 203.0.113.x or 10.0.X.Y)")
            for m in MAC.finditer(line):
                if not m.group(1).lower().replace("-", ":").startswith("aa:bb:cc"):
                    err(path, f"{where}: MAC {m.group(1)} must use aa:bb:cc:.. placeholder prefix")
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
    n_txt = scan_secrets()
    specs = check_specs()
    n_acc = check_acceptance(specs)
    print(f"checked: {n_pb} playbooks, {n_sub} subscriptions, {len(specs)} specs, {n_acc} acceptance files, "
          f"{n_dev} example devices, {n_txt} text files scanned")
    if errors:
        print(f"FAIL: {len(errors)} problem(s)")
        for e in errors:
            print(f"  - {e}")
        return 1
    print("OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
