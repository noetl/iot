"""Network topology model (spec 001, US2, FR-004/FR-005/FR-009).

Graph: devices (incl. edge box, switches, APs, coordinators) + cloud services as nodes; `network_links` as edges
(declared child -> parent, traversed undirected). Paths are computed by BFS from the single edge box over LAN
devices only (cloud services are never on a LAN path). A device's VLAN is its own `vlan`, or — for radio/wired
devices behind a coordinator/IO module — the VLAN inherited from its parent.

Expects an inventory that passed validate_inventory(); it tolerates partial data (e.g. rows rebuilt from the DB
for the health sweep) and simply reports what it cannot resolve.
"""
from __future__ import annotations

import re
from collections import deque
from typing import Any, Mapping

from . import rules as R

CRITICAL = "critical"
WARNING = "warning"


def _str(value: Any) -> str | None:
    return value if isinstance(value, str) and value else None


def build_topology(inv: Mapping[str, Any]) -> dict:
    devices = [d for d in inv.get("devices") or [] if isinstance(d, dict) and _str(d.get("device_id"))]
    by_id: dict[str, dict] = {}
    for d in devices:
        by_id.setdefault(d["device_id"], d)
    clouds = {c["service_id"]: c for c in inv.get("cloud_services") or []
              if isinstance(c, dict) and _str(c.get("service_id"))}
    rooms = {r["room_id"]: r for r in inv.get("rooms") or [] if isinstance(r, dict) and _str(r.get("room_id"))}
    vlans = {v["name"]: v for v in inv.get("vlans") or [] if isinstance(v, dict) and _str(v.get("name"))}
    links = [l for l in inv.get("network_links") or [] if isinstance(l, dict)]

    adjacency: dict[str, list[str]] = {i: [] for i in by_id}
    link_index: dict[frozenset, dict] = {}
    for link in links:
        a, b = _str(link.get("from")), _str(link.get("to"))
        if a in by_id and b in by_id and a != b:
            adjacency[a].append(b)
            adjacency[b].append(a)
            link_index.setdefault(frozenset((a, b)), link)
    for nbrs in adjacency.values():
        nbrs.sort()

    edge = next((d["device_id"] for d in devices if d.get("device_type") == R.EDGE_TYPE), None)
    parent: dict[str, str | None] = {}
    hops: dict[str, int] = {}
    order: list[str] = []
    if edge is not None:
        parent[edge], hops[edge] = None, 0
        queue = deque([edge])
        while queue:
            cur = queue.popleft()
            order.append(cur)
            for nxt in adjacency[cur]:
                if nxt not in hops:
                    parent[nxt], hops[nxt] = cur, hops[cur] + 1
                    queue.append(nxt)

    vlan_of: dict[str, str | None] = {}
    inherited: dict[str, bool] = {}
    for dev_id in order:  # BFS order: parents resolved before children
        own = _str(by_id[dev_id].get("vlan"))
        p = parent[dev_id]
        vlan_of[dev_id] = own if own else (vlan_of.get(p) if p else None)
        inherited[dev_id] = not own and vlan_of[dev_id] is not None
    for dev_id in by_id:
        if dev_id not in vlan_of:
            vlan_of[dev_id], inherited[dev_id] = _str(by_id[dev_id].get("vlan")), False

    def path_of(dev_id: str) -> list[str]:
        if dev_id not in hops:
            return []
        out, cur = [dev_id], dev_id
        while parent[cur] is not None:
            cur = parent[cur]
            out.append(cur)
        return out

    nodes = []
    for dev_id in sorted(by_id, key=lambda i: (hops.get(i, 10**6), i)):
        d = by_id[dev_id]
        room = rooms.get(d.get("room_id"), {}) if _str(d.get("room_id")) else {}
        nodes.append({
            "id": dev_id,
            "kind": "device",
            "device_type": d.get("device_type"),
            "room_id": d.get("room_id"),
            "zone_id": room.get("zone_id"),
            "protocol": d.get("protocol"),
            "vlan": vlan_of[dev_id],
            "vlan_inherited": inherited[dev_id],
            "trunk_vlans": list(d.get("trunk_vlans") or []),
            "safety_critical": d.get("safety_critical") is True,
            "monitored": d.get("monitored", True) is not False,
            "cloud_dependency": d.get("cloud_dependency"),
            "reachable": dev_id in hops,
            "parent": parent.get(dev_id),
            "hops": hops.get(dev_id),
            "path": path_of(dev_id),
        })
    for cid in sorted(clouds):
        nodes.append({"id": cid, "kind": "cloud", "name": clouds[cid].get("name"), "vlan": None,
                      "reachable": None, "parent": None, "hops": None, "path": [],
                      "dependants": sorted(i for i, d in by_id.items() if d.get("cloud_dependency") == cid)})

    violations, warnings = _segmentation(inv, by_id, rooms, vlans, vlan_of, hops, parent, link_index)
    return {
        "edge_box": edge,
        "vlans": [{"name": n, "vlan_id": v.get("vlan_id"), "isolated": v.get("isolated") is True}
                  for n, v in sorted(vlans.items(), key=lambda kv: _vlan_rank(kv[0]))],
        "nodes": nodes,
        "links": [{"from": l.get("from"), "to": l.get("to"), "medium": l.get("medium"),
                   "vlans": _link_vlans(l)} for l in links],
        "violations": violations,
        "warnings": warnings,
        "ok": not violations,
    }


