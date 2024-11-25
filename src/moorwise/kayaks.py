"""Kayak hire: the small fleet customers take out by the hour.

A kayak is either on the rack (``available``), out with a customer
(``hired``), in the workshop (``maintenance``), or gone from the fleet
(``retired``). ``hired`` is never set by hand: hiring a kayak moves it
there, returning it puts it back to ``available``, and marking a hire
``lost`` retires the kayak, since a kayak that never came back is no
longer part of the fleet. Manual status changes are therefore refused
while a kayak is out.

Safety kit is checked at the desk, not assumed: a hire must state how
many lifejackets went out with it, and that count must equal the
kayak's seat count -- one jacket per seat, no more and no fewer -- or
the hire is refused whole.

Billing is by started hour: the charge fixed on return is the ceiling
of the hire's length in hours (with a one-hour minimum, so handing the
kayak straight back still pays for the first hour) times the kayak's
hourly rate. A lost hire carries no charge here; replacement is a
separate conversation, not an hourly bill.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone

from moorwise import store, validate
from moorwise.crew import parse_datetime
from moorwise.errors import ConflictError, StateError, ValidationError
from moorwise.registry import get_customer

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS kayaks (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    seats INTEGER NOT NULL CHECK (seats BETWEEN 1 AND 3),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'hired', 'maintenance', 'retired')),
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS kayak_hires (
    id INTEGER PRIMARY KEY,
    kayak_id INTEGER NOT NULL REFERENCES kayaks(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    hired_at TEXT NOT NULL,
    returned_at TEXT,
    status TEXT NOT NULL DEFAULT 'out'
        CHECK (status IN ('out', 'returned', 'lost')),
    charge_cents INTEGER CHECK (charge_cents IS NULL OR charge_cents >= 0),
    created_at TEXT NOT NULL,
    CHECK ((status = 'returned') = (returned_at IS NOT NULL)),
    CHECK (returned_at IS NULL OR returned_at >= hired_at),
    CHECK ((status = 'returned') = (charge_cents IS NOT NULL))
);
CREATE UNIQUE INDEX IF NOT EXISTS kayak_hires_one_out_per_kayak
    ON kayak_hires (kayak_id) WHERE status = 'out';
CREATE INDEX IF NOT EXISTS kayak_hires_status_hired
    ON kayak_hires (status, hired_at);
CREATE INDEX IF NOT EXISTS kayak_hires_customer_status
    ON kayak_hires (customer_id, status, hired_at);
"""

KAYAK_STATUSES = ("available", "hired", "maintenance", "retired")
# hired is reached only through a hire, never set by hand.
MANUAL_KAYAK_STATUSES = ("available", "maintenance", "retired")
HIRE_STATUSES = ("out", "returned", "lost")
_DATETIME_FORMAT = "%Y-%m-%dT%H:%M"


def _stamp(moment: datetime) -> str:
    return moment.strftime(_DATETIME_FORMAT)


def _now() -> datetime:
    moment = datetime.now(timezone.utc).replace(tzinfo=None)
    return moment.replace(second=0, microsecond=0)


def _moment(value: str, field: str) -> datetime:
    return parse_datetime(value, field) if value else _now()


