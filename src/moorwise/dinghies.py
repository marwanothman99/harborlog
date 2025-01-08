"""Dinghy hire: a small fleet let by the day.

A dinghy is hired for a half-open window ``[starts_on, ends_on)``; the
charge is whole days times the daily rate, snapshotted at booking, so
repricing the fleet never rewrites an existing hire. Only ``booked`` and
``out`` hires hold the dinghy: a returned or cancelled hire frees its
window, and a hire starting the day another ends never clashes.

The hire lifecycle is ``booked -> out -> returned``, with cancellation
possible only before pickup. The dinghy's own status mirrors the water:
pickup moves it to ``hired`` and return moves it back to ``available``;
``hired`` is never set by hand. Taking a dinghy out of service
(maintenance/retired) is refused while a booked or out hire still runs
past today. A hire still ``out`` after its end date is overdue; on the
end date itself it is due back that day, not yet overdue."""

from __future__ import annotations

import sqlite3
from datetime import date

from moorwise import hire_common, store, validate

DINGHY_STATUSES = hire_common.FLEET_STATUSES
MANUAL_DINGHY_STATUSES = hire_common.MANUAL_FLEET_STATUSES
HIRE_STATUSES = hire_common.BOOKED_HIRE_STATUSES
_SPEC = hire_common.FleetSpec("dinghies", "dinghy", "dinghy_hires", "dinghy_hire", "dinghy_id")
_HIRE_SELECT = (
    "SELECT h.*, d.code AS dinghy_code, c.name AS customer_name "
    "FROM dinghy_hires h JOIN dinghies d ON d.id = h.dinghy_id "
    "JOIN customers c ON c.id = h.customer_id "
)


def create_dinghy(
    conn: sqlite3.Connection, actor: str, *, code: str, seats: int, daily_cents: int
) -> dict[str, object]:
    clean_code = validate.require_code(code, "code")
    validate.require_positive(seats, "seats")
    validate.require_non_negative(daily_cents, "daily_cents")
    dinghy_id = hire_common.create_item(
        conn,
        actor,
        _SPEC,
        code=clean_code,
        columns=("seats", "daily_cents"),
        values=(seats, daily_cents),
        audit_detail=clean_code,
    )
    return get_dinghy(conn, dinghy_id)


def get_dinghy(conn: sqlite3.Connection, dinghy_id: int) -> dict[str, object]:
    return hire_common.get_item(conn, _SPEC, dinghy_id, "dinghy_id")


def list_dinghies(
    conn: sqlite3.Connection, *, status: str = "", limit: int = 500
) -> list[dict[str, object]]:
    return hire_common.list_items(
        conn, _SPEC, limit=limit, filters=(("status", status, DINGHY_STATUSES),)
    )


def set_dinghy_status(
    conn: sqlite3.Connection,
    actor: str,
    dinghy_id: int,
    status: str,
    today: date | None = None,
) -> dict[str, object]:
    """Move a dinghy in/out of service, guarding live hires."""

    def guard(conn: sqlite3.Connection, dinghy: dict[str, object]) -> None:
        if status != "available":
            hire_common.require_no_active(
                conn,
                "SELECT COUNT(*) FROM dinghy_hires WHERE dinghy_id = ? "
                "AND status IN ('booked', 'out') AND ends_on > ?",
                (dinghy_id, (today or date.today()).isoformat()),
                "dinghy_has_active_hires",
                f"dinghy {dinghy['code']} has {{active}} current/future hire(s)",
            )

    hire_common.set_manual_status(
        conn,
        actor,
        _SPEC,
        dinghy_id,
        "dinghy_id",
        status,
        out_status="hired",
        out_code="dinghy_hired",
        out_message="dinghy {code} is out on hire; return it first",
        guard=guard,
    )
    return get_dinghy(conn, dinghy_id)


def book_hire(
    conn: sqlite3.Connection,
    actor: str,
    *,
    dinghy_id: int,
    customer_id: int,
    starts_on: str,
    ends_on: str,
) -> dict[str, object]:
    start = validate.parse_date(starts_on, "starts_on")
    end = validate.parse_date(ends_on, "ends_on")
    validate.require_interval(start, end, start_field="starts_on")
    with store.write_transaction(conn):
        dinghy = get_dinghy(conn, dinghy_id)
        hire_common.require_active_customer(conn, customer_id)
        # A dinghy out today may still take a future booking; only
        # maintenance/retired refuse, and the overlap probe holds the window.
        store.require_state(
            dinghy, ("available", "hired"), "dinghy_not_available", "dinghy", dinghy["code"]
        )
        hire_common.book_window(
            conn,
            _SPEC,
            item_id=dinghy_id,
            start=start,
            end=end,
            code="dinghy_occupied",
            message=f"dinghy {dinghy['code']} is already hired in that window by hire {{clash}}",
        )
        charge_cents = (end - start).days * store.as_int(dinghy["daily_cents"])
        hire_id = store.insert_row(
            conn,
            "INSERT INTO dinghy_hires (dinghy_id, customer_id, starts_on, "
            "ends_on, status, charge_cents, created_at) "
            "VALUES (?, ?, ?, ?, 'booked', ?, ?)",
            (
                dinghy_id,
                customer_id,
                start.isoformat(),
                end.isoformat(),
                charge_cents,
                store.utc_now(),
            ),
        )
        store.audit(
            conn,
            actor,
            "book",
            "dinghy_hire",
            hire_id,
            f"dinghy {dinghy['code']} {starts_on}..{ends_on}",
        )
    return get_hire(conn, hire_id)