def _vlan_rank(name: str | None) -> tuple:
    return (R.VLAN_NAMES.index(name) if name in R.VLAN_NAMES else len(R.VLAN_NAMES), name or "")


def _link_vlans(link: Mapping[str, Any]) -> list[str]:
    if isinstance(link.get("vlans"), list):
        return [v for v in link["vlans"] if isinstance(v, str)]
    return [link["vlan"]] if _str(link.get("vlan")) else []


def _segmentation(inv, by_id, rooms, vlans, vlan_of, hops, parent, link_index):
    violations: list[dict] = []
    warnings: list[dict] = []

    def add(bucket, code, severity, message, node=None, **extra):
        item = {"code": code, "severity": severity, "node": node, "message": message}
        item.update(extra)
        bucket.append(item)

    for dev_id in sorted(by_id):
        d = by_id[dev_id]
        vlan = vlan_of[dev_id]
        if dev_id not in hops:
            add(violations, "NO_PATH_TO_EDGE", WARNING, f"{dev_id} has no network path to the edge box", dev_id)
        if vlan is None:
            add(violations, "NO_VLAN", WARNING, f"{dev_id} is not tagged with a VLAN (own or via its parent)", dev_id)
        if vlan == R.GUEST_VLAN and d.get("safety_critical") is True:
            add(violations, "SAFETY_CRITICAL_ON_GUEST_VLAN", CRITICAL,
                f"safety-critical device {dev_id} sits on the guest VLAN", dev_id, vlan=vlan)
        if vlan == R.GUEST_VLAN and d.get("device_type") in R.CAPTURE_TYPES:
            add(violations, "CAMERA_ON_GUEST_VLAN", CRITICAL,
                f"camera/capture device {dev_id} sits on the guest VLAN", dev_id, vlan=vlan)
        elif d.get("device_type") in R.CAMERA_TYPES and vlan not in (None, "cameras"):
            add(warnings, "CAMERA_NOT_ON_CAMERAS_VLAN", WARNING, f"camera {dev_id} is on VLAN {vlan}, expected cameras",
                dev_id, vlan=vlan)
        carried = set(d.get("trunk_vlans") or []) | ({_str(d.get("vlan"))} - {None})
        if d.get("device_type") not in R.SWITCHING_TYPES and R.GUEST_VLAN in carried and carried & R.DEVICE_VLANS:
            add(violations, "GUEST_BRIDGED", CRITICAL,
                f"{dev_id} is attached to the guest VLAN and to {sorted(carried & R.DEVICE_VLANS)}; only switches, "
                "APs and the firewall may carry the guest VLAN", dev_id, vlan=R.GUEST_VLAN)
        own = _str(d.get("vlan"))
        p = parent.get(dev_id)
        if own and p:
            tags = _link_vlans(link_index.get(frozenset((dev_id, p)), {}))
            if tags and own not in tags:
                add(warnings, "LINK_VLAN_MISMATCH", WARNING,
                    f"uplink {dev_id} -> {p} does not carry {dev_id}'s VLAN {own} (carries {tags})", dev_id)

    guest = vlans.get(R.GUEST_VLAN)
    if guest is not None:
        if guest.get("isolated") is not True:
            add(violations, "GUEST_NOT_ISOLATED", CRITICAL, "guest VLAN is not marked isolated: true", None,
                vlan=R.GUEST_VLAN)
        routes: dict[str, set[str]] = {}
        for r in inv.get("vlan_routes") or []:
            if isinstance(r, dict) and _str(r.get("from")) and _str(r.get("to")):
                routes.setdefault(r["from"], set()).add(r["to"])
        prev: dict[str, str] = {}
        queue = deque([R.GUEST_VLAN])
        seen = {R.GUEST_VLAN}
        while queue:
            cur = queue.popleft()
            for nxt in sorted(routes.get(cur, ())):
                if nxt not in seen:
                    seen.add(nxt)
                    prev[nxt] = cur
                    queue.append(nxt)
        for target in sorted(seen & R.DEVICE_VLANS, key=_vlan_rank):
            chain, cur = [target], target
            while cur in prev:
                cur = prev[cur]
                chain.append(cur)
            add(violations, "GUEST_REACHES_VLAN", CRITICAL,
                f"guest VLAN can reach {target} via vlan_routes ({' -> '.join(reversed(chain))})", None, vlan=target)
    return violations, warnings


