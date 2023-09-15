"""Seasonal berth tariffs: date-ranged multipliers on the nightly rate.

A rate covers the half-open range ``[starts_on, ends_on)`` — the night of
``ends_on`` is already back to whatever follows — and rates never overlap,
so every night has at most one multiplier. Nights outside every rate are
charged at the standard multiplier (10000 basis points = 1.0x). Money is
integer USD cents and each night is floored to whole cents on its own, so
a quote is exact integer arithmetic with no floats anywhere.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta

from moorwise.errors import ConflictError, ValidationError
from moorwise.store import (
    as_int,
    audit,
    fetch_one,
    rows_to_dicts,
    utc_now,
    write_transaction,
)
from moorwise.validate import parse_date, require_interval, require_positive, require_text

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS seasonal_rates (
    id INTEGER PRIMARY KEY,
    name TEXT UNIQUE NOT NULL,
    starts_on TEXT NOT NULL,
    ends_on TEXT NOT NULL,
    multiplier_basis_points INTEGER NOT NULL
        CHECK (multiplier_basis_points BETWEEN 1 AND 50000),
    created_at TEXT NOT NULL,
    CHECK (ends_on > starts_on)
);
"""

STANDARD_BASIS_POINTS = 10000
MIN_MULTIPLIER_BASIS_POINTS = 1
MAX_MULTIPLIER_BASIS_POINTS = 50000
STANDARD_NAME = "standard"


def _require_multiplier(value: int) -> int:
    if isinstance(value, bool) or not (
        MIN_MULTIPLIER_BASIS_POINTS <= value <= MAX_MULTIPLIER_BASIS_POINTS
    ):
        raise ValidationError(
            "invalid_multiplier",
            "multiplier_basis_points must be between "
            f"{MIN_MULTIPLIER_BASIS_POINTS} and {MAX_MULTIPLIER_BASIS_POINTS} "
            f"(10000 = 1.0x), got {value!r}",
        )
    return value


def _require_nightly_cents(value: int) -> int:
    if isinstance(value, bool) or value < 0:
        raise ValidationError("negative_value", "nightly_cents must be a non-negative integer")
    return value


def _require_day(value: date, field: str) -> date:
    # datetime is a date subclass; accepting one would smuggle a time of
    # day into what is a whole-night calculation.
    if isinstance(value, datetime) or not isinstance(value, date):
        raise ValidationError("invalid_date", f"{field} must be a date, got {type(value).__name__}")
    return value


def create_rate(
    conn: sqlite3.Connection,
    actor: str,
    *,
    name: str,
    starts_on: str,
    ends_on: str,
    multiplier_basis_points: int,
) -> dict[str, object]:
    name = require_text(name, "name", max_length=80)
    start = parse_date(starts_on, "starts_on")
    end = parse_date(ends_on, "ends_on")
    require_interval(start, end, start_field="starts_on")
    _require_multiplier(multiplier_basis_points)
    with write_transaction(conn):
        duplicate = conn.execute("SELECT id FROM seasonal_rates WHERE name = ?", (name,)).fetchone()
        if duplicate:
            raise ConflictError(
                "duplicate_seasonal_rate_name", f"seasonal rate {name} already exists"
            )
        # Half-open overlap: ranges that merely touch at a boundary date
        # share no night and are both allowed.
        clash = conn.execute(
            "SELECT name FROM seasonal_rates WHERE starts_on < ? AND ? < ends_on "
            "ORDER BY starts_on LIMIT 1",
            (end.isoformat(), start.isoformat()),
        ).fetchone()
        if clash:
            raise ConflictError(
                "seasonal_rate_overlap",
                f"seasonal rate {name} overlaps existing rate {clash[0]}",
            )
        cur = conn.execute(
            "INSERT INTO seasonal_rates (name, starts_on, ends_on, "
            "multiplier_basis_points, created_at) VALUES (?, ?, ?, ?, ?)",
            (
                name,
                start.isoformat(),
                end.isoformat(),
                multiplier_basis_points,
                utc_now(),
            ),
        )
        rate_id = int(cur.lastrowid or 0)
        audit(
            conn,
            actor,
            "create",
            "seasonal_rate",
            rate_id,
            f"{name} {start.isoformat()}..{end.isoformat()} " f"x{multiplier_basis_points}bp",
        )
    return fetch_one(conn, "SELECT * FROM seasonal_rates WHERE id = ?", rate_id, "seasonal_rate")


