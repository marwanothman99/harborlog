"""Paddleboard hire: the boards customers take out by the hour.

A board is either on the rack (``available``), out with a customer
(``hired``), in the workshop (``maintenance``), or gone from the fleet
(``retired``). ``hired`` is never set by hand: hiring a board moves it
there, returning it puts it back to ``available``, and marking a hire
``lost`` retires the board, since a board that never came back is no
longer part of the fleet. Manual status changes are therefore refused
while a board is out.

Billing is by started hour: the charge fixed on return is the ceiling
of the hire's length in hours (with a one-hour minimum, so handing the
board straight back still pays for the first hour) times the board's
hourly rate. The rate cannot be changed while the board is out, so the
rate the customer agreed to at the desk is the rate they are billed.
A lost hire carries no charge here; replacement is a separate
conversation, not an hourly bill.

Boards are day hires: a hire still ``out`` more than eight hours after
it left is overdue. Exactly eight hours is not, so the boundary is
strict.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone

from moorwise import store, validate
from moorwise.crew import parse_datetime
from moorwise.errors import ConflictError, StateError, ValidationError
from moorwise.registry import get_customer

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS paddleboards (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'hired', 'maintenance', 'retired')),
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS paddleboard_hires (
    id INTEGER PRIMARY KEY,
    board_id INTEGER NOT NULL REFERENCES paddleboards(id),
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
CREATE UNIQUE INDEX IF NOT EXISTS paddleboard_hires_one_out_per_board
    ON paddleboard_hires (board_id) WHERE status = 'out';
CREATE INDEX IF NOT EXISTS paddleboard_hires_status_hired
    ON paddleboard_hires (status, hired_at);
CREATE INDEX IF NOT EXISTS paddleboard_hires_customer_status
    ON paddleboard_hires (customer_id, status, hired_at);
"""

BOARD_STATUSES = ("available", "hired", "maintenance", "retired")
# hired is reached only through a hire, never set by hand.
MANUAL_BOARD_STATUSES = ("available", "maintenance", "retired")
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


