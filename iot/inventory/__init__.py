"""Spec 001 — device inventory & network topology core (pure Python: stdlib + PyYAML, Python 3.11+).

    validate  -> validate_inventory() / load_validated_inventory()      FR-001/FR-002/FR-003
    topology  -> build_topology() / render_mermaid()                    FR-004/FR-005/FR-009
    health    -> evaluate_health() / sweep_from_db_state()               FR-006/FR-007
    sql       -> prepare_inventory_load() / health_sweep_sql()           FR-003/FR-008

Used by playbooks/inventory/*.yaml python steps (repo root on sys.path) and by the local CLI:
    python3 -m iot.inventory {validate,topology,sql,health} <inventory.yaml>
No network, database or device access happens in this package.
"""
from .health import (HealthPolicy, evaluate_health, observations_from_events, parse_ts,  # noqa: F401
                     sweep_from_db_state)
from .sql import health_sweep_sql, inventory_upsert_sql, prepare_inventory_load, sql_literal  # noqa: F401
from .topology import build_topology, render_mermaid  # noqa: F401
from .validate import (InventoryValidationError, Issue, ValidationResult, load_inventory,  # noqa: F401
                       load_validated_inventory, validate_inventory)

__all__ = [
    "HealthPolicy", "InventoryValidationError", "Issue", "ValidationResult", "build_topology", "evaluate_health",
    "health_sweep_sql", "inventory_upsert_sql", "load_inventory", "load_validated_inventory",
    "observations_from_events", "parse_ts", "prepare_inventory_load", "render_mermaid", "sql_literal",
    "sweep_from_db_state", "validate_inventory",
]
