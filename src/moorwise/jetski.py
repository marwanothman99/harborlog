"""Jet ski hire: powered craft let out by the hour, fuel included.

A ski is ``available``, ``hired``, ``maintenance``, or ``retired``;
``hired`` is never set by hand, returning a hire makes it available
again, and a ``lost`` hire retires it. Manual status changes and
refuelling are refused while a ski is out.

Fuel is a whole percent of the tank. A ski only goes out at least
half full (``MIN_FUEL_PERCENT_TO_HIRE``), snapshotted as
``fuel_out_percent``; the return gauge reading becomes its new level.
The charge is started hours (one-hour minimum) times the hourly
rate plus ``FUEL_CENTS_PER_PERCENT`` per percent point burned.
Returning fuller earns no credit. A lost hire carries no charge.
A hire still out after four hours is overdue; exactly four is not.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone

from moorwise import store, validate
from moorwise.crew import parse_datetime
from moorwise.errors import ConflictError, StateError, ValidationError
from moorwise.registry import get_customer

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS jetskis (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    fuel_percent INTEGER NOT NULL DEFAULT 100
        CHECK (fuel_percent BETWEEN 0 AND 100),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'hired', 'maintenance', 'retired')),
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS jetski_hires (
    id INTEGER PRIMARY KEY,
    jetski_id INTEGER NOT NULL REFERENCES jetskis(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    hired_at TEXT NOT NULL,
    returned_at TEXT,
    fuel_out_percent INTEGER NOT NULL
        CHECK (fuel_out_percent BETWEEN 0 AND 100),
    fuel_in_percent INTEGER
        CHECK (fuel_in_percent IS NULL OR fuel_in_percent BETWEEN 0 AND 100),
    status TEXT NOT NULL DEFAULT 'out'
        CHECK (status IN ('out', 'returned', 'lost')),
    charge_cents INTEGER CHECK (charge_cents IS NULL OR charge_cents >= 0),
    created_at TEXT NOT NULL,
    CHECK ((status = 'returned') = (returned_at IS NOT NULL)),
    CHECK ((status = 'returned') = (fuel_in_percent IS NOT NULL)),
    CHECK ((status = 'returned') = (charge_cents IS NOT NULL)),
    CHECK (returned_at IS NULL OR returned_at >= hired_at)
);
CREATE UNIQUE INDEX IF NOT EXISTS jetski_hires_one_out_per_jetski
    ON jetski_hires (jetski_id) WHERE status = 'out';
CREATE INDEX IF NOT EXISTS jetski_hires_status_hired
    ON jetski_hires (status, hired_at);
CREATE INDEX IF NOT EXISTS jetski_hires_customer_status
    ON jetski_hires (customer_id, status, hired_at);
CREATE INDEX IF NOT EXISTS jetskis_status_fuel
    ON jetskis (status, fuel_percent);
"""

JETSKI_STATUSES = ("available", "hired", "maintenance", "retired")
# hired is reached only through a hire, never set by hand.
MANUAL_JETSKI_STATUSES = ("available", "maintenance", "retired")
HIRE_STATUSES = ("out", "returned", "lost")
MIN_FUEL_PERCENT_TO_HIRE = 50
FUEL_CENTS_PER_PERCENT = 40
OVERDUE_AFTER = timedelta(hours=4)
_DATETIME_FORMAT = "%Y-%m-%dT%H:%M"


def _stamp(moment: datetime) -> str:
    return moment.strftime(_DATETIME_FORMAT)


def _now(now: datetime | None) -> datetime:
    moment = now if now is not None else datetime.now(timezone.utc).replace(tzinfo=None)
    return moment.replace(second=0, microsecond=0)


def _moment(value: str, field: str) -> datetime:
    return parse_datetime(value, field) if value else _now(None)


