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
end date itself it is due back that day, not yet overdue.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from moorwise import store, validate
from moorwise.errors import ConflictError, StateError
from moorwise.registry import get_customer

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS dinghies (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    seats INTEGER NOT NULL CHECK (seats > 0),
    daily_cents INTEGER NOT NULL CHECK (daily_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'hired', 'maintenance', 'retired')),
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS dinghy_hires (
    id INTEGER PRIMARY KEY,
    dinghy_id INTEGER NOT NULL REFERENCES dinghies(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    starts_on TEXT NOT NULL,
    ends_on TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'out', 'returned', 'cancelled')),
    charge_cents INTEGER NOT NULL CHECK (charge_cents >= 0),
    created_at TEXT NOT NULL,
    CHECK (ends_on > starts_on)
);
CREATE INDEX IF NOT EXISTS dinghies_status
    ON dinghies (status);
CREATE INDEX IF NOT EXISTS dinghy_hires_dinghy_window
    ON dinghy_hires (dinghy_id, status, starts_on, ends_on);
CREATE INDEX IF NOT EXISTS dinghy_hires_customer_status
    ON dinghy_hires (customer_id, status, starts_on);
"""

DINGHY_STATUSES = ("available", "hired", "maintenance", "retired")
# "hired" mirrors a hire on the water; it is never set by hand.
MANUAL_DINGHY_STATUSES = ("available", "maintenance", "retired")
HIRE_STATUSES = ("booked", "out", "returned", "cancelled")


def create_dinghy(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    seats: int,
    daily_cents: int,
) -> dict[str, object]:
    clean_code = validate.require_code(code, "code")
    validate.require_positive(seats, "seats")
    validate.require_non_negative(daily_cents, "daily_cents")
    with store.write_transaction(conn):
        # store.require_unique's allowlist does not cover this table yet.
        clash = store.fetch_first(conn, "SELECT id FROM dinghies WHERE code = ?", (clean_code,))
        if clash is not None:
            raise ConflictError(
                "duplicate_dinghy_code",
                f"code {clean_code} already exists in dinghies",
            )
        dinghy_id = store.insert_row(
            conn,
            "INSERT INTO dinghies (code, seats, daily_cents, status, created_at) "
            "VALUES (?, ?, ?, 'available', ?)",
            (clean_code, seats, daily_cents, store.utc_now()),
        )
        store.audit(conn, actor, "create", "dinghy", dinghy_id, clean_code)
    return get_dinghy(conn, dinghy_id)


def get_dinghy(conn: sqlite3.Connection, dinghy_id: int) -> dict[str, object]:
    return store.fetch_by_id(
        conn,
        "SELECT * FROM dinghies WHERE id = ?",
        dinghy_id,
        "dinghy_id",
        "dinghy",
    )


def list_dinghies(
    conn: sqlite3.Connection,
    *,
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", DINGHY_STATUSES))
    return store.fetch_all(
        conn,
        "SELECT * FROM dinghies WHERE (? = '' OR status = ?) ORDER BY code LIMIT ?",
        (status, status, limit),
    )


def set_dinghy_status(
    conn: sqlite3.Connection,
    actor: str,
    dinghy_id: int,
    status: str,
    today: date | None = None,
) -> dict[str, object]:
    """Move a dinghy in/out of service, guarding live hires.

    Taking a dinghy out of service (maintenance/retired) is refused while
    a booked or out hire still runs past today; a hire ending today does
    not block, matching the half-open window. Any manual change while the
    dinghy is on the water is refused: return the hire first.
    """
    validate.require_choice(status, "status", MANUAL_DINGHY_STATUSES)
    with store.write_transaction(conn):
        dinghy = get_dinghy(conn, dinghy_id)
        if dinghy["status"] == "hired":
            raise StateError(
                "dinghy_hired",
                f"dinghy {dinghy['code']} is out on hire; return it first",
            )
        if status != "available":
            active = store.fetch_count(
                conn,
                "SELECT COUNT(*) FROM dinghy_hires WHERE dinghy_id = ? "
                "AND status IN ('booked', 'out') AND ends_on > ?",
                (dinghy_id, (today or date.today()).isoformat()),
            )
            if active:
                raise StateError(
                    "dinghy_has_active_hires",
                    f"dinghy {dinghy['code']} has {active} current/future hire(s)",
                )
        # store.set_status's allowlist does not cover this table yet.
        conn.execute("UPDATE dinghies SET status = ? WHERE id = ?", (status, dinghy_id))
        store.audit(conn, actor, "status", "dinghy", dinghy_id, status)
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
        customer = get_customer(conn, customer_id)
        store.require_state(customer, "active", "customer_not_active", "customer", customer_id)
        # A dinghy out today may still take a future booking; only
        # maintenance/retired refuse, and the overlap probe below holds
        # the window itself.
        store.require_state(
            dinghy,
            ("available", "hired"),
            "dinghy_not_available",
            "dinghy",
            dinghy["code"],
        )
        store.require_no_clash(
            conn,
            "SELECT id FROM dinghy_hires WHERE dinghy_id = ? "
            "AND status IN ('booked', 'out') AND starts_on < ? AND ? < ends_on",
            (dinghy_id, end.isoformat(), start.isoformat()),
            "dinghy_occupied",
            f"dinghy {dinghy['code']} is already hired in that window by hire {{clash}}",
        )
        days = (end - start).days
        charge_cents = days * store.as_int(dinghy["daily_cents"])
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
        conn,
        "SELECT h.*, d.code AS dinghy_code, c.name AS customer_name "
        "FROM dinghy_hires h "
        "JOIN dinghies d ON d.id = h.dinghy_id "
        "JOIN customers c ON c.id = h.customer_id WHERE h.id = ?",
        hire_id,
        "hire_id",
        "dinghy_hire",
    )
    hire["days"] = (
        validate.parse_date(str(hire["ends_on"]), "ends_on")
        - validate.parse_date(str(hire["starts_on"]), "starts_on")
    ).days
    return hire


def list_hires(
    conn: sqlite3.Connection,
    *,
    dinghy_id: int = 0,
    customer_id: int = 0,
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", HIRE_STATUSES))
    return store.fetch_all(
        conn,
        "SELECT h.*, d.code AS dinghy_code, c.name AS customer_name "
        "FROM dinghy_hires h "
        "JOIN dinghies d ON d.id = h.dinghy_id "
        "JOIN customers c ON c.id = h.customer_id "
        "WHERE (? = 0 OR h.dinghy_id = ?) AND (? = 0 OR h.customer_id = ?) "
        "AND (? = '' OR h.status = ?) ORDER BY h.starts_on, h.id LIMIT ?",
        (dinghy_id, dinghy_id, customer_id, customer_id, status, status, limit),
    )


def _set_hire_status(
    conn: sqlite3.Connection,
    actor: str,
    hire_id: int,
    status: str,
    action: str,
) -> None:
    # store.set_status's allowlist does not cover this table yet.
    conn.execute("UPDATE dinghy_hires SET status = ? WHERE id = ?", (status, hire_id))
    store.audit(conn, actor, action, "dinghy_hire", hire_id)


def pickup_hire(conn: sqlite3.Connection, actor: str, hire_id: int) -> dict[str, object]:
    """Hand the dinghy over: booked -> out, dinghy -> hired."""
    with store.write_transaction(conn):
        current = get_hire(conn, hire_id)
        store.require_state(
            current, "booked", "invalid_dinghy_hire_transition", "dinghy_hire", hire_id, "out"
        )
        dinghy = get_dinghy(conn, store.as_int(current["dinghy_id"]))
        store.require_state(
            dinghy,
            ("available", "hired"),
            "dinghy_not_available",
            "dinghy",
            dinghy["code"],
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
        _set_hire_status(conn, actor, hire_id, "out", "pickup")
        conn.execute(
            "UPDATE dinghies SET status = 'hired' WHERE id = ?",
            (store.as_int(current["dinghy_id"]),),
        )
    return get_hire(conn, hire_id)


def return_hire(conn: sqlite3.Connection, actor: str, hire_id: int) -> dict[str, object]:
    """Take the dinghy back: out -> returned, dinghy -> available."""
    with store.write_transaction(conn):
        current = get_hire(conn, hire_id)
        store.require_state(
            current,
            "out",
            "invalid_dinghy_hire_transition",
            "dinghy_hire",
            hire_id,
            "returned",
        )
        _set_hire_status(conn, actor, hire_id, "returned", "return")
        conn.execute(
            "UPDATE dinghies SET status = 'available' WHERE id = ?",
            (store.as_int(current["dinghy_id"]),),
        )
    return get_hire(conn, hire_id)


def cancel_hire(conn: sqlite3.Connection, actor: str, hire_id: int) -> dict[str, object]:
    with store.write_transaction(conn):
        current = get_hire(conn, hire_id)
        store.require_state(
            current,
            "booked",
            "invalid_dinghy_hire_transition",
            "dinghy_hire",
            hire_id,
            "cancelled",
        )
        _set_hire_status(conn, actor, hire_id, "cancelled", "cancel")
    return get_hire(conn, hire_id)


def overdue_hires(conn: sqlite3.Connection, today: date) -> list[dict[str, object]]:
    """Hires still out past their end date, most overdue first."""
    rows = store.fetch_all(
        conn,
        "SELECT h.*, d.code AS dinghy_code, c.name AS customer_name "
        "FROM dinghy_hires h "
        "JOIN dinghies d ON d.id = h.dinghy_id "
        "JOIN customers c ON c.id = h.customer_id "
        "WHERE h.status = 'out' AND h.ends_on < ? ORDER BY h.ends_on, h.id",
        (today.isoformat(),),
    )
    for row in rows:
        ends = validate.parse_date(str(row["ends_on"]), "ends_on")
        row["days_overdue"] = (today - ends).days
    return rows


def dinghies_report(conn: sqlite3.Connection, today: date) -> dict[str, object]:
    """Fleet and hire counts, utilisation today, and charge totals.

    Utilisation is the share of rentable (non-retired) dinghies held by a
    booked or out hire covering today, floored to basis points; it is
    ``None`` when there is no rentable dinghy rather than a fabricated
    rate. Booked charges are snapshotted hire charges not yet earned
    (booked/out); earned charges are returned hires. Cancelled hires
    count for neither.
    """
    dinghies_by_status = store.grouped_counts(
        conn,
        "SELECT status, COUNT(*) FROM dinghies GROUP BY status",
        DINGHY_STATUSES,
    )
    hires_by_status = store.grouped_counts(
        conn,
        "SELECT status, COUNT(*) FROM dinghy_hires GROUP BY status",
        HIRE_STATUSES,
    )
    rentable = store.fetch_count(conn, "SELECT COUNT(*) FROM dinghies WHERE status != 'retired'")
    in_use = store.fetch_count(
        conn,
        "SELECT COUNT(DISTINCT dinghy_id) FROM dinghy_hires "
        "WHERE status IN ('booked', 'out') AND starts_on <= ? AND ? < ends_on",
        (today.isoformat(), today.isoformat()),
    )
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
        "dinghies_by_status": dinghies_by_status,
        "hires_by_status": hires_by_status,
        "rentable_dinghies": rentable,
        "dinghies_in_use_today": in_use,
        "utilisation_basis_points": (in_use * 10000 // rentable if rentable else None),
        "overdue_hires": len(overdue_hires(conn, today)),
        "booked_charge_cents": store.as_int(charges["booked"]),
        "earned_charge_cents": store.as_int(charges["earned"]),
    }