# --- Mermaid rendering (dashboard, FR-009) -------------------------------------------------------------------
_STATUS_CLASSES = {"offline": "offline", "degraded": "degraded", "cloud-unreachable": "cloudless",
                   "unreachable-via-parent": "unreachable", "online": "online"}


def _mermaid_ids(node_ids: list[str]) -> dict[str, str]:
    out: dict[str, str] = {}
    used: set[str] = set()
    for nid in node_ids:
        base = "n_" + re.sub(r"[^A-Za-z0-9_]", "_", nid)
        mid, n = base, 2
        while mid in used:
            mid, n = f"{base}_{n}", n + 1
        used.add(mid)
        out[nid] = mid
    return out


def _label(text: str) -> str:
    return text.replace('"', "#quot;")


def render_mermaid(topology: Mapping[str, Any], health: Mapping[str, str] | None = None) -> str:
    """Render a Mermaid flowchart grouped by VLAN. `health` optionally maps device_id -> status for overlays."""
    health = health or {}
    nodes = list(topology.get("nodes") or [])
    ids = _mermaid_ids([n["id"] for n in nodes])
    vlan_ids = {v["name"]: v.get("vlan_id") for v in topology.get("vlans") or []}
    lines = ["flowchart TD"]

    groups: dict[str | None, list[dict]] = {}
    for n in nodes:
        if n["kind"] == "device":
            groups.setdefault(n.get("vlan"), []).append(n)
    for vlan in sorted(set(groups) | set(vlan_ids), key=_vlan_rank):
        title = f"VLAN {vlan} ({vlan_ids[vlan]})" if vlan in vlan_ids else (f"VLAN {vlan}" if vlan else "no VLAN")
        lines.append(f'  subgraph {"vlan_" + (vlan or "none")}["{_label(title)}"]')
        for n in groups.get(vlan, []):
            parts = [n["id"], str(n.get("device_type") or "")]
            if n.get("room_id"):
                parts.append(f"room: {n['room_id']}")
            if n["id"] in health:
                parts.append(f"status: {health[n['id']]}")
            label = _label("<br/>".join(parts))
            shape = f'[("{label}")]' if n.get("device_type") == R.EDGE_TYPE else f'["{label}"]'
            lines.append(f"    {ids[n['id']]}{shape}")
        lines.append("  end")
    clouds = [n for n in nodes if n["kind"] == "cloud"]
    if clouds:
        lines.append('  subgraph clouds["Vendor clouds (optional, Constitution II)"]')
        for n in clouds:
            lines.append(f'    {ids[n["id"]]}(["{_label(n["id"])}"])')
        lines.append("  end")

    for link in topology.get("links") or []:
        a, b = link.get("from"), link.get("to")
        if a in ids and b in ids:
            text = " ".join([str(link.get("medium") or "")] + [str(v) for v in link.get("vlans") or []]).strip()
            lines.append(f'  {ids[a]} -->|"{_label(text)}"| {ids[b]}' if text else f"  {ids[a]} --> {ids[b]}")
    for n in nodes:
        dep = n.get("cloud_dependency")
        if n["kind"] == "device" and dep in ids:
            lines.append(f'  {ids[n["id"]]} -.->|"api"| {ids[dep]}')

    lines += [
        "  classDef safety stroke:#b00020,stroke-width:3px",
        "  classDef violation fill:#fde0e0,stroke:#b00020",
        "  classDef offline fill:#e0e0e0,stroke:#555,stroke-dasharray:4 3",
        "  classDef unreachable fill:#eeeeee,stroke:#888,stroke-dasharray:2 2",
        "  classDef degraded fill:#fff4cc,stroke:#a67c00",
        "  classDef cloudless fill:#e6efff,stroke:#335",
        "  classDef online fill:#e3f6e3,stroke:#2e7d32",
    ]
    safety = [ids[n["id"]] for n in nodes if n.get("safety_critical")]
    if safety:
        lines.append(f"  class {','.join(safety)} safety")
    bad = sorted({ids[v["node"]] for v in topology.get("violations") or [] if v.get("node") in ids})
    if bad:
        lines.append(f"  class {','.join(bad)} violation")
    by_status: dict[str, list[str]] = {}
    for dev_id, status in sorted(health.items()):
        cls = _STATUS_CLASSES.get(status)
        if cls and dev_id in ids:
            by_status.setdefault(cls, []).append(ids[dev_id])
    for cls, members in sorted(by_status.items()):
        lines.append(f"  class {','.join(members)} {cls}")
    return "\n".join(lines) + "\n"
