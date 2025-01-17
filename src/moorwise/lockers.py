"""Storage lockers, dinghy racks, and trailer bays rented by the month.

A rental snapshots the locker's monthly rate at signing, so a later price
change never rewrites an existing agreement. Billing is by whole calendar
months from the start date: partial months at the end of a rental are not
invoiced here, and months already invoiced are never billed twice.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from moorwise import storage_catalog, storage_common, storage_reports, store, validate
from moorwise.registry import get_customer

# Re-exported: other modules (assets, electronics) import the calendar
# helpers from here; the implementation lives in storage_common.
add_months = storage_common.add_months
whole_months = storage_common.whole_months

LOCKER_KINDS = ("locker", "dinghy_rack", "trailer_bay")
LOCKER_STATUSES = ("available", "maintenance", "closed")
RENTAL_STATUSES = ("active", "ended", "cancelled")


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
    return storage_catalog.create_resource(
        conn,
        actor,
        storage_common.LOCKERS,
        clean_code,
        "duplicate_locker_code",
        ("code", "kind", "size_label", "monthly_cents"),
        (clean_code, clean_kind, clean_size, monthly_cents),
        get_locker,
    )


def get_locker(conn: sqlite3.Connection, locker_id: int) -> dict[str, object]:
    return storage_catalog.get_resource(conn, storage_common.LOCKERS, locker_id)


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
    return storage_catalog.list_resources(
        conn, storage_common.LOCKERS, limit, [("kind", kind, ""), ("status", status, "")]
    )


def set_locker_status(
    conn: sqlite3.Connection,
    actor: str,
    locker_id: int,
    status: str,
    today: date | None = None,
) -> dict[str, object]:
    return storage_catalog.set_resource_status(
        conn, actor, storage_common.LOCKERS, locker_id, status, get_locker, today
    )


def rent_locker(
    conn: sqlite3.Connection,
    actor: str,
    *,
    locker_id: int,
    customer_id: int,
    starts_on: str,
    ends_on: str,
) -> dict[str, object]:
    start, end = storage_common.parse_window(starts_on, ends_on)
    with store.write_transaction(conn):
        locker = get_locker(conn, locker_id)
        customer = get_customer(conn, customer_id)
        store.require_state(customer, "active", "customer_not_active", "customer", customer_id)
        store.require_state(locker, "available", "locker_not_available", "locker", locker["code"])
        storage_common.require_window_free(
            conn,
            storage_common.LOCKERS,
            locker_id,
            start,
            end,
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


_RENTAL_SELECT = (
    "SELECT r.*, l.code AS locker_code, l.kind AS locker_kind, "
    "c.name AS customer_name FROM locker_rentals r "
    "JOIN lockers l ON l.id = r.locker_id "
    "JOIN customers c ON c.id = r.customer_id "
)


def get_rental(conn: sqlite3.Connection, rental_id: int) -> dict[str, object]:
    return storage_catalog.get_booking(
        conn, _RENTAL_SELECT, "r", rental_id, "rental_id", "locker_rental"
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
    return storage_catalog.list_bookings(
        conn,
        _RENTAL_SELECT,
        [("r.locker_id", locker_id), ("r.customer_id", customer_id), ("r.status", status)],
        "r.starts_on, r.id",
        limit,
    )


def _transition_rental(
    conn: sqlite3.Connection, actor: str, rental_id: int, target: str
) -> dict[str, object]:
    return storage_common.transition(
        conn,
        actor,
        "locker_rentals",
        rental_id,
        target,
        get_rental,
        ("active",),
        "invalid_rental_transition",
        "rental",
    )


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
        return storage_common.invoice_months(
            conn,
            actor,
            storage_common.LOCKER_RENTAL_BILLING,
            rental,
            rental_id,
            months,
            due_date,
            store.as_int(rental["customer_id"]),
            lambda period_start, period_end: [
                (
                    f"{rental['locker_kind']} {rental['locker_code']} rental "
                    f"{period_start.isoformat()}..{period_end.isoformat()}",
                    months,
                    store.as_int(rental["monthly_cents"]),
                )
            ],
        )


def lockers_report(conn: sqlite3.Connection, today: date) -> dict[str, object]:
    """Occupancy by kind today, plus monthly recurring rental revenue."""
    by_kind = [
        {
            "kind": row["group"],
            "total": row["total"],
            "free": row["free"],
            "occupied": row["occupied"],
            "out_of_service": row["out_of_service"],
        }
        for row in storage_reports.occupancy(
            conn, storage_common.LOCKERS, today, group_column="kind", group_values=LOCKER_KINDS
        )
    ]
    rentals, mrr = storage_reports.recurring_revenue(conn, storage_common.LOCKERS, today)
    return {
        "as_of": today.isoformat(),
        "by_kind": by_kind,
        "active_rentals": rentals,
        "monthly_recurring_cents": mrr,
    }
