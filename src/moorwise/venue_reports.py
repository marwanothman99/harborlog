"""Aggregate figures for venue family reports.

Every venue report head is the same handful of aggregates over the
family's two tables: how many venues, grouped by kind or another
choice column, inventory totals, and live booking totals grouped
or summed by the family's own fields. Cancelled bookings never
happened, so booking aggregates exclude them throughout. Column
names are interpolated into SQL, so they are restricted to the
closed ``REPORT_COLUMNS`` allowlist in ``venue_tables`` rather
than trusted from callers. The bound facade in ``venue_bookings``
carries the spec; these are the unbound mechanics.
"""

from __future__ import annotations

import sqlite3

from moorwise import store
from moorwise.errors import ValidationError
from moorwise.venue_common import VenueSpec
from moorwise.venue_tables import REPORT_COLUMNS


def _report_column(column: str) -> str:
    if column not in REPORT_COLUMNS:
        raise ValidationError("unknown_table", f"no venue writer for {column}")
    return column


def venue_count(conn: sqlite3.Connection, spec: VenueSpec) -> int:
    """How many venues the family has, whatever their status."""
    query = f"SELECT COUNT(*) FROM {spec.venue_table}"  # noqa: S608
    return store.fetch_count(conn, query)


def venues_flagged(conn: sqlite3.Connection, spec: VenueSpec, column: str) -> int:
    """Venues whose boolean ``column`` is set (floodlit, heated)."""
    query = (
        f"SELECT COUNT(*) FROM {spec.venue_table} "  # noqa: S608
        f"WHERE {_report_column(column)} = 1"
    )
    return store.fetch_count(conn, query)


def venue_sum(conn: sqlite3.Connection, spec: VenueSpec, column: str) -> int:
    """One inventory total across the family's venues."""
    query = (
        f"SELECT COALESCE(SUM({_report_column(column)}), 0) "  # noqa: S608
        f"FROM {spec.venue_table}"
    )
    return store.fetch_count(conn, query)


def venues_by(
    conn: sqlite3.Connection, spec: VenueSpec, column: str, choices: tuple[str, ...]
) -> dict[str, int]:
    """Venue counts grouped by ``column``, zero-filled by choice."""
    query = (
        f"SELECT {_report_column(column)}, COUNT(*) "  # noqa: S608
        f"FROM {spec.venue_table} GROUP BY {column}"
    )
    return store.grouped_counts(conn, query, choices)


def bookings_by(
    conn: sqlite3.Connection, spec: VenueSpec, column: str, choices: tuple[str, ...]
) -> dict[str, int]:
    """Live booking counts grouped by ``column``, zero-filled."""
    query = (
        f"SELECT {_report_column(column)}, COUNT(*) "  # noqa: S608
        f"FROM {spec.booking_table} "
        f"WHERE status != 'cancelled' GROUP BY {column}"
    )
    return store.grouped_counts(conn, query, choices)


def _sums(
    conn: sqlite3.Connection, table: str, items: tuple[tuple[str, str], ...], where: str
) -> dict[str, int]:
    columns = [_report_column(column) for _key, column in items]
    select = ", ".join(f"COALESCE(SUM({column}), 0) AS {column}" for column in columns)
    row = store.fetch_all(conn, f"SELECT {select} FROM {table}{where}")[0]  # noqa: S608
    return {key: store.as_int(row[column]) for key, column in items}


def venue_sums(
    conn: sqlite3.Connection, spec: VenueSpec, items: tuple[tuple[str, str], ...]
) -> dict[str, int]:
    """Inventory totals keyed for the report head.

    Each item is ``(report key, venue column)``; the key may
    rename the column (``heated_studios`` for ``heated``).
    """
    return _sums(conn, spec.venue_table, items, "")


def booking_sums(
    conn: sqlite3.Connection, spec: VenueSpec, items: tuple[tuple[str, str], ...]
) -> dict[str, int]:
    """Live booking totals keyed for the report head.

    Each item is ``(report key, booking column)`` and cancelled
    bookings are excluded, as in :func:`bookings_by`.
    """
    return _sums(conn, spec.booking_table, items, " WHERE status != 'cancelled'")
