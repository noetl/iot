"""SQL generation for the `iot` schema (db/schema.sql, PostgreSQL 16). No DB driver: output is a script that a
NoETL `postgres` step (or psql) executes. Every script is one transaction (BEGIN ... COMMIT): all-or-nothing.

- inventory_upsert_sql(): idempotent upsert of zones, rooms, devices (by device_id) and declared links; room
  changes are logged as `room_change` events + iot.device_room_history rows before the row is overwritten
  (FR-003/FR-008); devices missing from the file are deactivated (never deleted).
- health_sweep_sql(): device_health upsert, transition events, alert raise (idempotent) / auto-resolve,
  maintenance tasks (FR-006/FR-007/FR-008).
- prepare_inventory_load(): validate -> topology -> SQL, returning no SQL at all when validation fails.

Values are rendered as escaped literals (standard_conforming_strings=on, the PG default).
"""
from __future__ import annotations

import datetime as _dt
import ipaddress
import json
from typing import Any, Iterable, Mapping

from . import rules as R
from .topology import build_topology
from .validate import validate_inventory

INVENTORY_SUBJECT = "inventory"  # iot.event.device_id for inventory-level events
DEVICE_COLUMNS = (
    ("device_type", "text"), ("vendor", "text"), ("model", "text"), ("room_id", "text"), ("protocol", "text"),
    ("vlan", "text"), ("trunk_vlans", "text[]"), ("ip", "inet"), ("mac", "macaddr"), ("ha_entity_id", "text"),
    ("credential_alias", "text"), ("safety_critical", "boolean"), ("tags", "text[]"), ("install_date", "date"),
    ("cloud_dependency", "text"), ("monitored", "boolean"), ("heartbeat_window_minutes", "integer"),
    ("power_source", "text"), ("attributes", "jsonb"), ("active", "boolean"),
)
_COLUMN_KEYS = {"device_id", "device_type", "vendor", "model", "room_id", "protocol", "vlan", "trunk_vlans", "ip",
                "mac", "ha_entity_id", "credential_alias", "safety_critical", "tags", "install_date",
                "cloud_dependency", "monitored", "heartbeat_window_minutes", "power"}


# --- literals ------------------------------------------------------------------------------------------------
def sql_literal(value: Any) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return repr(value)
    text = str(value)
    if "\x00" in text:
        raise ValueError("NUL byte not allowed in SQL literal")
    return "'" + text.replace("'", "''") + "'"


def _typed(value: Any, sql_type: str) -> str:
    return f"{sql_literal(value)}::{sql_type}"


def _array(values: Iterable[Any]) -> str:
    items = [sql_literal(str(v)) for v in values]
    return f"ARRAY[{', '.join(items)}]::text[]" if items else "'{}'::text[]"


def _json(value: Any) -> str:
    return _typed(json.dumps(value, sort_keys=True, default=str, separators=(",", ":")), "jsonb")


def _ts(value: Any) -> str:
    if value is None:
        return "NULL::timestamptz"
    if isinstance(value, _dt.datetime):
        value = value.isoformat()
    return _typed(value, "timestamptz")


