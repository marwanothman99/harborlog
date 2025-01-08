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
strict."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta

from moorwise import hire_common, store, validate
from moorwise.errors import StateError

BOARD_STATUSES = hire_common.FLEET_STATUSES
MANUAL_BOARD_STATUSES = hire_common.MANUAL_FLEET_STATUSES
HIRE_STATUSES = hire_common.HIRE_STATUSES
OVERDUE_AFTER = timedelta(hours=8)
_SPEC = hire_common.FleetSpec(
    "paddleboards", "paddleboard", "paddleboard_hires", "paddleboard_hire", "board_id"
)
_HIRE_SELECT = (
    "SELECT h.*, b.code AS board_code, b.hourly_cents AS board_hourly_cents, "
    "c.name AS customer_name FROM paddleboard_hires h "
    "JOIN paddleboards b ON b.id = h.board_id "
    "JOIN customers c ON c.id = h.customer_id "
)


def billed_hours(minutes: int) -> int:
    """Started hours in a hire, with a one-hour minimum."""
    return hire_common.billed_hours(minutes, validate_minutes=True)


def quote_charge(hourly_cents: int, minutes: int) -> int:
    """What a hire of ``minutes`` at ``hourly_cents`` would be billed."""
    validate.require_non_negative(hourly_cents, "hourly_cents")
    return billed_hours(minutes) * hourly_cents


def create_board(
    conn: sqlite3.Connection, actor: str, *, code: str, hourly_cents: int
) -> dict[str, object]:
    clean_code = validate.require_code(code, "code")
    validate.require_non_negative(hourly_cents, "hourly_cents")
    board_id = hire_common.create_item(
        conn,
        actor,
        _SPEC,
        code=clean_code,
        columns=("hourly_cents",),
        values=(hourly_cents,),
        audit_detail=f"{clean_code} {hourly_cents} cents/hour",
    )
    return get_board(conn, board_id)


def get_board(conn: sqlite3.Connection, board_id: int) -> dict[str, object]:
    return hire_common.get_item(conn, _SPEC, board_id, "board_id")


def list_boards(
    conn: sqlite3.Connection, *, status: str = "", limit: int = 500
) -> list[dict[str, object]]:
    return hire_common.list_items(
        conn, _SPEC, limit=limit, filters=(("status", status, BOARD_STATUSES),)
    )


def set_board_status(
    conn: sqlite3.Connection, actor: str, board_id: int, status: str
) -> dict[str, object]:
    """Move a board in/out of service by hand; refused while it is out."""
    hire_common.set_manual_status(
        conn,
        actor,
        _SPEC,
        board_id,
        "board_id",
        status,
        out_status="hired",
        out_code="paddleboard_hired",
        out_message="paddleboard {code} is out with a customer; return or lose the hire first",
    )
    return get_board(conn, board_id)


def set_board_rate(
    conn: sqlite3.Connection, actor: str, board_id: int, hourly_cents: int
) -> dict[str, object]:
    """Reprice a board; refused while out, so the agreed rate is billed."""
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
            "UPDATE paddleboards SET hourly_cents = ? WHERE id = ?", (hourly_cents, board_id)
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
    """Hire an available board to an active customer, atomically."""
    start = hire_common.moment(hired_at, "hired_at")
    with store.write_transaction(conn):
        board = get_board(conn, board_id)
        hire_common.require_active_customer(conn, customer_id)
        store.require_state(
            board, "available", "paddleboard_not_available", "paddleboard", board["code"]
        )
        hire_id = hire_common.start_hire(
            conn,
            actor,
            _SPEC,
            item_id=board_id,
            customer_id=customer_id,
            start=start,
            audit_detail=(
                f"paddleboard {board['code']} to customer {customer_id} "
                f"at {hire_common.stamp(start)}"
            ),
        )
    return get_hire(conn, hire_id)


def get_hire(conn: sqlite3.Connection, hire_id: int) -> dict[str, object]:
    return hire_common.get_hire(conn, _SPEC, _HIRE_SELECT, hire_id)


def list_hires(
    conn: sqlite3.Connection,
    *,
    board_id: int = 0,
    customer_id: int = 0,
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    return hire_common.list_hires(
        conn,
        _SPEC,
        _HIRE_SELECT,
        order_column="hired_at",
        item_id=board_id,
        customer_id=customer_id,
        status=status,
        limit=limit,
    )


def return_board(
    conn: sqlite3.Connection, actor: str, hire_id: int, *, returned_at: str = ""
) -> dict[str, object]:
    """Take a board back, fix its charge, and return it to the rack."""
    end = hire_common.moment(returned_at, "returned_at")
    with store.write_transaction(conn):
        current = get_hire(conn, hire_id)
        store.require_state(
            current, "out", "invalid_hire_transition", "paddleboard_hire", hire_id, "returned"
        )
        hours = billed_hours(hire_common.return_minutes(current, end))
        charge = hours * store.as_int(current["board_hourly_cents"])
        hire_common.close_hire(
            conn,
            actor,
            _SPEC,
            current,
            hire_id,
            target="returned",
            action="return",
            audit_detail=(
                f"paddleboard {current['board_code']} back at {hire_common.stamp(end)}; "
                f"{hours} billed hours, charge {charge} cents"
            ),
            returned_stamp=hire_common.stamp(end),
            charge_cents=charge,
            fleet_status="available",
        )
    return get_hire(conn, hire_id)


def mark_lost(conn: sqlite3.Connection, actor: str, hire_id: int) -> dict[str, object]:
    """Write off a board that never came back; the board is retired."""
    hire_common.mark_lost(
        conn,
        actor,
        _SPEC,
        _HIRE_SELECT,
        hire_id,
        code_key="board_code",
        audit_detail="paddleboard {code} lost; retired from the fleet",
    )
    return get_hire(conn, hire_id)


def overdue_hires(conn: sqlite3.Connection, now: datetime | None = None) -> list[dict[str, object]]:
    """Hires still out strictly more than eight hours, oldest first."""
    return hire_common.overdue_hires(conn, _SPEC, _HIRE_SELECT, now=now, after=OVERDUE_AFTER)


def paddleboards_report(conn: sqlite3.Connection, now: datetime | None = None) -> dict[str, object]:
    """Fleet counts, utilisation, overdue hires, and hire revenue."""
    by_status = hire_common.status_counts(conn, "paddleboards", BOARD_STATUSES)
    working = hire_common.working_fleet(by_status)
    hired = by_status["hired"]
    return {
        "boards_by_status": by_status,
        "hires_by_status": hire_common.status_counts(conn, "paddleboard_hires", HIRE_STATUSES),
        "total_boards": sum(by_status.values()),
        "working_fleet": working,
        "boards_hired": hired,
        "utilisation_basis_points": hire_common.utilisation_basis_points(hired, working),
        "overdue_hires": len(overdue_hires(conn, now)),
        "revenue_cents": hire_common.returned_revenue(conn, _SPEC),
    }