def get_hire(conn: sqlite3.Connection, hire_id: int) -> dict[str, object]:
    hire = store.fetch_by_id(
        conn, _HIRE_SELECT + "WHERE h.id = ?", hire_id, "hire_id", "dinghy_hire"
    )
    hire["days"] = hire_common.window_days(hire)
    return hire


def list_hires(
    conn: sqlite3.Connection,
    *,
    dinghy_id: int = 0,
    customer_id: int = 0,
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    return hire_common.list_hires(
        conn,
        _SPEC,
        _HIRE_SELECT,
        order_column="starts_on",
        item_id=dinghy_id,
        customer_id=customer_id,
        status=status,
        statuses=HIRE_STATUSES,
        limit=limit,
    )


def pickup_hire(conn: sqlite3.Connection, actor: str, hire_id: int) -> dict[str, object]:
    """Hand the dinghy over: booked -> out, dinghy -> hired."""
    with store.write_transaction(conn):
        current = get_hire(conn, hire_id)
        store.require_state(
            current, "booked", "invalid_dinghy_hire_transition", "dinghy_hire", hire_id, "out"
        )
        dinghy = get_dinghy(conn, store.as_int(current["dinghy_id"]))
        store.require_state(
            dinghy, ("available", "hired"), "dinghy_not_available", "dinghy", dinghy["code"]
        )
        # Windows never overlap, but picking up a future booking while an
        # earlier hire is still on the water would double-let the hull.
        store.require_no_clash(
            conn,
            "SELECT id FROM dinghy_hires WHERE dinghy_id = ? AND status = 'out'",
            (store.as_int(current["dinghy_id"]),),
            "dinghy_already_out",
            f"dinghy {dinghy['code']} is already out on hire {{clash}}",
        )
        hire_common.set_record_status(conn, actor, _SPEC, hire_id, "out", "pickup")
        conn.execute(
            "UPDATE dinghies SET status = 'hired' WHERE id = ?",
            (store.as_int(current["dinghy_id"]),),
        )
    return get_hire(conn, hire_id)


def _transition(
    conn: sqlite3.Connection, actor: str, hire_id: int, allowed: str, target: str, action: str
) -> dict[str, object]:
    with store.write_transaction(conn):
        current = get_hire(conn, hire_id)
        store.require_state(
            current,
            allowed,
            "invalid_dinghy_hire_transition",
            "dinghy_hire",
            hire_id,
            target,
        )
        hire_common.set_record_status(conn, actor, _SPEC, hire_id, target, action)
        if target == "returned":
            conn.execute(
                "UPDATE dinghies SET status = 'available' WHERE id = ?",
                (store.as_int(current["dinghy_id"]),),
            )
    return get_hire(conn, hire_id)


def return_hire(conn: sqlite3.Connection, actor: str, hire_id: int) -> dict[str, object]:
    """Take the dinghy back: out -> returned, dinghy -> available."""
    return _transition(conn, actor, hire_id, "out", "returned", "return")


def cancel_hire(conn: sqlite3.Connection, actor: str, hire_id: int) -> dict[str, object]:
    return _transition(conn, actor, hire_id, "booked", "cancelled", "cancel")


def overdue_hires(conn: sqlite3.Connection, today: date) -> list[dict[str, object]]:
    """Hires still out past their end date, most overdue first."""
    return hire_common.overdue_window_rows(conn, _HIRE_SELECT, alias="h", today=today)


def dinghies_report(conn: sqlite3.Connection, today: date) -> dict[str, object]:
    """Fleet and hire counts, utilisation today, and charge totals."""
    rentable = hire_common.rentable_count(conn, _SPEC)
    in_use = hire_common.in_use_today(conn, _SPEC, today)
    charges = store.fetch_all(
        conn,
        "SELECT "
        "COALESCE(SUM(CASE WHEN status IN ('booked', 'out') "
        "THEN charge_cents ELSE 0 END), 0) AS booked, "
        "COALESCE(SUM(CASE WHEN status = 'returned' "
        "THEN charge_cents ELSE 0 END), 0) AS earned "
        "FROM dinghy_hires",
    )[0]
    return {
        "as_of": today.isoformat(),
        "dinghies_by_status": hire_common.status_counts(conn, "dinghies", DINGHY_STATUSES),
        "hires_by_status": hire_common.status_counts(conn, "dinghy_hires", HIRE_STATUSES),
        "rentable_dinghies": rentable,
        "dinghies_in_use_today": in_use,
        "utilisation_basis_points": hire_common.utilisation_basis_points(in_use, rentable),
        "overdue_hires": len(overdue_hires(conn, today)),
        "booked_charge_cents": store.as_int(charges["booked"]),
        "earned_charge_cents": store.as_int(charges["earned"]),
    }