# --- inventory ------------------------------------------------------------------------------------------------
def _device_values(d: Mapping[str, Any]) -> dict[str, str]:
    ip = d.get("ip")
    ip_ok = isinstance(ip, str) and _parse_ip(ip)
    mac = d.get("mac")
    mac_ok = isinstance(mac, str) and R.is_valid_mac(mac)
    inst = d.get("install_date")
    if isinstance(inst, _dt.date):
        inst_val = inst.isoformat()
    elif isinstance(inst, str) and not R.is_angle_placeholder(inst):
        inst_val = inst
    else:
        inst_val = None
    attributes = {k: v for k, v in d.items() if k not in _COLUMN_KEYS}
    if isinstance(ip, str) and not ip_ok:
        attributes["ip_placeholder"] = ip
    if isinstance(mac, str) and not mac_ok:
        attributes["mac_placeholder"] = mac
    if isinstance(inst, str) and inst_val is None:
        attributes["install_date_placeholder"] = inst
    tags = list(d.get("tags") or []) + [t for t in d.get("fov_tags") or [] if t not in (d.get("tags") or [])]
    raw = {
        "device_type": (d.get("device_type"), "text"), "vendor": (d.get("vendor"), "text"),
        "model": (d.get("model"), "text"), "room_id": (d.get("room_id"), "text"),
        "protocol": (d.get("protocol"), "text"), "vlan": (d.get("vlan"), "text"),
        "ip": (ip if ip_ok else None, "inet"), "mac": (R.normalize_mac(mac) if mac_ok else None, "macaddr"),
        "ha_entity_id": (d.get("ha_entity_id"), "text"), "credential_alias": (d.get("credential_alias"), "text"),
        "safety_critical": (d.get("safety_critical") is True, "boolean"), "install_date": (inst_val, "date"),
        "cloud_dependency": (d.get("cloud_dependency"), "text"), "monitored": (d.get("monitored") is not False,
                                                                               "boolean"),
        "heartbeat_window_minutes": (d.get("heartbeat_window_minutes"), "integer"),
        "power_source": (d.get("power"), "text"), "active": (True, "boolean"),
    }
    out = {k: _typed(v, t) for k, (v, t) in raw.items()}
    out["trunk_vlans"] = _array(d.get("trunk_vlans") or [])
    out["tags"] = _array(tags)
    out["attributes"] = _json(attributes)
    return out


def _parse_ip(value: str) -> bool:
    try:
        ipaddress.ip_address(value)
        return True
    except ValueError:
        return False


def _require_corr(correlation_id: Any) -> str:
    """Correlation ids are written into SQL comments/literals: only [A-Za-z0-9_.:-]{1,128} is accepted."""
    if not R.is_safe_correlation_id(correlation_id):
        raise ValueError("unsafe correlation_id (allowed: [A-Za-z0-9_.:-]{1,128})")
    return correlation_id


def _event(device: str, kind: str, severity: str, corr: str, payload: Any) -> str:
    return (f"INSERT INTO iot.event (device_id, kind, severity, correlation_id, occurred_at, payload)\n"
            f"VALUES ({sql_literal(device)}, {sql_literal(kind)}, {sql_literal(severity)}, {sql_literal(corr)}, "
            f"now(), {_json(payload)});")


