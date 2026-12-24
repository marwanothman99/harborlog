"""Report figures for the hire fleets.

Status counts, utilisation, revenue and window overdue rows;
``hire_common`` re-exports these so existing imports keep working.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from harborlog import store, validate
from harborlog.hire_spec import (
    FLEET_TABLES,
    HIRE_TABLES,
    FleetSpec,
    checked_column,
    checked_table,
    fleet_table,
    hire_table,
)

Conn = sqlite3.Connection
Row = dict[str, object]


def window_days(record: Row) -> int:
    return (
        validate.parse_date(str(record["ends_on"]), "ends_on")
        - validate.parse_date(str(record["starts_on"]), "starts_on")
    ).days


def overdue_window_rows(conn: Conn, select: str, *, alias: str, today: date) -> list[Row]:
    rows = store.fetch_all(
        conn,
        select + f"WHERE {alias}.status = 'out' AND {alias}.ends_on < ? "
        f"ORDER BY {alias}.ends_on, {alias}.id",
        (today.isoformat(),),
    )
    for row in rows:
        row["days_overdue"] = (today - validate.parse_date(str(row["ends_on"]), "ends_on")).days
    return rows


def status_counts(conn: Conn, table: str, statuses: tuple[str, ...]) -> dict[str, int]:
    return store.grouped_counts(
        conn,
        "SELECT status, COUNT(*) FROM "  # noqa: S608
        f"{checked_table(table, FLEET_TABLES | HIRE_TABLES)} GROUP BY status",
        statuses,
    )


def working_fleet(counts: dict[str, int]) -> int:
    return sum(count for status, count in counts.items() if status != "retired")


def utilisation_basis_points(part: int, whole: int) -> int | None:
    return part * 10000 // whole if whole else None


def returned_revenue(conn: Conn, spec: FleetSpec) -> int:
    return store.fetch_count(
        conn,
        f"SELECT COALESCE(SUM(charge_cents), 0) FROM {hire_table(spec)} WHERE status = 'returned'",  # noqa: S608
    )


def rentable_count(conn: Conn, spec: FleetSpec) -> int:
    return store.fetch_count(
        conn,
        f"SELECT COUNT(*) FROM {fleet_table(spec)} WHERE status != 'retired'",  # noqa: S608
    )


def in_use_today(conn: Conn, spec: FleetSpec, today: date) -> int:
    return store.fetch_count(
        conn,
        f"SELECT COUNT(DISTINCT {checked_column(spec.hire_fk)}) FROM {hire_table(spec)} "  # noqa: S608
        "WHERE status IN ('booked', 'out') AND starts_on <= ? AND ? < ends_on",
        (today.isoformat(), today.isoformat()),
    )
