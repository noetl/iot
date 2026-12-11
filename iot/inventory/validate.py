"""Inventory validation (spec 001, FR-001/FR-002/FR-003). All-or-nothing: callers write nothing unless `ok`.

Every issue names the offending entry (`devices[3] 'lock_room1_01'`), never the secret or real network value.
"""
from __future__ import annotations

import datetime as _dt
from dataclasses import dataclass, field
from pathlib import Path
import re
from typing import Any, Iterable

import yaml

from . import rules as R


@dataclass(frozen=True)
class Issue:
    location: str
    message: str

    def __str__(self) -> str:
        return f"{self.location}: {self.message}"


@dataclass
class ValidationResult:
    errors: list[Issue] = field(default_factory=list)
    warnings: list[Issue] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors

    def raise_for_errors(self) -> None:
        if self.errors:
            raise InventoryValidationError(self.errors)


class InventoryValidationError(ValueError):
    def __init__(self, issues: Iterable[Issue]):
        self.issues = list(issues)
        super().__init__("inventory rejected:\n" + "\n".join(f"  - {i}" for i in self.issues))


def load_inventory(path: str | Path) -> Any:
    """Parse the YAML file. Shape is checked by validate_inventory()."""
    with open(path, encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def load_validated_inventory(path: str | Path, *, placeholder_only: bool = True) -> dict:
    try:
        inv = load_inventory(path)
    except (OSError, yaml.YAMLError) as exc:
        raise InventoryValidationError([Issue(str(Path(path).name), f"cannot read inventory: {type(exc).__name__}")])
    validate_inventory(inv, placeholder_only=placeholder_only).raise_for_errors()
    return inv


def validate_inventory(inv: Any, *, placeholder_only: bool = True) -> ValidationResult:
    return _Validator(placeholder_only).run(inv)


_SCALAR_DEVICE_FIELDS = ("device_type", "room_id", "protocol", "vendor", "model", "ha_entity_id",
                         "cloud_dependency", "power")


def _hashable(value: Any) -> Any:
    """Return value if it can be used in set/dict membership tests, else a sentinel that never matches."""
    return value if isinstance(value, (str, int, float, bool, type(None))) else object()


def _show(value: Any) -> str:
    """Quote a value in a message only if it is a well-formed identifier (no dots/colons, so never an IP, subnet,
    MAC or URL). Anything else is withheld: messages must not echo real network data or secrets (T013)."""
    if isinstance(value, str) and len(value) <= 64 and R.ID_RE.match(value):
        return repr(value)
    return "(value not shown)" if value is not None else "None"


def _key_label(key: Any) -> str:
    """Path segment for a mapping key: shown only when it is a plain field name."""
    return key if isinstance(key, str) and len(key) <= 64 and _FIELD_NAME.match(key) else "<key>"


_FIELD_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_-]*\Z")


def _loc(section: str, index: int, entry: Any, key: str) -> str:
    ident = entry.get(key) if isinstance(entry, dict) else None
    if isinstance(ident, str) and ident and R.ID_RE.match(ident) and len(ident) <= 64:
        return f"{section}[{index}] {ident!r}"
    return f"{section}[{index}]"


