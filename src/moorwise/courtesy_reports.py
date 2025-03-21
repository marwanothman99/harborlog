"""Courtesy car reporting: overdue bookings and fleet summary."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from moorwise import hire_common, store
from moorwise.courtesy import (
    _BOOKING_SELECT,
    BOOKING_STATUSES,
    CAR_STATUSES,
    FUEL_CENTS_PER_PERCENT,
    MIN_FUEL_PERCENT_TO_BOOK,
    OVERDUE_GRACE,
    _with_charge,
)
from moorwise.crew import parse_datetime


def overdue_bookings(
    conn: sqlite3.Connection, now: datetime | None = None
) -> list[dict[str, object]]:
    """Bookings still out strictly more than an hour past their end."""
    moment = now or datetime.now()
    rows = store.fetch_all(
        conn,
        _BOOKING_SELECT + "WHERE b.status = 'out' ORDER BY b.ends_at, b.id",
    )
    return [
        _with_charge(row)
        for row in rows
        if parse_datetime(str(row["ends_at"]), "ends_at") + OVERDUE_GRACE < moment
    ]


def courtesy_report(conn: sqlite3.Connection, now: datetime | None = None) -> dict[str, object]:
    """Fleet counts, utilisation, fuel state, overdue and revenue."""
    by_status = store.grouped_counts(
        conn, "SELECT status, COUNT(*) FROM courtesy_cars GROUP BY status", CAR_STATUSES
    )
    working = by_status["available"] + by_status["out"]
    fuel_used = store.fetch_count(
        conn,
        "SELECT COALESCE(SUM(MAX(0, fuel_out_percent - fuel_in_percent)), 0) "
        "FROM courtesy_bookings WHERE status = 'returned'",
    )
    return {
        "cars_by_status": by_status,
        "bookings_by_status": store.grouped_counts(
            conn,
            "SELECT status, COUNT(*) FROM courtesy_bookings GROUP BY status",
            BOOKING_STATUSES,
        ),
        "total_cars": sum(by_status.values()),
        "working_fleet": working,
        "cars_out": by_status["out"],
        "utilisation_basis_points": hire_common.utilisation_basis_points(by_status["out"], working),
        "low_fuel_available": store.fetch_count(
            conn,
            "SELECT COUNT(*) FROM courtesy_cars " "WHERE status = 'available' AND fuel_percent < ?",
            (MIN_FUEL_PERCENT_TO_BOOK,),
        ),
        "overdue_bookings": len(overdue_bookings(conn, now)),
        "fuel_used_percent": fuel_used,
        "fuel_revenue_cents": fuel_used * FUEL_CENTS_PER_PERCENT,
        "revenue_cents": store.fetch_count(
            conn,
            "SELECT COALESCE(SUM(charge_cents), 0) FROM courtesy_bookings "
            "WHERE status = 'returned'",
        ),
        "distance_km": store.fetch_count(
            conn,
            "SELECT COALESCE(SUM(odometer_in_km - odometer_out_km), 0) "
            "FROM courtesy_bookings WHERE status = 'returned'",
        ),
    }