def list_rates(conn: sqlite3.Connection, *, limit: int = 500) -> list[dict[str, object]]:
    require_positive(limit, "limit")
    rows = conn.execute(
        "SELECT * FROM seasonal_rates ORDER BY starts_on, id LIMIT ?", (limit,)
    ).fetchall()
    return rows_to_dicts(rows)


def delete_rate(conn: sqlite3.Connection, actor: str, rate_id: int) -> dict[str, object]:
    require_positive(rate_id, "rate_id")
    with write_transaction(conn):
        rate = fetch_one(
            conn, "SELECT * FROM seasonal_rates WHERE id = ?", rate_id, "seasonal_rate"
        )
        conn.execute("DELETE FROM seasonal_rates WHERE id = ?", (rate_id,))
        audit(conn, actor, "delete", "seasonal_rate", rate_id, str(rate["name"]))
    return rate


def rate_for_night(conn: sqlite3.Connection, night: date) -> int:
    """Multiplier in basis points for one night; standard rate if none."""
    _require_day(night, "night")
    row = conn.execute(
        "SELECT multiplier_basis_points FROM seasonal_rates "
        "WHERE starts_on <= ? AND ? < ends_on",
        (night.isoformat(), night.isoformat()),
    ).fetchone()
    if row is None:
        return STANDARD_BASIS_POINTS
    return as_int(row[0])


def _discount_percent(nights: int) -> int:
    # Same length-of-stay tiers as pricing.quote_stay, applied here to the
    # seasonal gross rather than a flat subtotal.
    if nights >= 30:
        return 20
    if nights >= 14:
        return 10
    if nights >= 7:
        return 5
    return 0


def seasonal_quote(
    conn: sqlite3.Connection,
    *,
    nightly_cents: int,
    start: date,
    end: date,
) -> dict[str, object]:
    """Quote ``[start, end)`` night by night at the seasonal multipliers.

    Each night costs ``nightly_cents * multiplier // 10000`` floored on its
    own; the length-of-stay discount is then taken off the seasonal gross
    and floored once. ``base_cents`` is what the stay would cost with no
    seasonal rates at all, before discount.
    """
    _require_nightly_cents(nightly_cents)
    _require_day(start, "start")
    _require_day(end, "end")
    require_interval(start, end)
    nights = (end - start).days
    rates = conn.execute(
        "SELECT name, starts_on, ends_on, multiplier_basis_points "
        "FROM seasonal_rates WHERE starts_on < ? AND ? < ends_on "
        "ORDER BY starts_on",
        (end.isoformat(), start.isoformat()),
    ).fetchall()
    # Rates never overlap, so a single pass with a moving pointer prices
    # every night; the breakdown keeps chronological first-appearance order.
    breakdown: dict[str, list[int]] = {}
    gross_cents = 0
    rate_index = 0
    for offset in range(nights):
        night = start + timedelta(days=offset)
        while rate_index < len(rates) and str(rates[rate_index][2]) <= night.isoformat():
            rate_index += 1
        name = STANDARD_NAME
        multiplier = STANDARD_BASIS_POINTS
        if rate_index < len(rates) and str(rates[rate_index][1]) <= night.isoformat():
            name = str(rates[rate_index][0])
            multiplier = as_int(rates[rate_index][3])
        cents = nightly_cents * multiplier // STANDARD_BASIS_POINTS
        gross_cents += cents
        entry = breakdown.setdefault(name, [0, 0])
        entry[0] += 1
        entry[1] += cents
    discount_cents = gross_cents * _discount_percent(nights) // 100
    return {
        "nights": nights,
        "nightly_cents": nightly_cents,
        "base_cents": nightly_cents * nights,
        "gross_cents": gross_cents,
        "discount_cents": discount_cents,
        "total_cents": gross_cents - discount_cents,
        "breakdown": [
            {"name": name, "nights": entry[0], "cents": entry[1]}
            for name, entry in breakdown.items()
        ],
    }