class _Validator:
    def __init__(self, placeholder_only: bool):
        self.strict = placeholder_only
        self.result = ValidationResult()

    # -- helpers ------------------------------------------------------------------------------------------
    def error(self, location: str, message: str) -> None:
        self.result.errors.append(Issue(location, message))

    def warn(self, location: str, message: str) -> None:
        self.result.warnings.append(Issue(location, message))

    def section(self, inv: dict, name: str, *, required: bool = True) -> list:
        value = inv.get(name)
        if value is None:
            if required:
                self.error(name, "section is required")
            return []
        if not isinstance(value, list):
            self.error(name, "must be a list")
            return []
        out = []
        for i, entry in enumerate(value):
            if isinstance(entry, dict):
                out.append((i, entry))
            else:
                self.error(f"{name}[{i}]", "must be a mapping")
        return out

    def unique_ids(self, section: str, entries, key: str) -> dict:
        seen: dict[str, int] = {}
        for i, e in entries:
            loc = _loc(section, i, e, key)
            ident = e.get(key)
            if not isinstance(ident, str) or not ident:
                self.error(loc, f"{key} is required")
                continue
            if not R.ID_RE.match(ident):
                self.error(loc, f"{key} must match [a-z0-9][a-z0-9_-]*")
            if ident in seen:
                self.error(loc, f"duplicate {key} (first defined at {section}[{seen[ident]}])")
                continue
            seen[ident] = i
        return seen

    def scan_values(self, location: str, value: Any, path: str = "") -> None:
        """Recursively check every key/value for secrets (both modes) and real network data (placeholder mode)."""
        if isinstance(value, dict):
            for k, v in value.items():
                label = _key_label(k)
                sub = f"{path}.{label}" if path else label
                if isinstance(k, str):
                    for problem in R.secret_value_problems(k):
                        self.error(location, f"key '{sub}' {problem}")
                    if self.strict:
                        for problem in R.real_network_data_problems(k):
                            self.error(location, f"key '{sub}' {problem}")
                if R.is_secret_key(k) and v not in (None, "", [], {}):
                    self.error(location, f"field '{sub}' looks like a literal secret; store secrets in Google Secret "
                                         "Manager and reference them via credential_alias (gsm://<GCP_PROJECT>/...)")
                    continue
                if self.strict and isinstance(k, str) and "ssid" in k.lower() and isinstance(v, str) \
                        and not R.is_angle_placeholder(v):
                    self.error(location, f"field '{sub}' must be a <PLACEHOLDER> SSID in git")
                    continue
                self.scan_values(location, v, sub)
        elif isinstance(value, list):
            for i, v in enumerate(value):
                self.scan_values(location, v, f"{path}[{i}]")
        elif isinstance(value, str):
            for problem in R.secret_value_problems(value):
                self.error(location, f"field '{path}' {problem}")
            if self.strict:
                for problem in R.real_network_data_problems(value):
                    self.error(location, f"field '{path}' {problem}")

    # -- sections -----------------------------------------------------------------------------------------
    def run(self, inv: Any) -> ValidationResult:
        if not isinstance(inv, dict):
            self.error("inventory", "top level must be a mapping")
            return self.result
        if inv.get("version") != 1:
            self.error("version", "must be 1")
        zones = self.check_zones(inv)
        rooms = self.check_rooms(inv, zones)
        vlans = self.check_vlans(inv)
        self.check_routes(inv)
        credentials = self.check_credentials(inv)
        clouds = self.check_clouds(inv)
        devices = self.check_devices(inv, rooms, vlans, credentials, clouds)
        self.check_links(inv, set(devices) | set(clouds), vlans)
        self.check_health_policy(inv)
        for key in inv:
            if key not in {"version", "zones", "rooms", "vlans", "vlan_routes", "credentials", "cloud_services",
                           "devices", "network_links", "health_policy"}:
                self.warn(_key_label(key), "unknown top-level section (ignored)")
                # still scanned: an unknown section must not smuggle secrets or real network data into git
                self.scan_values(_key_label(key), {key: inv[key]})
        return self.result

    def check_zones(self, inv: dict) -> set[str]:
        entries = self.section(inv, "zones")
        ids = self.unique_ids("zones", entries, "zone_id")
        for i, z in entries:
            if not z.get("name"):
                self.error(_loc("zones", i, z, "zone_id"), "name is required")
            self.scan_values(_loc("zones", i, z, "zone_id"), z)
        return set(ids)

    def check_rooms(self, inv: dict, zones: set[str]) -> dict[str, dict]:
        entries = self.section(inv, "rooms")
        ids = self.unique_ids("rooms", entries, "room_id")
        for i, r in entries:
            loc = _loc("rooms", i, r, "room_id")
            if _hashable(r.get("zone_id")) not in zones:
                self.error(loc, f"zone_id {_show(r.get('zone_id'))} is not a declared zone")
            if _hashable(r.get("kind")) not in R.ROOM_KINDS:
                self.error(loc, f"kind {_show(r.get('kind'))} must be one of {sorted(R.ROOM_KINDS)}")
            self.scan_values(loc, r)
        return {r["room_id"]: r for i, r in entries if ids.get(_hashable(r.get("room_id"))) == i}

    def check_vlans(self, inv: dict) -> set[str]:
        entries = self.section(inv, "vlans")
        names = self.unique_ids("vlans", entries, "name")
        vids: dict[int, str] = {}
        for i, v in entries:
            loc = _loc("vlans", i, v, "name")
            if _hashable(v.get("name")) not in R.VLAN_NAMES:
                self.error(loc, f"name must be one of {list(R.VLAN_NAMES)}")
            vid = v.get("vlan_id")
            if not isinstance(vid, int) or isinstance(vid, bool) or not 1 <= vid <= 4094:
                self.error(loc, "vlan_id must be an integer 1..4094")
            elif vid in vids:
                self.error(loc, f"duplicate vlan_id (also used by {_show(vids[vid])})")
            else:
                vids[vid] = str(v.get("name"))
            subnet = v.get("subnet")
            if subnet is not None:
                if not isinstance(subnet, str):
                    self.error(loc, "subnet must be a string")
                elif self.strict and not (R.is_doc_network(subnet) or R.is_angle_placeholder(subnet)):
                    self.error(loc, "subnet must be an RFC 5737 documentation range or <PLACEHOLDER> in git")
            if "isolated" in v and not isinstance(v["isolated"], bool):
                self.error(loc, "isolated must be true/false")
            self.scan_values(loc, {k: val for k, val in v.items() if k != "subnet"})
        missing = [n for n in R.VLAN_NAMES if n not in names]
        if entries and missing:
            self.warn("vlans", f"expected the four VLANs mgmt, iot, cameras, guest; missing {missing}")
        return {n for n in names if n in R.VLAN_NAMES}

    def check_routes(self, inv: dict) -> None:
        for i, r in self.section(inv, "vlan_routes", required=False):
            loc = f"vlan_routes[{i}]"
            for end in ("from", "to"):
                if _hashable(r.get(end)) not in R.ROUTE_TARGETS:
                    self.error(loc, f"{end} {_show(r.get(end))} must be one of {sorted(R.ROUTE_TARGETS)}")
            if r.get("from") == r.get("to"):
                self.error(loc, "from and to must differ")

    def check_credentials(self, inv: dict) -> set[str]:
        creds = inv.get("credentials")
        if creds is None:
            return set()
        if not isinstance(creds, dict):
            self.error("credentials", "must be a mapping alias -> gsm:// reference")
            return set()
        ok = set()
        for alias, ref in creds.items():
            loc = f"credentials {_show(alias)}"
            if not isinstance(alias, str) or not R.ALIAS_NAME.match(alias):
                self.error(loc, "alias must match [a-z][a-z0-9_]*")
                continue
            pattern = R.GSM_PLACEHOLDER_REF if self.strict else R.GSM_REF
            if not isinstance(ref, str) or not pattern.match(ref):
                hint = "gsm://<GCP_PROJECT>/<secret>" if self.strict else "gsm://<project>/<secret>"
                self.error(loc, f"value must be a Secret Manager reference {hint}, never a secret value")
                continue
            ok.add(alias)
        return ok

    def check_clouds(self, inv: dict) -> set[str]:
        entries = self.section(inv, "cloud_services", required=False)
        ids = self.unique_ids("cloud_services", entries, "service_id")
        for i, c in entries:
            self.scan_values(_loc("cloud_services", i, c, "service_id"), c)
        return set(ids)

    def check_devices(self, inv, rooms, vlans, credentials, clouds) -> dict[str, dict]:
        entries = self.section(inv, "devices")
        if not entries and isinstance(inv.get("devices"), list):
            self.error("devices", "at least one device is required")
        ids = self.unique_ids("devices", entries, "device_id")
        for cid in set(ids) & clouds:
            self.error(f"devices {_show(cid)}", "device_id collides with a cloud_services service_id")
        macs: dict[str, str] = {}
        edge_boxes = []
        for i, d in entries:
            loc = _loc("devices", i, d, "device_id")
            d = dict(d)
            for key in _SCALAR_DEVICE_FIELDS:
                if d.get(key) is not None and not isinstance(d[key], str):
                    self.error(loc, f"{key} must be a string")
                    d[key] = None
            for key in R.DEVICE_REQUIRED:
                if key == "device_id":
                    continue
                if d.get(key) in (None, ""):
                    hint = " (room assignment)" if key == "room_id" else ""
                    self.error(loc, f"{key}{hint} is required")
            if d.get("device_type") == R.EDGE_TYPE:
                edge_boxes.append(loc)
            room = d.get("room_id")
            if room not in (None, "") and room not in rooms:
                self.error(loc, f"room_id {_show(room)} is not a declared room")
            elif room in rooms and rooms[room].get("kind") in R.PRIVATE_ROOM_KINDS \
                    and d.get("device_type") in R.CAPTURE_TYPES:
                self.error(loc, "cameras/audio capture devices are never allowed in a guest room (Constitution III)")
            proto = d.get("protocol")
            if proto not in (None, "") and proto not in R.PROTOCOLS:
                self.error(loc, f"protocol {_show(proto)} must be one of {sorted(R.PROTOCOLS)}")
            if "safety_critical" in d and not isinstance(d["safety_critical"], bool):
                self.error(loc, "safety_critical must be true or false")
            self.check_device_vlan(loc, d, vlans)
            self.check_device_network(loc, d, macs)
            alias = d.get("credential_alias")
            if alias is not None:
                is_ref = isinstance(alias, str) and (R.GSM_PLACEHOLDER_REF if self.strict else R.GSM_REF).match(alias)
                if not is_ref and _hashable(alias) not in credentials:
                    self.error(loc, "credential_alias must be a declared alias in `credentials` or a "
                                    "gsm://<GCP_PROJECT>/... reference (never a literal secret)")
            dep = d.get("cloud_dependency")
            if dep is not None and _hashable(dep) not in clouds:
                self.error(loc, f"cloud_dependency {_show(dep)} is not a declared cloud_services entry")
            if "monitored" in d and not isinstance(d["monitored"], bool):
                self.error(loc, "monitored must be true or false")
            hb = d.get("heartbeat_window_minutes")
            if hb is not None and (not isinstance(hb, int) or isinstance(hb, bool) or hb <= 0):
                self.error(loc, "heartbeat_window_minutes must be a positive integer")
            if d.get("power") is not None and _hashable(d["power"]) not in R.POWER_SOURCES:
                self.error(loc, f"power must be one of {sorted(R.POWER_SOURCES)}")
            inst = d.get("install_date")
            if inst is not None and not isinstance(inst, _dt.date) and not R.is_angle_placeholder(inst):
                try:
                    _dt.date.fromisoformat(str(inst))
                except ValueError:
                    self.error(loc, "install_date must be YYYY-MM-DD or a <PLACEHOLDER>")
            self.scan_values(loc, {k: v for k, v in d.items() if k not in ("ip", "mac", "credential_alias")})
        if len(edge_boxes) != 1 and entries:
            self.error("devices", f"exactly one device_type: edge_box is required (found {len(edge_boxes)})")
        return {d["device_id"]: d for i, d in entries if ids.get(_hashable(d.get("device_id"))) == i}

    def check_device_vlan(self, loc: str, d: dict, vlans: set[str]) -> None:
        vlan = d.get("vlan")
        if isinstance(vlan, list):
            self.error(loc, "vlan must name exactly one VLAN (use trunk_vlans for tagged uplinks)")
        elif vlan is not None and _hashable(vlan) not in vlans:
            self.error(loc, f"vlan {_show(vlan)} is not a declared VLAN")
        elif vlan is None and d.get("protocol") in R.IP_PROTOCOLS:
            self.error(loc, "vlan is required for IP devices (wifi/poe/ethernet)")
        trunk = d.get("trunk_vlans")
        if trunk is not None:
            if not isinstance(trunk, list) or any(_hashable(t) not in vlans for t in trunk):
                self.error(loc, "trunk_vlans must be a list of declared VLANs")

    def check_device_network(self, loc: str, d: dict, macs: dict[str, str]) -> None:
        ip = d.get("ip")
        if ip is not None:
            if not isinstance(ip, str):
                self.error(loc, "ip must be a quoted string")
            elif self.strict and not R.is_placeholder_ip(ip):
                self.error(loc, "ip is not a placeholder (use 192.0.2.x / 198.51.100.x / 203.0.113.x, 10.0.X.Y "
                                "or <PLACEHOLDER>; real values belong in config/devices.yaml on the edge box)")
            elif not self.strict and not (R.parse_ip(ip) or R.is_placeholder_ip(ip)):
                self.error(loc, "ip is not a valid IP address")
            elif d.get("protocol") not in R.IP_PROTOCOLS and d.get("protocol") is not None:
                self.warn(loc, "ip set on a non-IP protocol device")
        mac = d.get("mac")
        if mac is not None:
            if not isinstance(mac, str):
                self.error(loc, "mac must be a quoted string")
                return
            if self.strict and not R.is_placeholder_mac(mac):
                self.error(loc, "mac is not a placeholder (use aa:bb:cc:xx:xx:xx or <PLACEHOLDER>)")
                return
            if not R.is_angle_placeholder(mac) and not R.is_valid_mac(mac):
                self.error(loc, "mac is not a valid MAC address")
                return
            if not R.is_angle_placeholder(mac):
                norm = R.normalize_mac(mac)
                owner = d.get("device_id")
                if norm in macs:
                    self.error(loc, f"duplicate mac (same value as {_show(macs[norm])})")
                else:
                    macs[norm] = str(owner)

    def check_links(self, inv: dict, nodes: set[str], vlans: set[str]) -> None:
        seen: dict[tuple, int] = {}
        for i, link in self.section(inv, "network_links"):
            loc = f"network_links[{i}] {_show(link.get('from'))}->{_show(link.get('to'))}"
            for end in ("from", "to"):
                if _hashable(link.get(end)) not in nodes:
                    self.error(loc, f"{end} {_show(link.get(end))} is not a declared device or cloud service")
            if link.get("from") == link.get("to"):
                self.error(loc, "self-link")
            if _hashable(link.get("medium")) not in R.LINK_MEDIA:
                self.error(loc, f"medium {_show(link.get('medium'))} must be one of {sorted(R.LINK_MEDIA)}")
            if link.get("vlan") is not None and _hashable(link["vlan"]) not in vlans:
                self.error(loc, f"vlan {_show(link['vlan'])} is not a declared VLAN")
            tags = link.get("vlans")
            if tags is not None and (not isinstance(tags, list) or any(_hashable(t) not in vlans for t in tags)):
                self.error(loc, "vlans must be a list of declared VLANs")
            pair = tuple(sorted((str(link.get("from")), str(link.get("to")))))
            if pair in seen:
                self.error(loc, f"duplicate link (also network_links[{seen[pair]}])")
            seen[pair] = i
            self.scan_values(loc, link)

    def check_health_policy(self, inv: dict) -> None:
        pol = inv.get("health_policy")
        if pol is None:
            return
        if not isinstance(pol, dict):
            self.error("health_policy", "must be a mapping")
            return
        for key in ("default_window_minutes", "safety_critical_window_minutes", "low_battery_pct"):
            v = pol.get(key)
            if v is not None and (isinstance(v, bool) or not isinstance(v, (int, float)) or v <= 0):
                self.error("health_policy", f"{key} must be a positive number")
        by_type = pol.get("window_minutes_by_type")
        if by_type is not None and (not isinstance(by_type, dict) or any(
                isinstance(v, bool) or not isinstance(v, (int, float)) or v <= 0 for v in by_type.values())):
            self.error("health_policy", "window_minutes_by_type must map device_type -> positive minutes")
