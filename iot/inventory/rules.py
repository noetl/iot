"""Vocabulary and placeholder/secret rules for the device inventory (spec 001, AGENTS.md, Constitution III/IV).

Two modes:
- placeholder-only (default, for anything in git): network data must be documentation/placeholder values.
- edge mode (`placeholder_only=False`, for config/devices.yaml on the edge box): real IPs/MACs/SSIDs allowed.
Secrets are rejected in both modes. Error messages never echo the offending value.
"""
from __future__ import annotations

import ipaddress
import re
from urllib.parse import urlsplit

# --- vocabulary --------------------------------------------------------------------------------------------
VLAN_NAMES = ("mgmt", "iot", "cameras", "guest")
DEVICE_VLANS = frozenset({"mgmt", "iot", "cameras"})  # guest must never reach these (Constitution IV)
GUEST_VLAN = "guest"
ROUTE_TARGETS = frozenset(VLAN_NAMES) | {"internet"}

PROTOCOLS = frozenset({"zigbee", "zwave", "wifi", "poe", "ethernet", "wired", "wired_relay", "usb", "thread", "ble"})
IP_PROTOCOLS = frozenset({"wifi", "poe", "ethernet"})
LINK_MEDIA = frozenset({"ethernet", "poe", "wifi", "zigbee", "zwave", "usb", "wired", "wan", "thread", "ble"})
ROOM_KINDS = frozenset({"guest_room", "common", "utility", "exterior", "staff"})
PRIVATE_ROOM_KINDS = frozenset({"guest_room"})
CAPTURE_TYPES = frozenset({"camera", "doorbell_camera", "microphone"})  # no cameras/audio in guest rooms
CAMERA_TYPES = frozenset({"camera", "doorbell_camera"})
EDGE_TYPE = "edge_box"
SWITCHING_TYPES = frozenset({"switch", "access_point", "router"})  # may legitimately trunk the guest VLAN
POWER_SOURCES = frozenset({"battery", "mains", "poe", "usb"})

DEVICE_REQUIRED = ("device_id", "device_type", "room_id", "protocol", "safety_critical")
ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]*\Z")  # \Z: `$` would accept a trailing newline

# --- placeholders ------------------------------------------------------------------------------------------
DOC_NETS = tuple(ipaddress.ip_network(n) for n in ("192.0.2.0/24", "198.51.100.0/24", "203.0.113.0/24"))
ANGLE_PLACEHOLDER = re.compile(r"^<[A-Za-z0-9_.:/ -]+>\Z")
ANGLE_TOKEN = re.compile(r"<[A-Za-z0-9_.:/ -]+>")
TEN_ZERO_PLACEHOLDER = re.compile(r"^10\.0\.[A-Z]+\.[A-Z]+\Z", re.I)
PLACEHOLDER_MAC = re.compile(r"^aa:bb:cc(?::[0-9a-f]{2}){3}\Z")
MAC_FORMAT = re.compile(r"^[0-9a-f]{2}(?:[:-][0-9a-f]{2}){5}\Z")
IPV4_IN_TEXT = re.compile(r"(?<![\d.])(\d{1,3}(?:\.\d{1,3}){3})(?![\d.])")
MAC_IN_TEXT = re.compile(r"(?<![0-9A-Fa-f:])((?:[0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2})(?![0-9A-Fa-f:])")

# --- secrets -----------------------------------------------------------------------------------------------
ALIAS_NAME = re.compile(r"^[a-z][a-z0-9_]*\Z")
GSM_PLACEHOLDER_REF = re.compile(r"^gsm://<GCP_PROJECT>/[A-Za-z0-9_.-]+\Z")
GSM_REF = re.compile(r"^gsm://(?:<GCP_PROJECT>|[a-z][a-z0-9-]{4,28}[a-z0-9])/[A-Za-z0-9_.-]+\Z")
# Searched anywhere in the key after camelCase -> snake_case + lower-casing, so wifiPassword, wifi_passphrase and
# adminPass are caught. `pin` must be a whole word (doorPin, pin_code) so ping/spinner/spin_rate stay allowed.
SECRET_KEY = re.compile(
    r"passw|passphrase|passcode|(?<!by)(?<!com)pass(?:\Z|_)|pwd|secret|token|api_?key|access_?key|private_?key|psk|wpa|wifi_?key"
    r"|lock_?code|(?:^|_)pin(?:_?code)?(?:\Z|_)|credential(?!_alias\Z)")
