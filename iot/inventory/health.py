"""Device health computation (spec 001, US3, FR-006/FR-007/FR-008).

Statuses (FR-006 plus two edge-case states from the spec):
  online                  heartbeat within the window, battery OK
  degraded                heartbeat OK but battery below the threshold -> "replace battery" task
  offline                 no heartbeat within the window (or never seen) -> alert (critical if safety-critical)
  cloud-unreachable       device depends on a vendor cloud that is unreachable (distinct from offline)
  unreachable-via-parent  an upstream node (e.g. Zigbee coordinator) is offline; the device is not individually
                          failed, the parent's alert carries the affected devices
  unmonitored             infrastructure without a heartbeat source yet (`monitored: false`)

Heartbeat windows are configurable (`health_policy` in the inventory, or HealthPolicy). Defaults are the owner
decision of 2026-12-10 (FR-007): 15 min for leak/propane and other safety-critical devices, 60 min for everything
else. The two extra states above are kept by the same decision.

This module never actuates anything: it only classifies, raises/resolves alerts and opens maintenance tasks.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Iterable, Mapping

from . import rules as R
from .topology import build_topology

ONLINE, DEGRADED, OFFLINE = "online", "degraded", "offline"
CLOUD_UNREACHABLE, VIA_PARENT, UNMONITORED = "cloud-unreachable", "unreachable-via-parent", "unmonitored"
UNKNOWN = "unknown"
STATUSES = (ONLINE, DEGRADED, OFFLINE, CLOUD_UNREACHABLE, VIA_PARENT, UNMONITORED)
ALERT_OFFLINE = "device_offline"
TASK_BATTERY = "replace_battery"

_DEFAULT_BY_TYPE = {"water_leak": 15.0, "propane_detector": 15.0}


@dataclass(frozen=True)
class HealthPolicy:
    default_window_minutes: float = 60.0
    safety_critical_window_minutes: float = 15.0
    window_minutes_by_type: Mapping[str, float] = field(default_factory=lambda: dict(_DEFAULT_BY_TYPE))
    low_battery_pct: float = 20.0

    @classmethod
    def from_mapping(cls, data: Mapping[str, Any] | None) -> "HealthPolicy":
        data = data or {}
        by_type = dict(_DEFAULT_BY_TYPE)
        by_type.update({str(k): float(v) for k, v in (data.get("window_minutes_by_type") or {}).items()})
        base = cls()
        return cls(
            default_window_minutes=float(data.get("default_window_minutes", base.default_window_minutes)),
            safety_critical_window_minutes=float(
                data.get("safety_critical_window_minutes", base.safety_critical_window_minutes)),
            window_minutes_by_type=by_type,
            low_battery_pct=float(data.get("low_battery_pct", base.low_battery_pct)),
        )

    def window_for(self, device: Mapping[str, Any]) -> float:
        own = device.get("heartbeat_window_minutes")
        if isinstance(own, (int, float)) and not isinstance(own, bool) and own > 0:
            return float(own)
        if device.get("device_type") in self.window_minutes_by_type:
            return float(self.window_minutes_by_type[device["device_type"]])
        if device.get("safety_critical") is True:
            return float(self.safety_critical_window_minutes)
        return float(self.default_window_minutes)


def parse_ts(value: Any) -> datetime | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        dt = value
    else:
        try:
            dt = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
        except ValueError:
            return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def _num(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _minutes(value: float) -> int | float:
    return int(value) if float(value).is_integer() else round(value, 1)


def observations_from_events(events: Iterable[Mapping[str, Any]]) -> dict[str, dict]:
    """Fold device events (tests/fixtures/events format) into per-device observations.

    A heartbeat with payload.status == "missing" is a watchdog report: it does NOT count as the device being seen;
    its payload.last_seen_at is used instead (same rule as playbooks/ingest/device_event_ingest.yaml).
    """
    obs: dict[str, dict] = {}
    for ev in sorted(events, key=lambda e: str(e.get("ts") or "")):
        dev = ev.get("device_id")
        if not dev:
            continue
        payload = ev.get("payload") or {}
        cur = obs.setdefault(dev, {})
        missing = ev.get("kind") == "heartbeat" and str(payload.get("status", "")).lower() == "missing"
        seen = payload.get("last_seen_at") if missing else ev.get("ts")
        if missing:
            cur["last_seen_at"] = seen
        else:
            prev = parse_ts(cur.get("last_seen_at"))
            new = parse_ts(seen)
            if new is not None and (prev is None or new >= prev):
                cur["last_seen_at"] = seen
        battery = payload.get("battery_pct", payload.get("battery"))
        if battery is not None:
            cur["battery_pct"] = battery
        if "cloud_reachable" in payload:
            cur["cloud_reachable"] = payload["cloud_reachable"]
        elif not missing:  # any sign of life clears a stale cloud outage (same rule as the ingest playbook)
            cur.pop("cloud_reachable", None)
    return obs


def _pairs(items: Iterable[Any] | None) -> set[tuple[str, str]]:
    out = set()
    for it in items or ():
        if isinstance(it, Mapping):
            out.add((str(it.get("device_id")), str(it.get("kind"))))
        else:
            dev, kind = it
            out.add((str(dev), str(kind)))
    return out


def evaluate_health(inventory: Mapping[str, Any], observations: Mapping[str, Mapping[str, Any]], now: Any, *,
                    previous: Mapping[str, str] | None = None,
                    open_alerts: Iterable[Any] | None = None,
                    open_tasks: Iterable[Any] | None = None,
                    unreachable_clouds: Iterable[str] = (),
                    policy: HealthPolicy | None = None,
                    correlation_id: str | None = None,
                    topology: Mapping[str, Any] | None = None) -> dict:
    """Classify every device and derive transitions, alerts and tasks. Pure function: no I/O."""
    now_dt = parse_ts(now)
    if now_dt is None:
        raise ValueError("now must be a datetime or ISO-8601 timestamp")
    topo = topology or build_topology(inventory)
    policy = policy or HealthPolicy.from_mapping(inventory.get("health_policy"))
    cid = R.safe_correlation_id(correlation_id)  # unsafe/empty -> fresh uuid (it is rendered into SQL)
    devices = {d["device_id"]: d for d in inventory.get("devices") or [] if isinstance(d, dict) and d.get("device_id")}
    clouds_down = set(unreachable_clouds or ())
    previous = previous or {}
    alerts_open = _pairs(open_alerts)
    tasks_open_set = _pairs(open_tasks)

    states: dict[str, dict] = {}
    for node in topo["nodes"]:  # BFS order: ancestors are classified before their children
        if node["kind"] != "device" or node["id"] not in devices:
            continue
        dev_id, d = node["id"], devices[node["id"]]
        o = observations.get(dev_id) or {}
        last_seen = parse_ts(o.get("last_seen_at"))
        battery = _num(o.get("battery_pct", o.get("battery")))
        window = policy.window_for(d)
        dep = d.get("cloud_dependency")
        via = None
        if d.get("device_type") == R.EDGE_TYPE:
            status, reasons = ONLINE, ["edge box hosts the sweep"]
        elif d.get("monitored") is False:
            status, reasons = UNMONITORED, ["no heartbeat source (monitored: false)"]
        elif dep and (dep in clouds_down or o.get("cloud_reachable") is False):
            status, reasons = CLOUD_UNREACHABLE, [f"vendor cloud {dep} unreachable"]
        else:
            via = _offline_ancestor(node["path"][1:], states)
            if via:
                status, reasons = VIA_PARENT, [f"upstream {via} is offline"]
            elif last_seen is None:
                status, reasons = OFFLINE, ["never seen (no heartbeat recorded)"]
            elif (now_dt - last_seen).total_seconds() > window * 60:
                age = (now_dt - last_seen).total_seconds() / 60
                status, reasons = OFFLINE, [f"last seen {_minutes(round(age, 1))} min ago "
                                            f"(window {_minutes(window)} min)"]
            elif battery is not None and battery < policy.low_battery_pct:
                status, reasons = DEGRADED, [f"battery {_minutes(battery)}% below {_minutes(policy.low_battery_pct)}%"]
            else:
                status, reasons = ONLINE, []
        states[dev_id] = {
            "status": status, "reasons": reasons, "via": via,
            "device_type": d.get("device_type"), "room_id": d.get("room_id"),
            "safety_critical": d.get("safety_critical") is True,
            "window_minutes": _minutes(window),
            "last_seen_at": last_seen.isoformat() if last_seen else None,
            "battery_pct": battery,
            "correlation_id": f"{cid}:{dev_id}",
        }

    affected: dict[str, list[str]] = {}
    for dev_id, st in states.items():
        if st["via"]:
            affected.setdefault(st["via"], []).append(dev_id)

    transitions, raise_, resolve, t_open, t_resolve = [], [], [], [], []
    for dev_id, st in states.items():
        old, new, corr = previous.get(dev_id, UNKNOWN), st["status"], st["correlation_id"]
        if old != new:
            sev = "info"
            if new == OFFLINE:
                sev = "critical" if st["safety_critical"] else "warning"
            elif new in (VIA_PARENT, CLOUD_UNREACHABLE, DEGRADED):
                sev = "warning"
            transitions.append({"device_id": dev_id, "from": old, "to": new, "severity": sev,
                                "reasons": st["reasons"], "correlation_id": corr})
        key = (dev_id, ALERT_OFFLINE)
        if new == OFFLINE and key not in alerts_open:
            kids = sorted(affected.get(dev_id, []))
            kids_sc = [k for k in kids if states[k]["safety_critical"]]
            sev = "critical" if st["safety_critical"] or kids_sc else "warning"
            msg = f"{dev_id} ({st['device_type']}, room {st['room_id']}) is offline: {'; '.join(st['reasons'])}"
            if kids:
                msg += f"; {len(kids)} device(s) unreachable behind it"
            raise_.append({"device_id": dev_id, "kind": ALERT_OFFLINE, "severity": sev, "message": msg,
                           "correlation_id": corr,
                           "details": {"room_id": st["room_id"], "reasons": st["reasons"],
                                       "window_minutes": st["window_minutes"], "affected": kids,
                                       "affected_safety_critical": kids_sc}})
        elif new in (ONLINE, DEGRADED) and key in alerts_open:
            resolve.append({"device_id": dev_id, "kind": ALERT_OFFLINE, "correlation_id": corr,
                            "resolution": "auto: heartbeat received"})
        tkey = (dev_id, TASK_BATTERY)
        battery = st["battery_pct"]
        if new == DEGRADED and tkey not in tasks_open_set:
            t_open.append({"device_id": dev_id, "kind": TASK_BATTERY, "correlation_id": corr,
                           "details": {"room_id": st["room_id"], "battery_pct": battery,
                                       "threshold_pct": _minutes(policy.low_battery_pct)}})
        elif tkey in tasks_open_set and battery is not None and battery >= policy.low_battery_pct \
                and new in (ONLINE, DEGRADED):
            t_resolve.append({"device_id": dev_id, "kind": TASK_BATTERY, "correlation_id": corr,
                              "resolution": "auto: battery level restored"})

    counts = {s: 0 for s in STATUSES}
    for st in states.values():
        counts[st["status"]] += 1
    critical = sorted(i for i, st in states.items() if st["safety_critical"] and st["status"] in (OFFLINE, VIA_PARENT))
    if critical or any(a["severity"] == "critical" for a in raise_):
        severity = "critical"
    elif counts[OFFLINE] or counts[VIA_PARENT] or counts[CLOUD_UNREACHABLE] or counts[DEGRADED]:
        severity = "warning"
    else:
        severity = "ok"
    return {
        "correlation_id": cid,
        "evaluated_at": now_dt.isoformat(),
        "policy": {"default_window_minutes": policy.default_window_minutes,
                   "safety_critical_window_minutes": policy.safety_critical_window_minutes,
                   "window_minutes_by_type": dict(policy.window_minutes_by_type),
                   "low_battery_pct": policy.low_battery_pct},
        "states": states,
        "transitions": transitions,
        "alerts_raise": raise_,
        "alerts_resolve": resolve,
        "tasks_open": t_open,
        "tasks_resolve": t_resolve,
        "summary": {"counts": counts, "critical": critical, "severity": severity},
    }


def _offline_ancestor(ancestors: list[str], states: Mapping[str, dict]) -> str | None:
    for a in ancestors:  # nearest first
        st = states.get(a)
        if st is None:
            continue
        if st["status"] == OFFLINE:
            return a
        if st["status"] == VIA_PARENT:
            return st["via"]
    return None


def sweep_from_db_state(state: Any, now: Any, *, policy: HealthPolicy | None = None,
                        unreachable_clouds: Iterable[str] = (), correlation_id: str | None = None) -> dict:
    """Run evaluate_health() on rows read from Postgres by playbooks/inventory/device_health_sweep.yaml.

    `state` = {"devices": [...], "links": [...], "health": [...], "open_alerts": [...], "open_tasks": [...]}
    (or a one-row list of that, as a postgres step may return it).
    """
    if isinstance(state, list):
        state = state[0] if state else {}
    state = state or {}
    devices, observations = [], {}
    for row in state.get("devices") or []:
        d = {k: row.get(k) for k in ("device_id", "device_type", "room_id", "vlan", "cloud_dependency",
                                     "heartbeat_window_minutes")}
        d["safety_critical"] = row.get("safety_critical") is True
        d["monitored"] = row.get("monitored") is not False
        devices.append({k: v for k, v in d.items() if v is not None})
        observations[row["device_id"]] = {"last_seen_at": row.get("last_seen_at"),
                                          "battery_pct": row.get("battery_pct"),
                                          "cloud_reachable": row.get("cloud_reachable")}
    inventory = {
        "devices": devices,
        "network_links": [{"from": l.get("from_node"), "to": l.get("to_node"), "medium": l.get("medium"),
                           "vlan": l.get("vlan")} for l in state.get("links") or []],
        "cloud_services": [{"service_id": c} for c in sorted({d["cloud_dependency"] for d in devices
                                                              if d.get("cloud_dependency")})],
    }
    previous = {h["device_id"]: h["status"] for h in state.get("health") or [] if h.get("device_id")}
    return evaluate_health(inventory, observations, now, previous=previous,
                           open_alerts=state.get("open_alerts"), open_tasks=state.get("open_tasks"),
                           unreachable_clouds=unreachable_clouds, policy=policy or HealthPolicy(),
                           correlation_id=correlation_id)
