"""Storage lockers, dinghy racks, and trailer bays rented by the month.

A rental snapshots the locker's monthly rate at signing, so a later price
change never rewrites an existing agreement. Billing is by whole calendar
months from the start date: partial months at the end of a rental are not
invoiced here, and months already invoiced are never billed twice.
"""

from __future__ import annotations

import calendar
import sqlite3
from datetime import date

from moorwise import store, validate
from moorwise.billing import create_invoice
from moorwise.errors import StateError
from moorwise.registry import get_customer

LOCKER_KINDS = ("locker", "dinghy_rack", "trailer_bay")
LOCKER_STATUSES = ("available", "maintenance", "closed")
RENTAL_STATUSES = ("active", "ended", "cancelled")


def add_months(day: date, months: int) -> date:
    """``day`` shifted by whole calendar months, clamping to month end."""
    index = day.year * 12 + (day.month - 1) + months
    year, month = divmod(index, 12)
    month += 1
    last_day = calendar.monthrange(year, month)[1]
    return date(year, month, min(day.day, last_day))


def whole_months(start: date, end: date) -> int:
    """Complete calendar months in ``[start, end)``."""
    months = (end.year - start.year) * 12 + (end.month - start.month)
    if add_months(start, months) > end:
        months -= 1
    return max(months, 0)


def create_locker(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    kind: str,
    size_label: str,
    monthly_cents: int,
) -> dict[str, object]:
    clean_code = validate.require_code(code, "code")
    clean_kind = validate.require_choice(kind, "kind", LOCKER_KINDS)
    clean_size = validate.require_text(size_label, "size_label", max_length=64)
    validate.require_non_negative(monthly_cents, "monthly_cents")
    with store.write_transaction(conn):
        store.require_unique(conn, "lockers", "code", clean_code, "duplicate_locker_code")
        locker_id = store.insert_row(
            conn,
            "INSERT INTO lockers (code, kind, size_label, monthly_cents, status, "
            "created_at) VALUES (?, ?, ?, ?, 'available', ?)",
            (clean_code, clean_kind, clean_size, monthly_cents, store.utc_now()),
        )
        store.audit(conn, actor, "create", "locker", locker_id, clean_code)
    return get_locker(conn, locker_id)


def get_locker(conn: sqlite3.Connection, locker_id: int) -> dict[str, object]:
    return store.fetch_by_id(
        conn, "SELECT * FROM lockers WHERE id = ?", locker_id, "locker_id", "locker"
    )


