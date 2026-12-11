"""Local CLI for spec 001 (no network, no database):

    python3 -m iot.inventory validate config/devices.example.yaml           # exit 1 on errors or violations
    python3 -m iot.inventory topology config/devices.example.yaml [--format mermaid|json]
    python3 -m iot.inventory sql config/devices.example.yaml [--correlation-id ID]  # prints the upsert script
    python3 -m iot.inventory health config/devices.example.yaml --observations obs.json [--now ISO] [--sql]

Add --edge to allow real network data (only for config/devices.yaml on the edge box, never in git).
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone

import yaml

from .health import evaluate_health
from .sql import health_sweep_sql, prepare_inventory_load
from .topology import build_topology, render_mermaid
from .validate import InventoryValidationError, load_inventory, load_validated_inventory, validate_inventory


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python3 -m iot.inventory", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="command", required=True)

    def add(name: str, help_text: str) -> argparse.ArgumentParser:
        sp = sub.add_parser(name, help=help_text)
        sp.add_argument("inventory", help="inventory YAML (config/devices.example.yaml format)")
        sp.add_argument("--edge", action="store_true",
                        help="edge-box mode: allow real IPs/MACs/SSIDs (never for files in git)")
        return sp

    add("validate", "validate inventory + segmentation")
    t = add("topology", "render the topology")
    t.add_argument("--format", choices=("mermaid", "json"), default="mermaid")
    s = add("sql", "print the idempotent upsert SQL")
    s.add_argument("--correlation-id")
    h = add("health", "evaluate device health from observations")
    h.add_argument("--observations", required=True,
                   help='JSON: {"<device_id>": {"last_seen_at": ISO, "battery_pct": n, "cloud_reachable": bool}}')
    h.add_argument("--now", help="evaluation time (ISO-8601, default: current UTC time)")
    h.add_argument("--previous", help='JSON: {"<device_id>": "<status>"} from the last sweep')
    h.add_argument("--unreachable-cloud", action="append", default=[])
    h.add_argument("--correlation-id")
    h.add_argument("--sql", action="store_true", help="print the persistence SQL instead of JSON")
    return p


def _read_json(path: str | None) -> dict:
    if not path:
        return {}
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    placeholder_only = not args.edge

    if args.command == "validate":
        try:
            inv = load_inventory(args.inventory)
        except (OSError, ValueError, yaml.YAMLError) as exc:
            print(f"ERROR: cannot read {args.inventory}: {type(exc).__name__}")
            return 1
        result = validate_inventory(inv, placeholder_only=placeholder_only)
        for e in result.errors:
            print(f"ERROR {e}")
        for w in result.warnings:
            print(f"WARN  {w}")
        if not result.ok:
            print(f"REJECTED: {len(result.errors)} error(s); nothing may be loaded")
            return 1
        topo = build_topology(inv)
        for v in topo["violations"]:
            print(f"VIOLATION [{v['severity']}] {v['code']} {v['node'] or '-'}: {v['message']}")
        for w in topo["warnings"]:
            print(f"WARN  {w['code']} {w['node'] or '-'}: {w['message']}")
        devices = len(inv.get("devices") or [])
        if topo["violations"]:
            print(f"VALID with {len(topo['violations'])} segmentation violation(s) ({devices} devices)")
            return 1
        print(f"OK: {devices} devices, {len(inv.get('rooms') or [])} rooms, "
              f"{len(inv.get('network_links') or [])} links")
        return 0

    try:
        inv = load_validated_inventory(args.inventory, placeholder_only=placeholder_only)
    except InventoryValidationError as exc:
        print(str(exc))
        return 1

    if args.command == "topology":
        topo = build_topology(inv)
        print(json.dumps(topo, indent=2, sort_keys=True) if args.format == "json" else render_mermaid(topo), end="")
        if args.format == "json":
            print()
        return 0
    if args.command == "sql":
        plan = prepare_inventory_load(inv, placeholder_only=placeholder_only, correlation_id=args.correlation_id,
                                      source=args.inventory)
        print(plan["sql"], end="")
        return 0
    # health
    now = args.now or datetime.now(timezone.utc).isoformat()
    result = evaluate_health(inv, _read_json(args.observations), now, previous=_read_json(args.previous),
                             unreachable_clouds=args.unreachable_cloud, correlation_id=args.correlation_id)
    if args.sql:
        print(health_sweep_sql(result), end="")
    else:
        print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
