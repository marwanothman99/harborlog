"""Occupancy and recurring-revenue reporting for storage resources.

Split from storage_common for size; specs and allowlists are shared.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence
from datetime import date

from harborlog import store
from harborlog.storage_common import (
    BOOKING_FKS,
    BOOKING_TABLES,
    RESOURCE_TABLES,
    Record,
    Resource,
    placeholders,
    require_name,
)

__all__ = ["occupancy", "recurring_revenue"]

_GROUP_COLUMNS = {"kind", "indoor", "level"}


def occupancy(
    conn: sqlite3.Connection,
    resource: Resource,
    today: date,
    *,
    group_column: str | None = None,
    group_values: Sequence[object] | None = None,
) -> list[Record]:
    """Free/occupied/out-of-service resource counts for ``today``.

    With ``group_values`` every value gets a row (zero-filled); with
    only ``group_column`` rows cover the values present; with neither
    a single row covers the whole fleet. Each row carries the group
    value under ``group``.
    """
    resources = require_name(resource.table, RESOURCE_TABLES, "occupancy report")
    bookings = require_name(resource.booking_table, BOOKING_TABLES, "occupancy report")
    fk = require_name(resource.booking_fk, BOOKING_FKS, "occupancy report")
    holding_statuses = resource.holding_statuses
    holding = placeholders(holding_statuses)
    day = today.isoformat()
    select = (
        "SELECT COUNT(*) AS total, "  # noqa: S608
        "SUM(CASE WHEN r.status = 'available' AND NOT EXISTS ("
        f"  SELECT 1 FROM {bookings} b WHERE b.{fk} = r.id "
        f"  AND b.status IN ({holding}) AND b.starts_on <= ? AND ? < b.ends_on"
        ") THEN 1 ELSE 0 END) AS free, "
        "SUM(CASE WHEN EXISTS ("
        f"  SELECT 1 FROM {bookings} b WHERE b.{fk} = r.id "
        f"  AND b.status IN ({holding}) AND b.starts_on <= ? AND ? < b.ends_on"
        ") THEN 1 ELSE 0 END) AS occupied, "
        "SUM(CASE WHEN r.status != 'available' THEN 1 ELSE 0 END) "
        "AS out_of_service "
    )
    window_params = (*holding_statuses, day, day, *holding_statuses, day, day)
    rows: list[Record] = []
    if group_column is not None and group_values is not None:
        column = require_name(group_column, _GROUP_COLUMNS, "occupancy report")
        for value in group_values:
            row = conn.execute(
                f"{select} FROM {resources} r WHERE r.{column} = ?",
                (*window_params, value),
            ).fetchone()
            rows.append(_occupancy_row(value, row))
    elif group_column is not None:
        column = require_name(group_column, _GROUP_COLUMNS, "occupancy report")
        grouped = store.fetch_all(
            conn,
            f"SELECT r.{column} AS grp, "  # noqa: S608
            + select.removeprefix("SELECT ")
            + f" FROM {resources} r GROUP BY r.{column} ORDER BY r.{column}",
            window_params,
        )
        rows = [
            {
                "group": row["grp"],
                "total": store.as_int(row["total"]),
                "free": store.as_int(row["free"] or 0),
                "occupied": store.as_int(row["occupied"] or 0),
                "out_of_service": store.as_int(row["out_of_service"] or 0),
            }
            for row in grouped
        ]
    else:
        row = conn.execute(f"{select} FROM {resources} r", window_params).fetchone()
        rows.append(_occupancy_row(None, row))
    return rows


def _occupancy_row(group: object, row: sqlite3.Row) -> Record:
    return {
        "group": group,
        "total": int(row["total"]),
        "free": int(row["free"] or 0),
        "occupied": int(row["occupied"] or 0),
        "out_of_service": int(row["out_of_service"] or 0),
    }


def recurring_revenue(conn: sqlite3.Connection, resource: Resource, today: date) -> tuple[int, int]:
    """``(holding bookings covering today, their monthly cents)``."""
    bookings = require_name(resource.booking_table, BOOKING_TABLES, "revenue report")
    holding_statuses = resource.holding_statuses
    row = conn.execute(
        "SELECT COUNT(*) AS bookings, COALESCE(SUM(monthly_cents), 0) AS mrr "  # noqa: S608
        f"FROM {bookings} WHERE status IN ({placeholders(holding_statuses)}) "
        "AND starts_on <= ? AND ? < ends_on",
        (*holding_statuses, today.isoformat(), today.isoformat()),
    ).fetchone()
    return int(row["bookings"]), int(row["mrr"])
