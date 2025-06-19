"""Kennel overdue list and report, split from kennels for size."""

from __future__ import annotations

import sqlite3
from datetime import date

from moorwise import store, validate

RUN_SPECIES = ("dog", "cat", "mixed")
RUN_STATUSES = ("available", "maintenance", "closed")
BOOKING_STATUSES = ("booked", "checked_in", "checked_out", "cancelled")
DEPOSIT_STATUSES = ("held", "returned", "forfeited")
CARE_KINDS = ("feeding", "walk", "medication", "vet")

_BOOKING_SELECT = (
    "SELECT b.*, r.code AS run_code, c.name AS customer_name "
    "FROM kennel_bookings b "
    "JOIN kennel_runs r ON r.id = b.run_id "
    "JOIN customers c ON c.id = b.customer_id "
)


def _decorate(booking: dict[str, object]) -> dict[str, object]:
    start = validate.parse_date(str(booking["starts_on"]), "starts_on")
    end = validate.parse_date(str(booking["ends_on"]), "ends_on")
    nights = (end - start).days
    walks = store.as_int(booking["walks_per_day"]) * nights
    booking["nights"] = nights
    booking["walks"] = walks
    booking["boarding_cents"] = nights * store.as_int(booking["nightly_cents"])
    booking["walks_cents"] = walks * store.as_int(booking["walk_cents"])
    booking["total_cents"] = store.as_int(booking["boarding_cents"]) + store.as_int(
        booking["walks_cents"]
    )
    return booking


def overdue_bookings(
    conn: sqlite3.Connection, today: date, *, limit: int = 500
) -> list[dict[str, object]]:
    """Checked-in pets whose checkout date has passed (due today is not overdue)."""
    store.require_list_options(limit)
    rows = store.fetch_all(
        conn,
        _BOOKING_SELECT + "WHERE b.status = 'checked_in' AND b.ends_on < ? "
        "ORDER BY b.ends_on, b.id LIMIT ?",
        (today.isoformat(), limit),
    )
    return [_decorate(row) for row in rows]


def kennels_report(conn: sqlite3.Connection, today: date) -> dict[str, object]:
    """Runs, residence today, deposits, care events and revenue."""
    runs = store.fetch_count(conn, "SELECT COUNT(*) FROM kennel_runs")
    available = store.fetch_count(
        conn, "SELECT COUNT(*) FROM kennel_runs WHERE status = 'available'"
    )
    in_residence = store.fetch_count(
        conn,
        "SELECT COUNT(*) FROM kennel_bookings WHERE status = 'checked_in' "
        "AND starts_on <= ? AND ? < ends_on",
        (today.isoformat(), today.isoformat()),
    )
    deposits = {
        status: store.fetch_count(
            conn,
            "SELECT COALESCE(SUM(deposit_cents), 0) FROM kennel_bookings "
            "WHERE deposit_status = ?",
            (status,),
        )
        for status in DEPOSIT_STATUSES
    }
    totals = store.fetch_all(
        conn,
        "SELECT CAST(COALESCE(SUM((julianday(ends_on) - julianday(starts_on)) "
        "* nightly_cents + walks_per_day "
        "* (julianday(ends_on) - julianday(starts_on)) * walk_cents), 0) AS INTEGER) "
        "AS pipeline "
        "FROM kennel_bookings WHERE status != 'cancelled'",
    )[0]
    invoiced = store.fetch_count(
        conn,
        "SELECT COALESCE(SUM(l.quantity * l.unit_cents), 0) FROM invoice_lines l "
        "JOIN kennel_bookings b ON b.invoiced_invoice_id = l.invoice_id",
    )
    return {
        "as_of": today.isoformat(),
        "runs": runs,
        "runs_by_species": store.grouped_counts(
            conn, "SELECT species, COUNT(*) FROM kennel_runs GROUP BY species", RUN_SPECIES
        ),
        "runs_by_status": store.grouped_counts(
            conn, "SELECT status, COUNT(*) FROM kennel_runs GROUP BY status", RUN_STATUSES
        ),
        "bookings_by_status": store.grouped_counts(
            conn,
            "SELECT status, COUNT(*) FROM kennel_bookings GROUP BY status",
            BOOKING_STATUSES,
        ),
        "pets_in_residence": in_residence,
        "occupancy_basis_points": (in_residence * 10000 // available) if available else None,
        "overdue": len(overdue_bookings(conn, today)),
        "deposits_held_cents": deposits["held"],
        "deposits_returned_cents": deposits["returned"],
        "deposits_forfeited_cents": deposits["forfeited"],
        "care_logs_by_kind": store.grouped_counts(
            conn, "SELECT kind, COUNT(*) FROM kennel_care_logs GROUP BY kind", CARE_KINDS
        ),
        "pipeline_cents": int(store.as_int(totals["pipeline"])),
        "invoiced_cents": invoiced,
    }