def billed_hours(minutes: int) -> int:
    """Started hours in a hire, with a one-hour minimum."""
    return max(1, -(-minutes // 60))


def create_kayak(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    seats: int,
    hourly_cents: int,
) -> dict[str, object]:
    clean_code = validate.require_code(code, "code")
    if isinstance(seats, bool) or not 1 <= seats <= 3:
        raise ValidationError("invalid_seats", "seats must be between 1 and 3")
    validate.require_non_negative(hourly_cents, "hourly_cents")
    with store.write_transaction(conn):
        # store.require_unique's allowlist does not cover this table yet.
        clash = store.fetch_first(conn, "SELECT id FROM kayaks WHERE code = ?", (clean_code,))
        if clash is not None:
            raise ConflictError(
                "duplicate_kayak_code",
                f"code {clean_code} already exists in kayaks",
            )
        kayak_id = store.insert_row(
            conn,
            "INSERT INTO kayaks (code, seats, hourly_cents, status, created_at) "
            "VALUES (?, ?, ?, 'available', ?)",
            (clean_code, seats, hourly_cents, store.utc_now()),
        )
        store.audit(
            conn,
            actor,
            "create",
            "kayak",
            kayak_id,
            f"{clean_code} {seats} seats {hourly_cents} cents/hour",
        )
    return get_kayak(conn, kayak_id)


def get_kayak(conn: sqlite3.Connection, kayak_id: int) -> dict[str, object]:
    return store.fetch_by_id(
        conn, "SELECT * FROM kayaks WHERE id = ?", kayak_id, "kayak_id", "kayak"
    )


def list_kayaks(
    conn: sqlite3.Connection,
    *,
    status: str = "",
    seats: int = 0,
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", KAYAK_STATUSES))
    if isinstance(seats, bool) or not 0 <= seats <= 3:
        raise ValidationError("invalid_seats", "seats filter must be between 0 and 3")
    return store.fetch_all(
        conn,
        "SELECT * FROM kayaks WHERE (? = '' OR status = ?) "
        "AND (? = 0 OR seats = ?) ORDER BY code LIMIT ?",
        (status, status, seats, seats, limit),
    )


def set_kayak_status(
    conn: sqlite3.Connection,
    actor: str,
    kayak_id: int,
    status: str,
) -> dict[str, object]:
    """Move a kayak in/out of service by hand; refused while it is out.

    ``hired`` is not a manual target: only a hire puts a kayak there,
    and only returning (or losing) that hire takes it out again.
    """
    validate.require_choice(status, "status", MANUAL_KAYAK_STATUSES)
    with store.write_transaction(conn):
        kayak = get_kayak(conn, kayak_id)
        if kayak["status"] == "hired":
            raise StateError(
                "kayak_hired",
                f"kayak {kayak['code']} is out with a customer; " "return or lose the hire first",
            )
        conn.execute("UPDATE kayaks SET status = ? WHERE id = ?", (status, kayak_id))
        store.audit(conn, actor, "status", "kayak", kayak_id, status)
    return get_kayak(conn, kayak_id)


def hire_kayak(
    conn: sqlite3.Connection,
    actor: str,
    *,
    kayak_id: int,
    customer_id: int,
    lifejackets: int,
    hired_at: str = "",
) -> dict[str, object]:
    """Hire an available kayak to an active customer.

    ``lifejackets`` is the count handed over at the desk and must equal
    the kayak's seat count. ``hired_at`` defaults to the current UTC
    minute. The kayak moves to ``hired`` in the same transaction, so
    it cannot be hired twice.
    """
    if isinstance(lifejackets, bool) or lifejackets < 0:
        raise ValidationError("invalid_lifejackets", "lifejackets must be a non-negative integer")
    start = _moment(hired_at, "hired_at")
    with store.write_transaction(conn):
        kayak = get_kayak(conn, kayak_id)
        customer = get_customer(conn, customer_id)
        store.require_state(customer, "active", "customer_not_active", "customer", customer_id)
        store.require_state(kayak, "available", "kayak_not_available", "kayak", kayak["code"])
        seats = store.as_int(kayak["seats"])
        if lifejackets != seats:
            raise ValidationError(
                "lifejacket_count_mismatch",
                f"kayak {kayak['code']} has {seats} seats and needs "
                f"{seats} lifejackets, got {lifejackets}",
            )
        hire_id = store.insert_row(
            conn,
            "INSERT INTO kayak_hires (kayak_id, customer_id, hired_at, "
            "returned_at, status, charge_cents, created_at) "
            "VALUES (?, ?, ?, NULL, 'out', NULL, ?)",
            (kayak_id, customer_id, _stamp(start), store.utc_now()),
        )
        conn.execute("UPDATE kayaks SET status = 'hired' WHERE id = ?", (kayak_id,))
        store.audit(
            conn,
            actor,
            "hire",
            "kayak_hire",
            hire_id,
            f"kayak {kayak['code']} to customer {customer_id} at "
            f"{_stamp(start)} with {lifejackets} lifejackets",
        )
    return get_hire(conn, hire_id)


_HIRE_SELECT = (
    "SELECT h.*, k.code AS kayak_code, k.seats AS kayak_seats, "
    "k.hourly_cents AS kayak_hourly_cents, c.name AS customer_name "
    "FROM kayak_hires h "
    "JOIN kayaks k ON k.id = h.kayak_id "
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
        hire["billed_hours"] = billed_hours(minutes)
    return hire


def get_hire(conn: sqlite3.Connection, hire_id: int) -> dict[str, object]:
    return _with_duration(
        store.fetch_by_id(
            conn,
            _HIRE_SELECT + "WHERE h.id = ?",
            hire_id,
            "hire_id",
            "kayak_hire",
        )
    )


def list_hires(
    conn: sqlite3.Connection,
    *,
    kayak_id: int = 0,
    customer_id: int = 0,
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", HIRE_STATUSES))
    rows = store.fetch_all(
        conn,
        _HIRE_SELECT + "WHERE (? = 0 OR h.kayak_id = ?) "
        "AND (? = 0 OR h.customer_id = ?) AND (? = '' OR h.status = ?) "
        "ORDER BY h.hired_at, h.id LIMIT ?",
        (kayak_id, kayak_id, customer_id, customer_id, status, status, limit),
    )
    return [_with_duration(row) for row in rows]


def return_kayak(
    conn: sqlite3.Connection,
    actor: str,
    hire_id: int,
    *,
    returned_at: str = "",
) -> dict[str, object]:
    """Take a kayak back, fix its charge, and return it to the rack.

    ``returned_at`` defaults to the current UTC minute and may not
    predate the hire. The charge is started hours (one-hour minimum)
    times the kayak's hourly rate, stored on the hire so later rate
    changes cannot rewrite what was billed.
    """
    end = _moment(returned_at, "returned_at")
    with store.write_transaction(conn):
        current = get_hire(conn, hire_id)
        store.require_state(
            current,
            "out",
            "invalid_hire_transition",
            "kayak_hire",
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
        charge = hours * store.as_int(current["kayak_hourly_cents"])
        conn.execute(
            "UPDATE kayak_hires SET status = 'returned', returned_at = ?, "
            "charge_cents = ? WHERE id = ?",
            (_stamp(end), charge, hire_id),
        )
        conn.execute(
            "UPDATE kayaks SET status = 'available' WHERE id = ?",
            (store.as_int(current["kayak_id"]),),
        )
        store.audit(
            conn,
            actor,
            "return",
            "kayak_hire",
            hire_id,
            f"kayak {current['kayak_code']} back at {_stamp(end)}; "
            f"{hours} billed hours, charge {charge} cents",
        )
    return get_hire(conn, hire_id)


def mark_lost(conn: sqlite3.Connection, actor: str, hire_id: int) -> dict[str, object]:
    """Write off a kayak that never came back; the kayak is retired.

    No hourly charge is fixed: a lost kayak is a replacement claim,
    not a very long hire.
    """
    with store.write_transaction(conn):
        current = get_hire(conn, hire_id)
        store.require_state(
            current,
            "out",
            "invalid_hire_transition",
            "kayak_hire",
            hire_id,
            "lost",
        )
        conn.execute("UPDATE kayak_hires SET status = 'lost' WHERE id = ?", (hire_id,))
        conn.execute(
            "UPDATE kayaks SET status = 'retired' WHERE id = ?",
            (store.as_int(current["kayak_id"]),),
        )
        store.audit(
            conn,
            actor,
            "lost",
            "kayak_hire",
            hire_id,
            f"kayak {current['kayak_code']} lost; retired from the fleet",
        )
    return get_hire(conn, hire_id)


def kayaks_report(conn: sqlite3.Connection) -> dict[str, object]:
    """Fleet counts, utilisation, and hire revenue.

    Utilisation is the share of the working fleet (every kayak not
    retired, including ones in maintenance) currently out, floored to
    basis points; it is ``None`` when the working fleet is empty rather
    than a fabricated rate. Revenue sums the charges fixed on returned
    hires only; hires still out have no charge yet and lost hires
    never get one.
    """
    kayaks_by_status = store.grouped_counts(
        conn,
        "SELECT status, COUNT(*) FROM kayaks GROUP BY status",
        KAYAK_STATUSES,
    )
    hires_by_status = store.grouped_counts(
        conn,
        "SELECT status, COUNT(*) FROM kayak_hires GROUP BY status",
        HIRE_STATUSES,
    )
    working_fleet = sum(count for status, count in kayaks_by_status.items() if status != "retired")
    hired = kayaks_by_status["hired"]
    revenue = store.fetch_count(
        conn,
        "SELECT COALESCE(SUM(charge_cents), 0) FROM kayak_hires " "WHERE status = 'returned'",
    )
    return {
        "kayaks_by_status": kayaks_by_status,
        "hires_by_status": hires_by_status,
        "total_kayaks": sum(kayaks_by_status.values()),
        "working_fleet": working_fleet,
        "kayaks_hired": hired,
        "utilisation_basis_points": (hired * 10000 // working_fleet if working_fleet else None),
        "revenue_cents": revenue,
    }