def list_lockers(
    conn: sqlite3.Connection,
    *,
    kind: str = "",
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(
        limit, (kind, "kind", LOCKER_KINDS), (status, "status", LOCKER_STATUSES)
    )
    return store.fetch_all(
        conn,
        "SELECT * FROM lockers WHERE (? = '' OR kind = ?) "
        "AND (? = '' OR status = ?) ORDER BY code LIMIT ?",
        (kind, kind, status, status, limit),
    )


def set_locker_status(
    conn: sqlite3.Connection,
    actor: str,
    locker_id: int,
    status: str,
    today: date | None = None,
) -> dict[str, object]:
    validate.require_choice(status, "status", LOCKER_STATUSES)
    with store.write_transaction(conn):
        get_locker(conn, locker_id)
        if status != "available":
            active = store.fetch_count(
                conn,
                "SELECT COUNT(*) FROM locker_rentals WHERE locker_id = ? "
                "AND status = 'active' AND ends_on > ?",
                (locker_id, (today or date.today()).isoformat()),
            )
            if active:
                raise StateError(
                    "locker_has_active_rentals",
                    f"locker {locker_id} has {active} current/future rental(s)",
                )
        store.set_status(conn, actor, "lockers", locker_id, status)
    return get_locker(conn, locker_id)


def rent_locker(
    conn: sqlite3.Connection,
    actor: str,
    *,
    locker_id: int,
    customer_id: int,
    starts_on: str,
    ends_on: str,
) -> dict[str, object]:
    start = validate.parse_date(starts_on, "starts_on")
    end = validate.parse_date(ends_on, "ends_on")
    validate.require_interval(start, end, start_field="starts_on")
    with store.write_transaction(conn):
        locker = get_locker(conn, locker_id)
        customer = get_customer(conn, customer_id)
        store.require_state(customer, "active", "customer_not_active", "customer", customer_id)
        store.require_state(locker, "available", "locker_not_available", "locker", locker["code"])
        store.require_no_clash(
            conn,
            "SELECT id FROM locker_rentals WHERE locker_id = ? "
            "AND status = 'active' AND starts_on < ? AND ? < ends_on",
            (locker_id, end.isoformat(), start.isoformat()),
            "locker_occupied",
            f"locker {locker['code']} is already rented in that window",
        )
        rental_id = store.insert_row(
            conn,
            "INSERT INTO locker_rentals (locker_id, customer_id, starts_on, "
            "ends_on, status, monthly_cents, invoiced_months, created_at) "
            "VALUES (?, ?, ?, ?, 'active', ?, 0, ?)",
            (
                locker_id,
                customer_id,
                start.isoformat(),
                end.isoformat(),
                store.as_int(locker["monthly_cents"]),
                store.utc_now(),
            ),
        )
        store.audit(
            conn,
            actor,
            "rent",
            "locker_rental",
            rental_id,
            f"locker {locker['code']} {starts_on}..{ends_on}",
        )
    return get_rental(conn, rental_id)


def get_rental(conn: sqlite3.Connection, rental_id: int) -> dict[str, object]:
    return store.fetch_by_id(
        conn,
        "SELECT r.*, l.code AS locker_code, l.kind AS locker_kind, "
        "c.name AS customer_name FROM locker_rentals r "
        "JOIN lockers l ON l.id = r.locker_id "
        "JOIN customers c ON c.id = r.customer_id WHERE r.id = ?",
        rental_id,
        "rental_id",
        "locker_rental",
    )


def list_rentals(
    conn: sqlite3.Connection,
    *,
    locker_id: int = 0,
    customer_id: int = 0,
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", RENTAL_STATUSES))
    return store.fetch_all(
        conn,
        "SELECT r.*, l.code AS locker_code, l.kind AS locker_kind, "
        "c.name AS customer_name FROM locker_rentals r "
        "JOIN lockers l ON l.id = r.locker_id "
        "JOIN customers c ON c.id = r.customer_id "
        "WHERE (? = 0 OR r.locker_id = ?) AND (? = 0 OR r.customer_id = ?) "
        "AND (? = '' OR r.status = ?) ORDER BY r.starts_on, r.id LIMIT ?",
        (locker_id, locker_id, customer_id, customer_id, status, status, limit),
    )


def _transition_rental(
    conn: sqlite3.Connection, actor: str, rental_id: int, target: str
) -> dict[str, object]:
    with store.write_transaction(conn):
        current = get_rental(conn, rental_id)
        store.require_state(
            current, "active", "invalid_rental_transition", "rental", rental_id, target
        )
        store.set_status(conn, actor, "locker_rentals", rental_id, target, action=target, detail="")
    return get_rental(conn, rental_id)


def end_rental(conn: sqlite3.Connection, actor: str, rental_id: int) -> dict[str, object]:
    return _transition_rental(conn, actor, rental_id, "ended")


def cancel_rental(conn: sqlite3.Connection, actor: str, rental_id: int) -> dict[str, object]:
    return _transition_rental(conn, actor, rental_id, "cancelled")


def invoice_rental_months(
    conn: sqlite3.Connection,
    actor: str,
    *,
    rental_id: int,
    months: int,
    due_date: str,
) -> dict[str, object]:
    """Invoice the next ``months`` whole months not yet billed on a rental."""
    validate.require_positive(months, "months")
    validate.parse_date(due_date, "due_date")
    with store.write_transaction(conn):
        rental = get_rental(conn, rental_id)
        store.require_state(rental, ("active", "ended"), "rental_cancelled", "rental", rental_id)
        start = validate.parse_date(str(rental["starts_on"]), "starts_on")
        end = validate.parse_date(str(rental["ends_on"]), "ends_on")
        already = store.as_int(rental["invoiced_months"])
        available = whole_months(start, end)
        if already + months > available:
            raise StateError(
                "rental_months_exceeded",
                f"rental {rental_id} has {available} whole month(s), "
                f"{already} already invoiced; cannot bill {months} more",
            )
        period_start = add_months(start, already)
        period_end = add_months(start, already + months)
        invoice = create_invoice(
            conn,
            actor,
            customer_id=store.as_int(rental["customer_id"]),
            due_date=due_date,
            lines=[
                (
                    f"{rental['locker_kind']} {rental['locker_code']} rental "
                    f"{period_start.isoformat()}..{period_end.isoformat()}",
                    months,
                    store.as_int(rental["monthly_cents"]),
                )
            ],
        )
        conn.execute(
            "UPDATE locker_rentals SET invoiced_months = ? WHERE id = ?",
            (already + months, rental_id),
        )
        store.audit(conn, actor, "invoice", "locker_rental", rental_id, f"{months} month(s)")
    return invoice


def lockers_report(conn: sqlite3.Connection, today: date) -> dict[str, object]:
    """Occupancy by kind today, plus monthly recurring rental revenue."""
    by_kind: list[dict[str, object]] = []
    for kind in LOCKER_KINDS:
        row = conn.execute(
            "SELECT COUNT(*) AS total, "
            "SUM(CASE WHEN l.status = 'available' AND NOT EXISTS ("
            "  SELECT 1 FROM locker_rentals r WHERE r.locker_id = l.id "
            "  AND r.status = 'active' AND r.starts_on <= ? AND ? < r.ends_on"
            ") THEN 1 ELSE 0 END) AS free, "
            "SUM(CASE WHEN EXISTS ("
            "  SELECT 1 FROM locker_rentals r WHERE r.locker_id = l.id "
            "  AND r.status = 'active' AND r.starts_on <= ? AND ? < r.ends_on"
            ") THEN 1 ELSE 0 END) AS occupied, "
            "SUM(CASE WHEN l.status != 'available' THEN 1 ELSE 0 END) AS out_of_service "
            "FROM lockers l WHERE l.kind = ?",
            (today.isoformat(), today.isoformat(), today.isoformat(), today.isoformat(), kind),
        ).fetchone()
        by_kind.append(
            {
                "kind": kind,
                "total": int(row["total"]),
                "free": int(row["free"] or 0),
                "occupied": int(row["occupied"] or 0),
                "out_of_service": int(row["out_of_service"] or 0),
            }
        )
    revenue = conn.execute(
        "SELECT COUNT(*) AS rentals, COALESCE(SUM(monthly_cents), 0) AS mrr "
        "FROM locker_rentals WHERE status = 'active' "
        "AND starts_on <= ? AND ? < ends_on",
        (today.isoformat(), today.isoformat()),
    ).fetchone()
    return {
        "as_of": today.isoformat(),
        "by_kind": by_kind,
        "active_rentals": int(revenue["rentals"]),
        "monthly_recurring_cents": int(revenue["mrr"]),
    }