def inventory_upsert_sql(inv: Mapping[str, Any], correlation_id: str, *, topology: Mapping[str, Any] | None = None,
                         source: str | None = None) -> str:
    """Idempotent, transactional upsert of a VALIDATED inventory. Call validate_inventory() first."""
    c = sql_literal(_require_corr(correlation_id))
    out = [f"-- generated by iot.inventory.sql (spec 001); correlation_id={correlation_id}", "BEGIN;"]

    zones = [z for z in inv.get("zones") or []]
    if zones:
        rows = ",\n  ".join(f"({sql_literal(z['zone_id'])}, {sql_literal(z['name'])})" for z in zones)
        out.append(f"INSERT INTO iot.zone (zone_id, name) VALUES\n  {rows}\n"
                   "ON CONFLICT (zone_id) DO UPDATE SET name = EXCLUDED.name;")
    rooms = [r for r in inv.get("rooms") or []]
    if rooms:
        rows = ",\n  ".join(f"({sql_literal(r['room_id'])}, {sql_literal(r['zone_id'])}, {sql_literal(r['kind'])})"
                            for r in rooms)
        out.append(f"INSERT INTO iot.room (room_id, zone_id, kind) VALUES\n  {rows}\n"
                   "ON CONFLICT (room_id) DO UPDATE SET zone_id = EXCLUDED.zone_id, kind = EXCLUDED.kind;")

    tracked = [name for name, _ in DEVICE_COLUMNS if name != "room_id"]
    for d in inv.get("devices") or []:
        dev = sql_literal(d["device_id"])
        room = sql_literal(d["room_id"])
        vals = _device_values(d)
        out.append(f"-- device {dev}")
        # 1. change events are computed against the current row BEFORE it is overwritten (conditional => idempotent)
        out.append(
            "INSERT INTO iot.event (device_id, kind, severity, correlation_id, occurred_at, payload)\n"
            f"SELECT {dev}, 'device_added', 'info', {c}, now(), "
            f"jsonb_build_object('room_id', {room}, 'source', 'inventory_load')\n"
            f"WHERE NOT EXISTS (SELECT 1 FROM iot.device WHERE device_id = {dev});")
        out.append(
            "INSERT INTO iot.event (device_id, kind, severity, correlation_id, occurred_at, payload)\n"
            f"SELECT d.device_id, 'room_change', 'info', {c}, now(), "
            f"jsonb_build_object('from_room', d.room_id, 'to_room', {room}, 'source', 'inventory_load')\n"
            f"FROM iot.device d WHERE d.device_id = {dev} AND d.room_id IS DISTINCT FROM {room};")
        cur = ", ".join(f"d.{name}" for name in tracked)
        new = ", ".join(vals[name] for name in tracked)
        out.append(
            "INSERT INTO iot.event (device_id, kind, severity, correlation_id, occurred_at, payload)\n"
            f"SELECT d.device_id, 'device_updated', 'info', {c}, now(), "
            "jsonb_build_object('source', 'inventory_load')\n"
            f"FROM iot.device d WHERE d.device_id = {dev}\n"
            f"  AND ROW({cur})\n  IS DISTINCT FROM ROW({new});")
        # 2. room history: close the open assignment if the room changed
        out.append(f"UPDATE iot.device_room_history SET valid_to = now()\n"
                   f"WHERE device_id = {dev} AND valid_to IS NULL AND room_id IS DISTINCT FROM {room};")
        # 3. upsert by device id
        cols = ["device_id"] + [name for name, _ in DEVICE_COLUMNS]
        values = [dev] + [vals[name] for name, _ in DEVICE_COLUMNS]
        updates = ",\n  ".join(f"{name} = EXCLUDED.{name}" for name, _ in DEVICE_COLUMNS)
        out.append(f"INSERT INTO iot.device ({', '.join(cols)})\nVALUES ({', '.join(values)})\n"
                   f"ON CONFLICT (device_id) DO UPDATE SET\n  {updates};")
        # 4. open a history row for the (new) room
        out.append(f"INSERT INTO iot.device_room_history (device_id, room_id, valid_from, correlation_id)\n"
                   f"SELECT {dev}, {room}, now(), {c}\n"
                   f"WHERE NOT EXISTS (SELECT 1 FROM iot.device_room_history "
                   f"WHERE device_id = {dev} AND valid_to IS NULL);")

    ids = _array(d["device_id"] for d in inv.get("devices") or [])
    out.append("-- devices no longer in the inventory file are deactivated (history is kept)")
    gone = f"SELECT device_id FROM iot.device WHERE active AND NOT (device_id = ANY ({ids}))"
    out.append("INSERT INTO iot.event (device_id, kind, severity, correlation_id, occurred_at, payload)\n"
               f"SELECT device_id, 'device_deactivated', 'warning', {c}, now(), "
               "jsonb_build_object('source', 'inventory_load')\n"
               f"FROM iot.device WHERE active AND NOT (device_id = ANY ({ids}));")
    # same transaction: close the open room assignment and resolve open alerts/tasks (the sweep only reads active
    # devices, so nothing else would ever close them)
    out.append(f"UPDATE iot.device_room_history SET valid_to = now()\n"
               f"WHERE valid_to IS NULL AND device_id IN ({gone});")
    out.append("INSERT INTO iot.event (device_id, kind, severity, correlation_id, occurred_at, payload)\n"
               f"SELECT a.device_id, 'alert_resolved', 'info', {c}, now(), "
               "jsonb_build_object('kind', a.kind, 'resolution', 'deactivated')\n"
               f"FROM iot.alert a WHERE a.status <> 'resolved' AND a.device_id IN ({gone});")
    out.append(f"UPDATE iot.alert SET status = 'resolved', resolved_at = now(), resolution = 'deactivated'\n"
               f"WHERE status <> 'resolved' AND device_id IN ({gone});")
    out.append(f"UPDATE iot.maintenance_task SET status = 'cancelled', closed_at = now(), resolution = 'deactivated'\n"
               f"WHERE status = 'open' AND device_id IN ({gone});")
    out.append(f"UPDATE iot.device SET active = false WHERE active AND NOT (device_id = ANY ({ids}));")

    out.append("-- declared links are replaced as a set (observed/auto-discovered links keep their own source)")
    out.append("DELETE FROM iot.network_link WHERE source = 'inventory';")
    links = list(inv.get("network_links") or [])
    if links:
        rows = []
        for link in links:
            tags = link.get("vlans") if isinstance(link.get("vlans"), list) else []
            rows.append(f"({sql_literal(link['from'])}, {sql_literal(link['to'])}, {sql_literal(link['medium'])}, "
                        f"{sql_literal(link.get('vlan'))}, {_array(tags)}, 'inventory')")
        out.append("INSERT INTO iot.network_link (from_node, to_node, medium, vlan, vlans, source) VALUES\n  "
                   + ",\n  ".join(rows) + ";")

    violations = list((topology or {}).get("violations") or [])
    for v in violations:
        out.append(_event(v.get("node") or "network", "segmentation_violation", v["severity"], correlation_id,
                          {"code": v["code"], "message": v["message"], "vlan": v.get("vlan")}))

    out.append(_event(INVENTORY_SUBJECT, "inventory_load", "info", correlation_id, {
        "source": source, "zones": len(zones), "rooms": len(rooms), "devices": len(inv.get("devices") or []),
        "network_links": len(links), "violations": len(violations)}))
    out.append("COMMIT;")
    return "\n".join(out) + "\n"