def _require_fuel_percent(value: int, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 100:
        raise ValidationError(
            "invalid_fuel_percent",
            f"{field} must be a whole percent between 0 and 100",
        )
    return value


def billed_hours(minutes: int) -> int:
    """Started hours in a hire, with a one-hour minimum."""
    if isinstance(minutes, bool) or minutes < 0:
        raise ValidationError("invalid_minutes", "minutes must be a non-negative integer")
    return max(1, -(-minutes // 60))


def fuel_charge_cents(fuel_out_percent: int, fuel_in_percent: int) -> int:
    """Fuel burned between hand-over and return, at the fixed rate."""
    _require_fuel_percent(fuel_out_percent, "fuel_out_percent")
    _require_fuel_percent(fuel_in_percent, "fuel_in_percent")
    return FUEL_CENTS_PER_PERCENT * max(0, fuel_out_percent - fuel_in_percent)


def quote_charge(
    hourly_cents: int,
    minutes: int,
    fuel_out_percent: int,
    fuel_in_percent: int,
) -> int:
    """What a hire of ``minutes`` burning that much fuel would be billed."""
    validate.require_non_negative(hourly_cents, "hourly_cents")
    return billed_hours(minutes) * hourly_cents + fuel_charge_cents(
        fuel_out_percent, fuel_in_percent
    )


def create_jetski(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    hourly_cents: int,
    fuel_percent: int = 100,
) -> dict[str, object]:
    clean_code = validate.require_code(code, "code")
    validate.require_non_negative(hourly_cents, "hourly_cents")
    _require_fuel_percent(fuel_percent, "fuel_percent")
    with store.write_transaction(conn):
        # store.require_unique's allowlist does not cover this table yet.
        clash = store.fetch_first(conn, "SELECT id FROM jetskis WHERE code = ?", (clean_code,))
        if clash is not None:
            raise ConflictError(
                "duplicate_jetski_code",
                f"code {clean_code} already exists in jetskis",
            )
        jetski_id = store.insert_row(
            conn,
            "INSERT INTO jetskis (code, hourly_cents, fuel_percent, status, created_at) "
            "VALUES (?, ?, ?, 'available', ?)",
            (clean_code, hourly_cents, fuel_percent, store.utc_now()),
        )
        store.audit(
            conn,
            actor,
            "create",
            "jetski",
            jetski_id,
            f"{clean_code} {hourly_cents} cents/hour, fuel {fuel_percent}%",
        )
    return get_jetski(conn, jetski_id)


def get_jetski(conn: sqlite3.Connection, jetski_id: int) -> dict[str, object]:
    return store.fetch_by_id(
        conn, "SELECT * FROM jetskis WHERE id = ?", jetski_id, "jetski_id", "jetski"
    )


def list_jetskis(
    conn: sqlite3.Connection,
    *,
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", JETSKI_STATUSES))
    return store.fetch_all(
        conn,
        "SELECT * FROM jetskis WHERE (? = '' OR status = ?) ORDER BY code LIMIT ?",
        (status, status, limit),
    )


def set_jetski_status(
    conn: sqlite3.Connection,
    actor: str,
    jetski_id: int,
    status: str,
) -> dict[str, object]:
    """Move a ski in/out of service by hand; refused while it is out."""
    validate.require_choice(status, "status", MANUAL_JETSKI_STATUSES)
    with store.write_transaction(conn):
        jetski = get_jetski(conn, jetski_id)
        if jetski["status"] == "hired":
            raise StateError(
                "jetski_hired",
                f"jetski {jetski['code']} is out with a customer; " "return or lose the hire first",
            )
        # store.set_status's allowlist does not cover this table yet.
        conn.execute("UPDATE jetskis SET status = ? WHERE id = ?", (status, jetski_id))
        store.audit(conn, actor, "status", "jetski", jetski_id, status)
    return get_jetski(conn, jetski_id)


def refuel_jetski(
    conn: sqlite3.Connection,
    actor: str,
    jetski_id: int,
    fuel_percent: int,
) -> dict[str, object]:
    """Record the tank level after refuelling; only ever raises it,
    and never while out, since the return gauge settles the fuel bill."""
    _require_fuel_percent(fuel_percent, "fuel_percent")
    with store.write_transaction(conn):
        jetski = get_jetski(conn, jetski_id)
        if jetski["status"] == "hired":
            raise StateError(
                "jetski_hired",
                f"jetski {jetski['code']} is out with a customer; "
                "it cannot be refuelled until it comes back",
            )
        current = store.as_int(jetski["fuel_percent"])
        if fuel_percent < current:
            raise ValidationError(
                "fuel_level_decrease",
                f"refuelling cannot lower the level from {current}% to {fuel_percent}%",
            )
        conn.execute(
            "UPDATE jetskis SET fuel_percent = ? WHERE id = ?",
            (fuel_percent, jetski_id),
        )
        store.audit(
            conn,
            actor,
            "refuel",
            "jetski",
            jetski_id,
            f"fuel {current}% -> {fuel_percent}%",
        )
    return get_jetski(conn, jetski_id)


def hire_jetski(
    conn: sqlite3.Connection,
    actor: str,
    *,
    jetski_id: int,
    customer_id: int,
    hired_at: str = "",
) -> dict[str, object]:
    """Hire an available, at-least-half-full ski to an active customer.

    ``hired_at`` defaults to the current UTC minute; the fuel snapshot
    and the move to ``hired`` happen in the same transaction.
    """
    start = _moment(hired_at, "hired_at")
    with store.write_transaction(conn):
        jetski = get_jetski(conn, jetski_id)
        customer = get_customer(conn, customer_id)
        store.require_state(customer, "active", "customer_not_active", "customer", customer_id)
        store.require_state(jetski, "available", "jetski_not_available", "jetski", jetski["code"])
        fuel_out = store.as_int(jetski["fuel_percent"])
        if fuel_out < MIN_FUEL_PERCENT_TO_HIRE:
            raise StateError(
                "jetski_fuel_too_low",
                f"jetski {jetski['code']} has {fuel_out}% fuel; "
                f"at least {MIN_FUEL_PERCENT_TO_HIRE}% is required to hire",
            )
        hire_id = store.insert_row(
            conn,
            "INSERT INTO jetski_hires (jetski_id, customer_id, hired_at, "
            "returned_at, fuel_out_percent, fuel_in_percent, status, "
            "charge_cents, created_at) "
            "VALUES (?, ?, ?, NULL, ?, NULL, 'out', NULL, ?)",
            (jetski_id, customer_id, _stamp(start), fuel_out, store.utc_now()),
        )
        conn.execute("UPDATE jetskis SET status = 'hired' WHERE id = ?", (jetski_id,))
        store.audit(
            conn,
            actor,
            "hire",
            "jetski_hire",
            hire_id,
            f"jetski {jetski['code']} to customer {customer_id} at {_stamp(start)}, "
            f"fuel {fuel_out}%",
        )
    return get_hire(conn, hire_id)


_HIRE_SELECT = (
    "SELECT h.*, j.code AS jetski_code, j.hourly_cents AS jetski_hourly_cents, "
    "c.name AS customer_name "
    "FROM jetski_hires h "
    "JOIN jetskis j ON j.id = h.jetski_id "
    "JOIN customers c ON c.id = h.customer_id "
)


def _with_duration(hire: dict[str, object]) -> dict[str, object]:
    returned_at = hire["returned_at"]
    if returned_at is None:
        hire["duration_minutes"] = None
        hire["billed_hours"] = None
        hire["fuel_used_percent"] = None
        hire["fuel_charge_cents"] = None
    else:
        start = parse_datetime(str(hire["hired_at"]), "hired_at")
        end = parse_datetime(str(returned_at), "returned_at")
        minutes = int((end - start).total_seconds()) // 60
        fuel_out = store.as_int(hire["fuel_out_percent"])
        fuel_in = store.as_int(hire["fuel_in_percent"])
        hire["duration_minutes"] = minutes
        hire["billed_hours"] = billed_hours(minutes)
        hire["fuel_used_percent"] = max(0, fuel_out - fuel_in)
        hire["fuel_charge_cents"] = fuel_charge_cents(fuel_out, fuel_in)
    return hire


def get_hire(conn: sqlite3.Connection, hire_id: int) -> dict[str, object]:
    return _with_duration(
        store.fetch_by_id(
            conn,
            _HIRE_SELECT + "WHERE h.id = ?",
            hire_id,
            "hire_id",
            "jetski_hire",
        )
    )


def list_hires(
    conn: sqlite3.Connection,
    *,
    jetski_id: int = 0,
    customer_id: int = 0,
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", HIRE_STATUSES))
    rows = store.fetch_all(
        conn,
        _HIRE_SELECT + "WHERE (? = 0 OR h.jetski_id = ?) "
        "AND (? = 0 OR h.customer_id = ?) AND (? = '' OR h.status = ?) "
        "ORDER BY h.hired_at, h.id LIMIT ?",
        (jetski_id, jetski_id, customer_id, customer_id, status, status, limit),
    )
    return [_with_duration(row) for row in rows]


def return_jetski(
    conn: sqlite3.Connection,
    actor: str,
    hire_id: int,
    *,
    fuel_in_percent: int,
    returned_at: str = "",
) -> dict[str, object]:
    """Take a ski back, fix its charge, and return it to the pontoon.

    ``returned_at`` defaults to now and may not predate the hire; the
    gauge reading becomes the ski's fuel level, fuller or emptier.
    """
    _require_fuel_percent(fuel_in_percent, "fuel_in_percent")
    end = _moment(returned_at, "returned_at")
    with store.write_transaction(conn):
        current = get_hire(conn, hire_id)
        store.require_state(
            current,
            "out",
            "invalid_hire_transition",
            "jetski_hire",
            hire_id,
            "returned",
        )
        start = parse_datetime(str(current["hired_at"]), "hired_at")
        if end < start:
            raise ValidationError(
                "returned_before_hired",
                f"returned_at {_stamp(end)} is before hired_at {_stamp(start)}",
            )
        minutes = int((end - start).total_seconds()) // 60
        hours = billed_hours(minutes)
        fuel_out = store.as_int(current["fuel_out_percent"])
        fuel_cents = fuel_charge_cents(fuel_out, fuel_in_percent)
        charge = hours * store.as_int(current["jetski_hourly_cents"]) + fuel_cents
        conn.execute(
            "UPDATE jetski_hires SET status = 'returned', returned_at = ?, "
            "fuel_in_percent = ?, charge_cents = ? WHERE id = ?",
            (_stamp(end), fuel_in_percent, charge, hire_id),
        )
        conn.execute(
            "UPDATE jetskis SET status = 'available', fuel_percent = ? WHERE id = ?",
            (fuel_in_percent, store.as_int(current["jetski_id"])),
        )
        store.audit(
            conn,
            actor,
            "return",
            "jetski_hire",
            hire_id,
            f"jetski {current['jetski_code']} back at {_stamp(end)}; "
            f"{hours} billed hours, fuel {fuel_out}% -> {fuel_in_percent}%, "
            f"charge {charge} cents",
        )
    return get_hire(conn, hire_id)


def mark_lost(conn: sqlite3.Connection, actor: str, hire_id: int) -> dict[str, object]:
    """Write off a ski that never came back; it is retired, unbilled."""
    with store.write_transaction(conn):
        current = get_hire(conn, hire_id)
        store.require_state(
            current,
            "out",
            "invalid_hire_transition",
            "jetski_hire",
            hire_id,
            "lost",
        )
        conn.execute("UPDATE jetski_hires SET status = 'lost' WHERE id = ?", (hire_id,))
        conn.execute(
            "UPDATE jetskis SET status = 'retired' WHERE id = ?",
            (store.as_int(current["jetski_id"]),),
        )
        store.audit(
            conn,
            actor,
            "lost",
            "jetski_hire",
            hire_id,
            f"jetski {current['jetski_code']} lost; retired from the fleet",
        )
    return get_hire(conn, hire_id)


def overdue_hires(conn: sqlite3.Connection, now: datetime | None = None) -> list[dict[str, object]]:
    """Hires still out strictly more than four hours, oldest first."""
    moment = _now(now)
    rows = store.fetch_all(
        conn,
        _HIRE_SELECT + "WHERE h.status = 'out' AND h.hired_at < ? " "ORDER BY h.hired_at, h.id",
        (_stamp(moment - OVERDUE_AFTER),),
    )
    overdue = []
    for row in rows:
        start = parse_datetime(str(row["hired_at"]), "hired_at")
        minutes_out = int((moment - start).total_seconds()) // 60
        row["minutes_out"] = minutes_out
        row["overdue_by_minutes"] = minutes_out - int(OVERDUE_AFTER.total_seconds()) // 60
        overdue.append(_with_duration(row))
    return overdue


def jetski_report(conn: sqlite3.Connection, now: datetime | None = None) -> dict[str, object]:
    """Fleet counts, utilisation, fuel state, overdue hires, and revenue.

    Utilisation is the working fleet (not retired) currently out,
    floored to basis points, ``None`` when that fleet is empty.
    ``low_fuel_available`` counts available skis below the hire
    threshold. Revenue sums returned hires only.
    """
    jetskis_by_status = store.grouped_counts(
        conn,
        "SELECT status, COUNT(*) FROM jetskis GROUP BY status",
        JETSKI_STATUSES,
    )
    hires_by_status = store.grouped_counts(
        conn,
        "SELECT status, COUNT(*) FROM jetski_hires GROUP BY status",
        HIRE_STATUSES,
    )
    working_fleet = sum(count for status, count in jetskis_by_status.items() if status != "retired")
    hired = jetskis_by_status["hired"]
    low_fuel_available = store.fetch_count(
        conn,
        "SELECT COUNT(*) FROM jetskis WHERE status = 'available' AND fuel_percent < ?",
        (MIN_FUEL_PERCENT_TO_HIRE,),
    )
    revenue = store.fetch_count(
        conn,
        "SELECT COALESCE(SUM(charge_cents), 0) FROM jetski_hires WHERE status = 'returned'",
    )
    fuel_used = store.fetch_count(
        conn,
        "SELECT COALESCE(SUM(MAX(0, fuel_out_percent - fuel_in_percent)), 0) "
        "FROM jetski_hires WHERE status = 'returned'",
    )
    return {
        "jetskis_by_status": jetskis_by_status,
        "hires_by_status": hires_by_status,
        "total_jetskis": sum(jetskis_by_status.values()),
        "working_fleet": working_fleet,
        "jetskis_hired": hired,
        "utilisation_basis_points": (hired * 10000 // working_fleet if working_fleet else None),
        "low_fuel_available": low_fuel_available,
        "overdue_hires": len(overdue_hires(conn, now)),
        "fuel_used_percent": fuel_used,
        "fuel_revenue_cents": fuel_used * FUEL_CENTS_PER_PERCENT,
        "revenue_cents": revenue,
    }