_CAMEL = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")
TOKEN_SHAPES = re.compile(
    r"(ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|AKIA[0-9A-Z]{16}|sk-[A-Za-z0-9]{20,}|xox[bap]-[A-Za-z0-9-]{10,}"
    r"|AIza[0-9A-Za-z_\-]{30,}|-----BEGIN [A-Z ]*PRIVATE KEY-----|eyJ[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{20,})")
URL_SCHEME = re.compile(r"\b([a-z][a-z0-9+.-]*)://", re.I)
URL_USERINFO = re.compile(r"\b[a-z][a-z0-9+.-]*://[^/\s@<>]+@", re.I)


def is_angle_placeholder(value: object) -> bool:
    return isinstance(value, str) and bool(ANGLE_PLACEHOLDER.match(value))


def parse_ip(value: str):
    try:
        return ipaddress.ip_address(value)
    except ValueError:
        return None


def is_doc_ip(value: str) -> bool:
    ip = parse_ip(value)
    return ip is not None and any(ip in net for net in DOC_NETS)


def is_placeholder_ip(value: str) -> bool:
    return is_angle_placeholder(value) or bool(TEN_ZERO_PLACEHOLDER.match(value)) or is_doc_ip(value)


def is_doc_network(value: str) -> bool:
    try:
        net = ipaddress.ip_network(value, strict=False)
    except ValueError:
        return False
    return any(net.version == d.version and net.subnet_of(d) for d in DOC_NETS)


def normalize_mac(value: str) -> str:
    return value.strip().lower().replace("-", ":")


def is_placeholder_mac(value: str) -> bool:
    return is_angle_placeholder(value) or bool(PLACEHOLDER_MAC.match(normalize_mac(value)))


def is_valid_mac(value: str) -> bool:
    return bool(MAC_FORMAT.match(value.strip().lower()))


def real_network_data_problems(value: str) -> list[str]:
    """Placeholder-only mode: describe real-looking network data inside a free-text value (without echoing it)."""
    problems = []
    for m in IPV4_IN_TEXT.finditer(value):
        ip = parse_ip(m.group(1))
        if ip is not None and not any(ip in net for net in DOC_NETS) and not ip.is_loopback:
            problems.append("contains a real-looking IPv4 address (use 192.0.2.x / 198.51.100.x / 203.0.113.x "
                            "or 10.0.X.Y placeholders)")
            break
    for m in MAC_IN_TEXT.finditer(value):
        if not normalize_mac(m.group(1)).startswith("aa:bb:cc"):
            problems.append("contains a real-looking MAC address (use the aa:bb:cc:xx:xx:xx placeholder prefix)")
            break
    for m in URL_SCHEME.finditer(value):
        if m.group(1).lower() == "gsm":
            continue
        if ANGLE_TOKEN.search(value):
            continue
        host = urlsplit(value[m.start():].split()[0]).hostname or ""
        if not (is_placeholder_ip(host) or host in ("localhost",)):
            problems.append("contains a real-looking URL host (use a <PLACEHOLDER> or 10.0.X.Y)")
            break
    return problems


def secret_value_problems(value: str) -> list[str]:
    """Both modes: secret material inside any string value."""
    problems = []
    if TOKEN_SHAPES.search(value):
        problems.append("looks like a real credential/token; use a gsm://<GCP_PROJECT>/... credential alias")
    if URL_USERINFO.search(value):
        problems.append("URL embeds credentials (user:password@); use a credential alias")
    return problems


def is_secret_key(key: object) -> bool:
    if not isinstance(key, str):
        return False
    k = _CAMEL.sub("_", key).lower()
    return k != "credential_alias" and SECRET_KEY.search(k) is not None


# --- correlation ids (rendered into SQL comments and literals; P2 review fix) ----------------------------------
CORRELATION_ID = re.compile(r"[A-Za-z0-9_.:-]{1,128}")


def is_safe_correlation_id(value: object) -> bool:
    return isinstance(value, str) and CORRELATION_ID.fullmatch(value) is not None


def safe_correlation_id(value: object) -> str:
    """Return `value` if it is a safe correlation id, else a fresh uuid4 (never echo/trust an unsafe id)."""
    import uuid
    return value if is_safe_correlation_id(value) else str(uuid.uuid4())