def prepare_inventory_load(inv: Any, *, placeholder_only: bool = True, correlation_id: str | None = None,
                           source: str | None = None) -> dict:
    """Validate -> topology -> SQL. When validation fails, `sql` is None: nothing may be written (all-or-nothing)."""
    corr = R.safe_correlation_id(correlation_id)  # unsafe/empty -> fresh uuid (it is rendered into SQL)
    result = validate_inventory(inv, placeholder_only=placeholder_only)
    plan = {"valid": result.ok, "correlation_id": corr, "errors": [str(e) for e in result.errors],
            "warnings": [str(w) for w in result.warnings], "violations": [], "sql": None, "counts": {}}
    if not result.ok:
        return plan
    topo = build_topology(inv)
    plan["violations"] = topo["violations"]
    plan["warnings"] += [f"{w['node']}: {w['message']}" for w in topo["warnings"]]
    plan["counts"] = {"zones": len(inv.get("zones") or []), "rooms": len(inv.get("rooms") or []),
                      "devices": len(inv.get("devices") or []), "network_links": len(inv.get("network_links") or []),
                      "violations": len(topo["violations"])}
    plan["sql"] = inventory_upsert_sql(inv, corr, topology=topo, source=source)
    return plan


# --- health sweep ---------------------------------------------------------------------------------------------
def health_sweep_sql(result: Mapping[str, Any]) -> str:
    """Persist an evaluate_health() result. Idempotent on re-run (partial unique indexes on open alerts/tasks)."""
    _require_corr(result["correlation_id"])
    at = _ts(result["evaluated_at"])
    out = [f"-- generated by iot.inventory.sql (spec 001 health sweep); correlation_id={result['correlation_id']}",
           "BEGIN;"]
    states = result.get("states") or {}
    if states:
        rows = []
        for dev_id, st in states.items():
            rows.append(f"({sql_literal(dev_id)}, {sql_literal(st['status'])}, {at}, {_json(st['reasons'])}, "
                        f"{sql_literal(st.get('via'))}, {sql_literal(st.get('battery_pct'))}, "
                        f"{_ts(st.get('last_seen_at'))}, {at}, {sql_literal(st['correlation_id'])})")
        out.append(
            "INSERT INTO iot.device_health AS h (device_id, status, since, reasons, via_device_id, battery_pct, "
            "last_seen_at, evaluated_at, correlation_id) VALUES\n  " + ",\n  ".join(rows) + "\n"
            "ON CONFLICT (device_id) DO UPDATE SET\n"
            "  since = CASE WHEN h.status IS DISTINCT FROM EXCLUDED.status\n"
            "               THEN EXCLUDED.since ELSE h.since END,\n"
            "  status = EXCLUDED.status, reasons = EXCLUDED.reasons, via_device_id = EXCLUDED.via_device_id,\n"
            "  battery_pct = EXCLUDED.battery_pct, last_seen_at = EXCLUDED.last_seen_at,\n"
            "  evaluated_at = EXCLUDED.evaluated_at, correlation_id = EXCLUDED.correlation_id;")
    for t in result.get("transitions") or []:
        out.append(_event(t["device_id"], "health_transition", t["severity"], t["correlation_id"],
                          {"from": t["from"], "to": t["to"], "reasons": t["reasons"]}))
    for a in result.get("alerts_raise") or []:
        out.append(
            "INSERT INTO iot.alert (device_id, kind, severity, status, correlation_id, opened_at, message, details)\n"
            f"VALUES ({sql_literal(a['device_id'])}, {sql_literal(a['kind'])}, {sql_literal(a['severity'])}, 'open', "
            f"{sql_literal(a['correlation_id'])}, {at}, {sql_literal(a['message'])}, {_json(a['details'])})\n"
            "ON CONFLICT (device_id, kind) WHERE status <> 'resolved' DO NOTHING;")
        out.append(_event(a["device_id"], "alert_raised", a["severity"], a["correlation_id"],
                          {"kind": a["kind"], "message": a["message"]}))
    for a in result.get("alerts_resolve") or []:
        out.append(f"UPDATE iot.alert SET status = 'resolved', resolved_at = {at}, "
                   f"resolution = {sql_literal(a['resolution'])}\n"
                   f"WHERE device_id = {sql_literal(a['device_id'])} AND kind = {sql_literal(a['kind'])} "
                   "AND status <> 'resolved';")
        out.append(_event(a["device_id"], "alert_resolved", "info", a["correlation_id"],
                          {"kind": a["kind"], "resolution": a["resolution"]}))
    for t in result.get("tasks_open") or []:
        out.append(
            "INSERT INTO iot.maintenance_task (device_id, kind, status, correlation_id, opened_at, details)\n"
            f"VALUES ({sql_literal(t['device_id'])}, {sql_literal(t['kind'])}, 'open', "
            f"{sql_literal(t['correlation_id'])}, {at}, {_json(t['details'])})\n"
            "ON CONFLICT (device_id, kind) WHERE status = 'open' DO NOTHING;")
        out.append(_event(t["device_id"], "task_opened", "warning", t["correlation_id"], {"kind": t["kind"]}))
    for t in result.get("tasks_resolve") or []:
        out.append(f"UPDATE iot.maintenance_task SET status = 'auto_closed', closed_at = {at}, "
                   f"resolution = {sql_literal(t['resolution'])}\n"
                   f"WHERE device_id = {sql_literal(t['device_id'])} AND kind = {sql_literal(t['kind'])} "
                   "AND status = 'open';")
        out.append(_event(t["device_id"], "task_closed", "info", t["correlation_id"], {"kind": t["kind"]}))
    out.append("COMMIT;")
    return "\n".join(out) + "\n"