def billed_hours(minutes: int) -> int:
    """Started hours in a hire, with a one-hour minimum."""
    if isinstance(minutes, bool) or minutes < 0:
        raise ValidationError("invalid_minutes", "minutes must be a non-negative integer")
    return max(1, -(-minutes // 60))


def quote_charge(hourly_cents: int, minutes: int) -> int:
    """What a hire of ``minutes`` at ``hourly_cents`` would be billed."""
    validate.require_non_negative(hourly_cents, "hourly_cents")
    return billed_hours(minutes) * hourly_cents


def create_board(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    hourly_cents: int,
) -> dict[str, object]:
    clean_code = validate.require_code(code, "code")
    validate.require_non_negative(hourly_cents, "hourly_cents")
    with store.write_transaction(conn):
        # store.require_unique's allowlist does not cover this table yet.
        clash = store.fetch_first(conn, "SELECT id FROM paddleboards WHERE code = ?", (clean_code,))
        if clash is not None:
            raise ConflictError(
                "duplicate_paddleboard_code",
                f"code {clean_code} already exists in paddleboards",
            )
        board_id = store.insert_row(
            conn,
            "INSERT INTO paddleboards (code, hourly_cents, status, created_at) "
            "VALUES (?, ?, 'available', ?)",
            (clean_code, hourly_cents, store.utc_now()),
        )
        store.audit(
            conn,
            actor,
            "create",
            "paddleboard",
            board_id,
            f"{clean_code} {hourly_cents} cents/hour",
        )
    return get_board(conn, board_id)


def get_board(conn: sqlite3.Connection, board_id: int) -> dict[str, object]:
    return store.fetch_by_id(
        conn, "SELECT * FROM paddleboards WHERE id = ?", board_id, "board_id", "paddleboard"
    )


def list_boards(
    conn: sqlite3.Connection,
    *,
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", BOARD_STATUSES))
    return store.fetch_all(
        conn,
        "SELECT * FROM paddleboards WHERE (? = '' OR status = ?) ORDER BY code LIMIT ?",
        (status, status, limit),
    )


def set_board_status(
    conn: sqlite3.Connection,
    actor: str,
    board_id: int,
    status: str,
) -> dict[str, object]:
    """Move a board in/out of service by hand; refused while it is out.

    ``hired`` is not a manual target: only a hire puts a board there,
    and only returning (or losing) that hire takes it out again.
    """
    validate.require_choice(status, "status", MANUAL_BOARD_STATUSES)
    with store.write_transaction(conn):
        board = get_board(conn, board_id)
        if board["status"] == "hired":
            raise StateError(
                "paddleboard_hired",
                f"paddleboard {board['code']} is out with a customer; "
                "return or lose the hire first",
            )
        conn.execute("UPDATE paddleboards SET status = ? WHERE id = ?", (status, board_id))
        store.audit(conn, actor, "status", "paddleboard", board_id, status)
    return get_board(conn, board_id)


def set_board_rate(
    conn: sqlite3.Connection,
    actor: str,
    board_id: int,
    hourly_cents: int,
) -> dict[str, object]:
    """Reprice a board; refused while it is out.

    The charge is fixed on return from the board's rate, so changing
    the rate mid-hire would bill the customer a price they never
    agreed to.
    """
    validate.require_non_negative(hourly_cents, "hourly_cents")
    with store.write_transaction(conn):
        board = get_board(conn, board_id)
        if board["status"] == "hired":
            raise StateError(
                "paddleboard_hired",
                f"paddleboard {board['code']} is out with a customer; "
                "its rate cannot change until it comes back",
            )
        conn.execute(
            "UPDATE paddleboards SET hourly_cents = ? WHERE id = ?",
            (hourly_cents, board_id),
        )
        store.audit(
            conn,
            actor,
            "rate",
            "paddleboard",
            board_id,
            f"{board['hourly_cents']} -> {hourly_cents} cents/hour",
        )
    return get_board(conn, board_id)


def hire_board(
    conn: sqlite3.Connection,
    actor: str,
    *,
    board_id: int,
    customer_id: int,
    hired_at: str = "",
) -> dict[str, object]:
    """Hire an available board to an active customer.

    ``hired_at`` defaults to the current UTC minute. The board moves
    to ``hired`` in the same transaction, so it cannot be hired twice.
    """
    start = _moment(hired_at, "hired_at")
    with store.write_transaction(conn):
        board = get_board(conn, board_id)
        customer = get_customer(conn, customer_id)
        store.require_state(customer, "active", "customer_not_active", "customer", customer_id)
        store.require_state(
            board, "available", "paddleboard_not_available", "paddleboard", board["code"]
        )
        hire_id = store.insert_row(
            conn,
            "INSERT INTO paddleboard_hires (board_id, customer_id, hired_at, "
            "returned_at, status, charge_cents, created_at) "
            "VALUES (?, ?, ?, NULL, 'out', NULL, ?)",
            (board_id, customer_id, _stamp(start), store.utc_now()),
        )
        conn.execute("UPDATE paddleboards SET status = 'hired' WHERE id = ?", (board_id,))
        store.audit(
            conn,
            actor,
            "hire",
            "paddleboard_hire",
            hire_id,
            f"paddleboard {board['code']} to customer {customer_id} at {_stamp(start)}",
        )
    return get_hire(conn, hire_id)


_HIRE_SELECT = (
    "SELECT h.*, b.code AS board_code, b.hourly_cents AS board_hourly_cents, "
    "c.name AS customer_name "
    "FROM paddleboard_hires h "
    "JOIN paddleboards b ON b.id = h.board_id "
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
            "paddleboard_hire",
        )
    )


def list_hires(
    conn: sqlite3.Connection,
    *,
    board_id: int = 0,
    customer_id: int = 0,
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", HIRE_STATUSES))
    rows = store.fetch_all(
        conn,
        _HIRE_SELECT + "WHERE (? = 0 OR h.board_id = ?) "
        "AND (? = 0 OR h.customer_id = ?) AND (? = '' OR h.status = ?) "
        "ORDER BY h.hired_at, h.id LIMIT ?",
        (board_id, board_id, customer_id, customer_id, status, status, limit),
    )
    return [_with_duration(row) for row in rows]


def return_board(
    conn: sqlite3.Connection,
    actor: str,
    hire_id: int,
    *,
    returned_at: str = "",
) -> dict[str, object]:
    """Take a board back, fix its charge, and return it to the rack.

    ``returned_at`` defaults to the current UTC minute and may not
    predate the hire. The charge is started hours (one-hour minimum)
    times the board's hourly rate, stored on the hire so later rate
    changes cannot rewrite what was billed.
    """
    end = _moment(returned_at, "returned_at")
    with store.write_transaction(conn):
        current = get_hire(conn, hire_id)
        store.require_state(
            current,
            "out",
            "invalid_hire_transition",
            "paddleboard_hire",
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
        charge = hours * store.as_int(current["board_hourly_cents"])
        conn.execute(
            "UPDATE paddleboard_hires SET status = 'returned', returned_at = ?, "
            "charge_cents = ? WHERE id = ?",
            (_stamp(end), charge, hire_id),
        )
        conn.execute(
            "UPDATE paddleboards SET status = 'available' WHERE id = ?",
            (store.as_int(current["board_id"]),),
        )
        store.audit(
            conn,
            actor,
            "return",
            "paddleboard_hire",
            hire_id,
            f"paddleboard {current['board_code']} back at {_stamp(end)}; "
            f"{hours} billed hours, charge {charge} cents",
        )
    return get_hire(conn, hire_id)


def mark_lost(conn: sqlite3.Connection, actor: str, hire_id: int) -> dict[str, object]:
    """Write off a board that never came back; the board is retired.

    No hourly charge is fixed: a lost board is a replacement claim,
    not a very long hire.
    """
    with store.write_transaction(conn):
        current = get_hire(conn, hire_id)
        store.require_state(
            current,
            "out",
            "invalid_hire_transition",
            "paddleboard_hire",
            hire_id,
            "lost",
        )
        conn.execute("UPDATE paddleboard_hires SET status = 'lost' WHERE id = ?", (hire_id,))
        conn.execute(
            "UPDATE paddleboards SET status = 'retired' WHERE id = ?",
            (store.as_int(current["board_id"]),),
        )
        store.audit(
            conn,
            actor,
            "lost",
            "paddleboard_hire",
            hire_id,
            f"paddleboard {current['board_code']} lost; retired from the fleet",
        )
    return get_hire(conn, hire_id)


def overdue_hires(conn: sqlite3.Connection, now: datetime | None = None) -> list[dict[str, object]]:
    """Hires still out strictly more than eight hours, oldest first."""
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


def paddleboards_report(conn: sqlite3.Connection, now: datetime | None = None) -> dict[str, object]:
    """Fleet counts, utilisation, overdue hires, and hire revenue.

    Utilisation is the share of the working fleet (every board not
    retired, including ones in maintenance) currently out, floored to
    basis points; it is ``None`` when the working fleet is empty rather
    than a fabricated rate. Revenue sums the charges fixed on returned
    hires only; hires still out have no charge yet and lost hires
    never get one.
    """
    boards_by_status = store.grouped_counts(
        conn,
        "SELECT status, COUNT(*) FROM paddleboards GROUP BY status",
        BOARD_STATUSES,
    )
    hires_by_status = store.grouped_counts(
        conn,
        "SELECT status, COUNT(*) FROM paddleboard_hires GROUP BY status",
        HIRE_STATUSES,
    )
    working_fleet = sum(count for status, count in boards_by_status.items() if status != "retired")
    hired = boards_by_status["hired"]
    revenue = store.fetch_count(
        conn,
        "SELECT COALESCE(SUM(charge_cents), 0) FROM paddleboard_hires " "WHERE status = 'returned'",
    )
    return {
        "boards_by_status": boards_by_status,
        "hires_by_status": hires_by_status,
        "total_boards": sum(boards_by_status.values()),
        "working_fleet": working_fleet,
        "boards_hired": hired,
        "utilisation_basis_points": (hired * 10000 // working_fleet if working_fleet else None),
        "overdue_hires": len(overdue_hires(conn, now)),
        "revenue_cents": revenue,
    }
