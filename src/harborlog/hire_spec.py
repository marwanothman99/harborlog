"""Fleet declarations for the hire families.

Statuses, the closed table/column allowlists and ``FleetSpec``
live here so both ``hire_common`` (the mechanics) and
``hire_reports`` (the report figures) can use them without a
circular import. ``hire_common`` re-exports the public names.
"""

from __future__ import annotations

from dataclasses import dataclass

from harborlog.errors import EnvironmentProblem

FLEET_STATUSES = ("available", "hired", "maintenance", "retired")
MANUAL_FLEET_STATUSES = ("available", "maintenance", "retired")
HIRE_STATUSES = ("out", "returned", "lost")
BOOKED_HIRE_STATUSES = ("booked", "out", "returned", "cancelled")
FLEET_TABLES = set("bikes kayaks paddleboards jetskis dinghies equipment carts machines".split())
HIRE_TABLES = set(
    "bike_hires kayak_hires paddleboard_hires jetski_hires dinghy_hires "
    "equipment_rentals cart_checkouts laundry_cycles".split()
)
COLUMNS = set(
    "kind seats hourly_cents daily_cents deposit_cents name price_cents "
    "cycle_minutes fuel_percent fuel_out_percent fuel_in_percent bike_id "
    "kayak_id board_id jetski_id dinghy_id equipment_id cart_id machine_id "
    "hired_at checked_out_at started_at starts_on status".split()
)


@dataclass(frozen=True)
class FleetSpec:
    table: str
    entity: str
    hire_table: str = ""
    hire_entity: str = ""
    hire_fk: str = ""
    start_column: str = "hired_at"
    out_status: str = "hired"


def checked_table(name: str, allowed: set[str]) -> str:
    if name not in allowed:
        raise EnvironmentProblem("unknown_table", f"no hire helpers for {name}")
    return name


def fleet_table(spec: FleetSpec) -> str:
    return checked_table(spec.table, FLEET_TABLES)


def hire_table(spec: FleetSpec) -> str:
    return checked_table(spec.hire_table, HIRE_TABLES)


def checked_column(name: str) -> str:
    if name not in COLUMNS:
        raise EnvironmentProblem("unknown_column", f"no hire helper for column {name}")
    return name
