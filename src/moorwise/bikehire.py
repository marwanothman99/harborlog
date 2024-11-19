"""Bike hire: the marina's rental bikes, hired out by the hour.

A bike is ``available``, out on ``hired``, in the workshop
(``maintenance``), or gone from the fleet (``retired``). ``hired`` is
never set by hand: hiring a bike moves it there, returning it puts it
back to ``available``, and marking a hire ``lost`` retires the bike,
since a bike that never came back is no longer part of the fleet.
Manual status changes are therefore refused while a bike is out.

Returning a bike charges whole hours rounded up (ceiling) at the
bike's hourly rate, so 61 minutes bills two hours and exactly 60
minutes bills one; a same-minute return bills nothing. The charge is
fixed on the hire row at return time and never recomputed, so later
rate changes cannot rewrite history. A hire still ``out`` more than
eight hours after it left is overdue; exactly eight hours is not, so
the boundary is strict.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone

from moorwise import store, validate
from moorwise.crew import parse_datetime
from moorwise.errors import ConflictError, StateError, ValidationError
from moorwise.registry import get_customer

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS bikes (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    kind TEXT NOT NULL CHECK (kind IN ('city', 'mountain', 'electric')),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'hired', 'maintenance', 'retired')),
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS bike_hires (
    id INTEGER PRIMARY KEY,
    bike_id INTEGER NOT NULL REFERENCES bikes(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    hired_at TEXT NOT NULL,
    returned_at TEXT,
    status TEXT NOT NULL DEFAULT 'out'
        CHECK (status IN ('out', 'returned', 'lost')),
    charge_cents INTEGER CHECK (charge_cents IS NULL OR charge_cents >= 0),
    created_at TEXT NOT NULL,
    CHECK ((status = 'returned') = (returned_at IS NOT NULL)),
    CHECK ((status = 'returned') = (charge_cents IS NOT NULL)),
    CHECK (returned_at IS NULL OR returned_at >= hired_at)
);
CREATE UNIQUE INDEX IF NOT EXISTS bike_hires_one_out_per_bike
    ON bike_hires (bike_id) WHERE status = 'out';
CREATE INDEX IF NOT EXISTS bike_hires_status_hired
    ON bike_hires (status, hired_at);
CREATE INDEX IF NOT EXISTS bike_hires_customer_status
    ON bike_hires (customer_id, status, hired_at);
CREATE INDEX IF NOT EXISTS bikes_status_kind
    ON bikes (status, kind);
"""

BIKE_KINDS = ("city", "mountain", "electric")
BIKE_STATUSES = ("available", "hired", "maintenance", "retired")
# hired is reached only through a hire, never set by hand.
MANUAL_BIKE_STATUSES = ("available", "maintenance", "retired")
HIRE_STATUSES = ("out", "returned", "lost")
OVERDUE_AFTER = timedelta(hours=8)
_DATETIME_FORMAT = "%Y-%m-%dT%H:%M"


def _stamp(moment: datetime) -> str:
    return moment.strftime(_DATETIME_FORMAT)


def _now(now: datetime | None) -> datetime:
    moment = now if now is not None else datetime.now(timezone.utc).replace(tzinfo=None)
    return moment.replace(second=0, microsecond=0)


def _moment(value: str, field: str) -> datetime:
    return parse_datetime(value, field) if value else _now(None)


