"""Fuel price history: what diesel and petrol cost, from when.

A price row is effective from its ``effective_on`` date until the next
row for the same fuel type supersedes it, so the price on any day is
the latest row effective on or before that day. Days before the first
recorded price have no price at all -- ``price_on`` returns ``None``
rather than guessing backwards from a later row.

One row per fuel type per day: setting a second price for a day that
already has one is refused as a conflict, so history is never silently
rewritten. Prices are integer USD cents per litre, like every other
amount in the system.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

from moorwise import store, validate
from moorwise.errors import ConflictError, ValidationError

FUEL_TYPES = ("diesel", "petrol")

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS fuel_prices (
    id INTEGER PRIMARY KEY,
    fuel_type TEXT NOT NULL CHECK (fuel_type IN ('diesel', 'petrol')),
    price_cents_per_litre INTEGER NOT NULL CHECK (price_cents_per_litre > 0),
    effective_on TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (fuel_type, effective_on)
);
CREATE INDEX IF NOT EXISTS fuel_prices_type_effective
    ON fuel_prices (fuel_type, effective_on);
"""


def _require_fuel_type(fuel_type: str) -> str:
    return validate.require_choice(fuel_type, "fuel_type", FUEL_TYPES)


def _require_day(value: date, field: str) -> date:
    # datetime is a date subclass; a timestamp where a day is meant would
    # silently compare against the wrong boundary.
    if isinstance(value, datetime) or not isinstance(value, date):
        raise ValidationError("invalid_date", f"{field} must be a date")
    return value


def set_price(
    conn: sqlite3.Connection,
    actor: str,
    *,
    fuel_type: str,
    price_cents_per_litre: int,
    effective_on: str,
) -> dict[str, object]:
    """Record a price effective from a day; a same-day duplicate is refused."""
    fuel = _require_fuel_type(fuel_type)
    if isinstance(price_cents_per_litre, bool) or not isinstance(price_cents_per_litre, int):
        raise ValidationError("invalid_integer", "price_cents_per_litre must be an integer")
    price = validate.require_positive(price_cents_per_litre, "price_cents_per_litre")
    effective = validate.parse_date(effective_on, "effective_on").isoformat()
    with store.write_transaction(conn):
        clash = store.fetch_first(
            conn,
            "SELECT id FROM fuel_prices WHERE fuel_type = ? AND effective_on = ?",
            (fuel, effective),
        )
        if clash is not None:
            raise ConflictError(
                "duplicate_fuel_price",
                f"{fuel} already has a price effective {effective}",
            )
        price_id = store.insert_row(
            conn,
            "INSERT INTO fuel_prices (fuel_type, price_cents_per_litre, "
            "effective_on, created_at) VALUES (?, ?, ?, ?)",
            (fuel, price, effective, store.utc_now()),
        )
        store.audit(
            conn,
            actor,
            "set",
            "fuel_price",
            price_id,
            f"{fuel} {price} cents/litre from {effective}",
        )
    return get_price(conn, price_id)


def get_price(conn: sqlite3.Connection, price_id: int) -> dict[str, object]:
    """One price row by id."""
    return store.fetch_by_id(
        conn,
        "SELECT * FROM fuel_prices WHERE id = ?",
        price_id,
        "price_id",
        "fuel_price",
    )


def price_on(conn: sqlite3.Connection, fuel_type: str, on: date) -> dict[str, object] | None:
    """The price in force on a day, or None before the first recorded price."""
    fuel = _require_fuel_type(fuel_type)
    day = _require_day(on, "on").isoformat()
    row = store.fetch_first(
        conn,
        "SELECT * FROM fuel_prices WHERE fuel_type = ? AND effective_on <= ? "
        "ORDER BY effective_on DESC LIMIT 1",
        (fuel, day),
    )
    return store.row_dict(row)


def list_prices(
    conn: sqlite3.Connection,
    *,
    fuel_type: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    """Price history oldest first, optionally for one fuel type."""
    store.require_list_options(limit, (fuel_type, "fuel_type", FUEL_TYPES))
    return store.fetch_all(
        conn,
        "SELECT * FROM fuel_prices WHERE (? = '' OR fuel_type = ?) "
        "ORDER BY fuel_type, effective_on LIMIT ?",
        (fuel_type, fuel_type, limit),
    )


def _type_report(
    conn: sqlite3.Connection, fuel_type: str, start: str, end: str
) -> dict[str, object]:
    aggregate = store.fetch_first(
        conn,
        "SELECT COUNT(*) AS entries, MIN(price_cents_per_litre) AS lowest, "
        "MAX(price_cents_per_litre) AS highest, "
        "SUM(price_cents_per_litre) AS total FROM fuel_prices "
        "WHERE fuel_type = ? AND (? = '' OR effective_on >= ?) "
        "AND (? = '' OR effective_on <= ?)",
        (fuel_type, start, start, end, end),
    )
    entries = store.as_int(aggregate["entries"]) if aggregate is not None else 0
    if entries == 0 or aggregate is None:
        return {
            "fuel_type": fuel_type,
            "entries": 0,
            "first_effective_on": None,
            "first_cents_per_litre": None,
            "last_effective_on": None,
            "last_cents_per_litre": None,
            "min_cents_per_litre": None,
            "max_cents_per_litre": None,
            "average_cents_per_litre": None,
            "change_basis_points": None,
        }
    bounds = store.fetch_all(
        conn,
        "SELECT effective_on, price_cents_per_litre FROM fuel_prices "
        "WHERE fuel_type = ? AND (? = '' OR effective_on >= ?) "
        "AND (? = '' OR effective_on <= ?) ORDER BY effective_on",
        (fuel_type, start, start, end, end),
    )
    first, last = bounds[0], bounds[-1]
    first_price = store.as_int(first["price_cents_per_litre"])
    last_price = store.as_int(last["price_cents_per_litre"])
    total = store.as_int(aggregate["total"])
    return {
        "fuel_type": fuel_type,
        "entries": entries,
        "first_effective_on": first["effective_on"],
        "first_cents_per_litre": first_price,
        "last_effective_on": last["effective_on"],
        "last_cents_per_litre": last_price,
        "min_cents_per_litre": store.as_int(aggregate["lowest"]),
        "max_cents_per_litre": store.as_int(aggregate["highest"]),
        # Mean of the recorded prices, rounded half-up to whole cents once.
        "average_cents_per_litre": (2 * total + entries) // (2 * entries),
        # Floored, so a fall never rounds towards zero and understates itself.
        "change_basis_points": ((last_price - first_price) * 10000) // first_price,
    }


def price_change_report(
    conn: sqlite3.Connection,
    *,
    fuel_type: str = "",
    from_on: date | None = None,
    to_on: date | None = None,
) -> dict[str, object]:
    """Per-fuel price movement over an inclusive effective-date range.

    Both fuel types are reported unless ``fuel_type`` narrows it to one.
    A type with no prices in range reports zero entries and ``None``
    figures rather than a fabricated flat line.
    """
    if fuel_type:
        _require_fuel_type(fuel_type)
    start = _require_day(from_on, "from_on") if from_on is not None else None
    end = _require_day(to_on, "to_on") if to_on is not None else None
    if start is not None and end is not None and end < start:
        raise ValidationError(
            "invalid_interval",
            f"to_on must not be before from_on " f"(got {start.isoformat()} to {end.isoformat()})",
        )
    start_text = start.isoformat() if start is not None else ""
    end_text = end.isoformat() if end is not None else ""
    types = (fuel_type,) if fuel_type else FUEL_TYPES
    return {
        "from_on": start_text or None,
        "to_on": end_text or None,
        "by_fuel_type": {fuel: _type_report(conn, fuel, start_text, end_text) for fuel in types},
    }