def _require_cents(value: int, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValidationError("invalid_integer", f"{field} must be an integer")
    return validate.require_non_negative(value, field)


def create_bike(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    kind: str,
    hourly_cents: int,
) -> dict[str, object]:
    clean_code = validate.require_code(code, "code")
    validate.require_choice(kind, "kind", BIKE_KINDS)
    rate = _require_cents(hourly_cents, "hourly_cents")
    with store.write_transaction(conn):
        # store.require_unique's allowlist does not cover this table yet.
        clash = store.fetch_first(conn, "SELECT id FROM bikes WHERE code = ?", (clean_code,))
        if clash is not None:
            raise ConflictError(
                "duplicate_bike_code",
                f"code {clean_code} already exists in bikes",
            )
        bike_id = store.insert_row(
            conn,
            "INSERT INTO bikes (code, kind, hourly_cents, status, created_at) "
            "VALUES (?, ?, ?, 'available', ?)",
            (clean_code, kind, rate, store.utc_now()),
        )
        store.audit(
            conn,
            actor,
            "create",
            "bike",
            bike_id,
            f"{clean_code} {kind} {rate} cents/hour",
        )
    return get_bike(conn, bike_id)


def get_bike(conn: sqlite3.Connection, bike_id: int) -> dict[str, object]:
    return store.fetch_by_id(conn, "SELECT * FROM bikes WHERE id = ?", bike_id, "bike_id", "bike")


def list_bikes(
    conn: sqlite3.Connection,
    *,
    kind: str = "",
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(
        limit,
        (kind, "kind", BIKE_KINDS),
        (status, "status", BIKE_STATUSES),
    )
    return store.fetch_all(
        conn,
        "SELECT * FROM bikes WHERE (? = '' OR kind = ?) "
        "AND (? = '' OR status = ?) ORDER BY code LIMIT ?",
        (kind, kind, status, status, limit),
    )


def set_bike_status(
    conn: sqlite3.Connection,
    actor: str,
    bike_id: int,
    status: str,
) -> dict[str, object]:
    """Move a bike in/out of service by hand; refused while it is out.

    ``hired`` is not a manual target: only a hire puts a bike there,
    and only returning (or losing) that hire takes it out again.
    """
    validate.require_choice(status, "status", MANUAL_BIKE_STATUSES)
    with store.write_transaction(conn):
        bike = get_bike(conn, bike_id)
        if bike["status"] == "hired":
            raise StateError(
                "bike_hired",
                f"bike {bike['code']} is out on hire; " "return or lose the hire first",
            )
        conn.execute("UPDATE bikes SET status = ? WHERE id = ?", (status, bike_id))
        store.audit(conn, actor, "status", "bike", bike_id, status)
    return get_bike(conn, bike_id)


def hire_bike(
    conn: sqlite3.Connection,
    actor: str,
    *,
    bike_id: int,
    customer_id: int,
    hired_at: str = "",
) -> dict[str, object]:
    """Hire an available bike to an active customer.

    ``hired_at`` defaults to the current UTC minute. The bike moves
    to ``hired`` in the same transaction, so it cannot be hired twice.
    """
    start = _moment(hired_at, "hired_at")
    with store.write_transaction(conn):
        bike = get_bike(conn, bike_id)
        customer = get_customer(conn, customer_id)
        store.require_state(customer, "active", "customer_not_active", "customer", customer_id)
        store.require_state(bike, "available", "bike_not_available", "bike", bike["code"])
        hire_id = store.insert_row(
            conn,
            "INSERT INTO bike_hires (bike_id, customer_id, hired_at, "
            "returned_at, status, charge_cents, created_at) "
            "VALUES (?, ?, ?, NULL, 'out', NULL, ?)",
            (bike_id, customer_id, _stamp(start), store.utc_now()),
        )
        conn.execute("UPDATE bikes SET status = 'hired' WHERE id = ?", (bike_id,))
        store.audit(
            conn,
            actor,
            "hire",
            "bike_hire",
            hire_id,
            f"bike {bike['code']} to customer {customer_id} at {_stamp(start)}",
        )
    return get_hire(conn, hire_id)


_HIRE_SELECT = (
    "SELECT h.*, b.code AS bike_code, b.kind AS bike_kind, "
    "b.hourly_cents AS hourly_cents, c.name AS customer_name "
    "FROM bike_hires h "
    "JOIN bikes b ON b.id = h.bike_id "
    "JOIN customers c ON c.id = h.customer_id "
)


def _with_duration(hire: dict[str, object]) -> dict[str, object]:
    returned_at = hire["returned_at"]
    if returned_at is None:
        hire["duration_minutes"] = None
        hire["billed_hours"] = None
    else:
        start = parse_datetime(str(hire["hired_at"]), "hired_at")
        end = parse_datetime(str(returned_at), "returned_at")
        minutes = int((end - start).total_seconds()) // 60
        hire["duration_minutes"] = minutes
        hire["billed_hours"] = -(-minutes // 60)
    return hire


def get_hire(conn: sqlite3.Connection, hire_id: int) -> dict[str, object]:
    return _with_duration(
        store.fetch_by_id(
            conn,
            _HIRE_SELECT + "WHERE h.id = ?",
            hire_id,
            "hire_id",
            "bike_hire",
        )
    )


def list_hires(
    conn: sqlite3.Connection,
    *,
    bike_id: int = 0,
    customer_id: int = 0,
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", HIRE_STATUSES))
    rows = store.fetch_all(
        conn,
        _HIRE_SELECT + "WHERE (? = 0 OR h.bike_id = ?) "
        "AND (? = 0 OR h.customer_id = ?) AND (? = '' OR h.status = ?) "
        "ORDER BY h.hired_at, h.id LIMIT ?",
        (bike_id, bike_id, customer_id, customer_id, status, status, limit),
    )
    return [_with_duration(row) for row in rows]


def return_bike(
    conn: sqlite3.Connection,
    actor: str,
    hire_id: int,
    *,
    returned_at: str = "",
) -> dict[str, object]:
    """Take a bike back and charge ceiling hours at its hourly rate.

    ``returned_at`` defaults to the current UTC minute and may not
    predate the hire. The charge is fixed on the hire row here; the
    bike returns to ``available`` in the same transaction.
    """
    end = _moment(returned_at, "returned_at")
    with store.write_transaction(conn):
        current = get_hire(conn, hire_id)
        store.require_state(
            current,
            "out",
            "invalid_hire_transition",
            "bike_hire",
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
        billed_hours = -(-minutes // 60)
        charge = billed_hours * store.as_int(current["hourly_cents"])
        conn.execute(
            "UPDATE bike_hires SET status = 'returned', returned_at = ?, "
            "charge_cents = ? WHERE id = ?",
            (_stamp(end), charge, hire_id),
        )
        conn.execute(
            "UPDATE bikes SET status = 'available' WHERE id = ?",
            (store.as_int(current["bike_id"]),),
        )
        store.audit(
            conn,
            actor,
            "return",
            "bike_hire",
            hire_id,
            f"bike {current['bike_code']} back at {_stamp(end)}; "
            f"{billed_hours}h charge {charge} cents",
        )
    return get_hire(conn, hire_id)


def mark_lost(conn: sqlite3.Connection, actor: str, hire_id: int) -> dict[str, object]:
    """Write off a bike that never came back; the bike is retired.

    No charge is recorded: a lost bike is a fleet write-off, not a
    hire that ran forever.
    """
    with store.write_transaction(conn):
        current = get_hire(conn, hire_id)
        store.require_state(
            current,
            "out",
            "invalid_hire_transition",
            "bike_hire",
            hire_id,
            "lost",
        )
        conn.execute("UPDATE bike_hires SET status = 'lost' WHERE id = ?", (hire_id,))
        conn.execute(
            "UPDATE bikes SET status = 'retired' WHERE id = ?",
            (store.as_int(current["bike_id"]),),
        )
        store.audit(
            conn,
            actor,
            "lost",
            "bike_hire",
            hire_id,
            f"bike {current['bike_code']} lost; retired from the fleet",
        )
    return get_hire(conn, hire_id)


def overdue_hires(
    conn: sqlite3.Connection,
    now: datetime | None = None,
) -> list[dict[str, object]]:
    """Hires still out more than eight hours after they left.

    Exactly eight hours out is not overdue yet. Oldest hire first,
    each row carrying how long it has been out and by how much it is
    past the limit, in whole minutes.
    """
    moment = _now(now)
    rows = store.fetch_all(
        conn,
        _HIRE_SELECT + "WHERE h.status = 'out' AND h.hired_at < ? " "ORDER BY h.hired_at, h.id",
        (_stamp(moment - OVERDUE_AFTER),),
    )
    overdue: list[dict[str, object]] = []
    for row in rows:
        start = parse_datetime(str(row["hired_at"]), "hired_at")
        minutes_out = int((moment - start).total_seconds()) // 60
        row["minutes_out"] = minutes_out
        row["overdue_by_minutes"] = minutes_out - int(OVERDUE_AFTER.total_seconds()) // 60
        overdue.append(_with_duration(row))
    return overdue


def bikehire_report(conn: sqlite3.Connection, now: datetime | None = None) -> dict[str, object]:
    """Fleet counts, utilisation, overdue hires, and hire revenue.

    Utilisation is the share of the working fleet (every bike not
    retired, including ones in maintenance) currently out, floored to
    basis points; it is ``None`` when the working fleet is empty rather
    than a fabricated rate. Revenue sums the charges fixed on returned
    hires only; bikes still out and lost bikes contribute nothing.
    """
    moment = _now(now)
    bikes_by_status = store.grouped_counts(
        conn,
        "SELECT status, COUNT(*) FROM bikes GROUP BY status",
        BIKE_STATUSES,
    )
    bikes_by_kind = store.grouped_counts(
        conn,
        "SELECT kind, COUNT(*) FROM bikes GROUP BY kind",
        BIKE_KINDS,
    )
    hires_by_status = store.grouped_counts(
        conn,
        "SELECT status, COUNT(*) FROM bike_hires GROUP BY status",
        HIRE_STATUSES,
    )
    revenue = store.fetch_count(
        conn,
        "SELECT COALESCE(SUM(charge_cents), 0) FROM bike_hires " "WHERE status = 'returned'",
    )
    revenue_by_kind = {
        kind: store.fetch_count(
            conn,
            "SELECT COALESCE(SUM(h.charge_cents), 0) FROM bike_hires h "
            "JOIN bikes b ON b.id = h.bike_id "
            "WHERE h.status = 'returned' AND b.kind = ?",
            (kind,),
        )
        for kind in BIKE_KINDS
    }
    working_fleet = sum(count for status, count in bikes_by_status.items() if status != "retired")
    hired = bikes_by_status["hired"]
    return {
        "as_of": _stamp(moment),
        "bikes_by_status": bikes_by_status,
        "bikes_by_kind": bikes_by_kind,
        "hires_by_status": hires_by_status,
        "total_bikes": sum(bikes_by_status.values()),
        "working_fleet": working_fleet,
        "bikes_hired": hired,
        "utilisation_basis_points": (hired * 10000 // working_fleet if working_fleet else None),
        "overdue_hires": len(overdue_hires(conn, moment)),
        "revenue_cents": revenue,
        "revenue_by_kind_cents": revenue_by_kind,
    }
