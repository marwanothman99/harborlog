"""Equipment rentals: bookable kit, deposits, and day-rate billing.

A piece of equipment (a pressure washer, a scaffold tower, a trailer) is
rented for a half-open window ``[starts_on, ends_on)``; the daily rate and
the deposit are snapshotted at booking, so repricing the equipment never
rewrites an existing rental. Only ``booked`` and ``out`` rentals hold the
equipment: a returned or cancelled rental frees its window, and a rental
starting the day another ends never clashes with it.

The lifecycle is ``booked -> out -> returned``, with cancellation possible
only before checkout. Billing is whole days times the snapshotted rate,
invoiced once, and only after return. The deposit is settled separately
from the physical return (damage is often assessed later): the amount
handed back may be recorded at return time or afterwards, never more than
the deposit taken, and whatever is kept is reported as forfeited. A rental
still ``out`` after its end date is overdue; on the end date itself it is
due back that day, not yet overdue.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from moorwise import store, validate
from moorwise.billing import create_invoice
from moorwise.errors import ConflictError, StateError
from moorwise.registry import get_customer

EQUIPMENT_STATUSES = ("available", "maintenance", "retired")
RENTAL_STATUSES = ("booked", "out", "returned", "cancelled")

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS equipment (
    id INTEGER PRIMARY KEY,
    code TEXT UNIQUE NOT NULL,
    name TEXT NOT NULL,
    kind TEXT NOT NULL,
    daily_cents INTEGER NOT NULL CHECK (daily_cents >= 0),
    deposit_cents INTEGER NOT NULL DEFAULT 0 CHECK (deposit_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'retired')),
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS equipment_rentals (
    id INTEGER PRIMARY KEY,
    equipment_id INTEGER NOT NULL REFERENCES equipment(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    starts_on TEXT NOT NULL,
    ends_on TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'out', 'returned', 'cancelled')),
    daily_cents INTEGER NOT NULL CHECK (daily_cents >= 0),
    deposit_cents INTEGER NOT NULL DEFAULT 0 CHECK (deposit_cents >= 0),
    deposit_returned_cents INTEGER
        CHECK (deposit_returned_cents IS NULL OR deposit_returned_cents >= 0),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK (ends_on > starts_on),
    CHECK (deposit_returned_cents IS NULL
        OR deposit_returned_cents <= deposit_cents)
);
CREATE INDEX IF NOT EXISTS equipment_rentals_equipment_window
    ON equipment_rentals (equipment_id, status, starts_on, ends_on);
CREATE INDEX IF NOT EXISTS equipment_rentals_customer_status
    ON equipment_rentals (customer_id, status, starts_on);
"""


def create_equipment(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    name: str,
    kind: str,
    daily_cents: int,
    deposit_cents: int = 0,
) -> dict[str, object]:
    clean_code = validate.require_code(code, "code")
    clean_name = validate.require_text(name, "name")
    clean_kind = validate.require_text(kind, "kind", max_length=64)
    validate.require_non_negative(daily_cents, "daily_cents")
    validate.require_non_negative(deposit_cents, "deposit_cents")
    with store.write_transaction(conn):
        # store.require_unique's allowlist does not cover this table yet.
        clash = store.fetch_first(conn, "SELECT id FROM equipment WHERE code = ?", (clean_code,))
        if clash is not None:
            raise ConflictError(
                "duplicate_equipment_code",
                f"code {clean_code} already exists in equipment",
            )
        equipment_id = store.insert_row(
            conn,
            "INSERT INTO equipment (code, name, kind, daily_cents, "
            "deposit_cents, status, created_at) "
            "VALUES (?, ?, ?, ?, ?, 'available', ?)",
            (
                clean_code,
                clean_name,
                clean_kind,
                daily_cents,
                deposit_cents,
                store.utc_now(),
            ),
        )
        store.audit(conn, actor, "create", "equipment", equipment_id, clean_code)
    return get_equipment(conn, equipment_id)


def get_equipment(conn: sqlite3.Connection, equipment_id: int) -> dict[str, object]:
    return store.fetch_by_id(
        conn,
        "SELECT * FROM equipment WHERE id = ?",
        equipment_id,
        "equipment_id",
        "equipment",
    )


def list_equipment(
    conn: sqlite3.Connection,
    *,
    status: str = "",
    kind: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", EQUIPMENT_STATUSES))
    return store.fetch_all(
        conn,
        "SELECT * FROM equipment WHERE (? = '' OR status = ?) "
        "AND (? = '' OR kind = ?) ORDER BY code LIMIT ?",
        (status, status, kind, kind, limit),
    )


def set_equipment_status(
    conn: sqlite3.Connection,
    actor: str,
    equipment_id: int,
    status: str,
    today: date | None = None,
) -> dict[str, object]:
    """Move equipment in/out of service, guarding live rentals.

    Taking equipment out of service (maintenance/retired) is refused while
    a booked or out rental still runs past today; a rental ending today
    does not block, matching the half-open window.
    """
    validate.require_choice(status, "status", EQUIPMENT_STATUSES)
    with store.write_transaction(conn):
        get_equipment(conn, equipment_id)
        if status != "available":
            active = store.fetch_count(
                conn,
                "SELECT COUNT(*) FROM equipment_rentals WHERE equipment_id = ? "
                "AND status IN ('booked', 'out') AND ends_on > ?",
                (equipment_id, (today or date.today()).isoformat()),
            )
            if active:
                raise StateError(
                    "equipment_has_active_rentals",
                    f"equipment {equipment_id} has {active} current/future rental(s)",
                )
        conn.execute("UPDATE equipment SET status = ? WHERE id = ?", (status, equipment_id))
        store.audit(conn, actor, "status", "equipment", equipment_id, status)
    return get_equipment(conn, equipment_id)


def book_rental(
    conn: sqlite3.Connection,
    actor: str,
    *,
    equipment_id: int,
    customer_id: int,
    starts_on: str,
    ends_on: str,
) -> dict[str, object]:
    start = validate.parse_date(starts_on, "starts_on")
    end = validate.parse_date(ends_on, "ends_on")
    validate.require_interval(start, end, start_field="starts_on")
    with store.write_transaction(conn):
        equipment = get_equipment(conn, equipment_id)
        customer = get_customer(conn, customer_id)
        store.require_state(customer, "active", "customer_not_active", "customer", customer_id)
        store.require_state(
            equipment,
            "available",
            "equipment_not_available",
            "equipment",
            equipment["code"],
        )
        store.require_no_clash(
            conn,
            "SELECT id FROM equipment_rentals WHERE equipment_id = ? "
            "AND status IN ('booked', 'out') AND starts_on < ? AND ? < ends_on",
            (equipment_id, end.isoformat(), start.isoformat()),
            "equipment_occupied",
            f"equipment {equipment['code']} is already rented in that window " "by rental {clash}",
        )
        rental_id = store.insert_row(
            conn,
            "INSERT INTO equipment_rentals (equipment_id, customer_id, "
            "starts_on, ends_on, status, daily_cents, deposit_cents, "
            "deposit_returned_cents, invoiced_invoice_id, created_at) "
            "VALUES (?, ?, ?, ?, 'booked', ?, ?, NULL, NULL, ?)",
            (
                equipment_id,
                customer_id,
                start.isoformat(),
                end.isoformat(),
                store.as_int(equipment["daily_cents"]),
                store.as_int(equipment["deposit_cents"]),
                store.utc_now(),
            ),
        )
        store.audit(
            conn,
            actor,
            "book",
            "equipment_rental",
            rental_id,
            f"equipment {equipment['code']} {starts_on}..{ends_on}",
        )
    return get_rental(conn, rental_id)


def get_rental(conn: sqlite3.Connection, rental_id: int) -> dict[str, object]:
    rental = store.fetch_by_id(
        conn,
        "SELECT r.*, e.code AS equipment_code, e.name AS equipment_name, "
        "c.name AS customer_name FROM equipment_rentals r "
        "JOIN equipment e ON e.id = r.equipment_id "
        "JOIN customers c ON c.id = r.customer_id WHERE r.id = ?",
        rental_id,
        "rental_id",
        "rental",
    )
    days = (
        validate.parse_date(str(rental["ends_on"]), "ends_on")
        - validate.parse_date(str(rental["starts_on"]), "starts_on")
    ).days
    rental["days"] = days
    rental["amount_cents"] = days * store.as_int(rental["daily_cents"])
    deposit = store.as_int(rental["deposit_cents"])
    returned = rental["deposit_returned_cents"]
    if returned is None:
        # A cancelled rental never took (or already refunded) its deposit.
        rental["deposit_outstanding_cents"] = 0 if rental["status"] == "cancelled" else deposit
        rental["deposit_forfeited_cents"] = None
    else:
        rental["deposit_outstanding_cents"] = 0
        rental["deposit_forfeited_cents"] = deposit - store.as_int(returned)
    return rental


def list_rentals(
    conn: sqlite3.Connection,
    *,
    equipment_id: int = 0,
    customer_id: int = 0,
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", RENTAL_STATUSES))
    return store.fetch_all(
        conn,
        "SELECT r.*, e.code AS equipment_code, e.name AS equipment_name, "
        "c.name AS customer_name FROM equipment_rentals r "
        "JOIN equipment e ON e.id = r.equipment_id "
        "JOIN customers c ON c.id = r.customer_id "
        "WHERE (? = 0 OR r.equipment_id = ?) AND (? = 0 OR r.customer_id = ?) "
        "AND (? = '' OR r.status = ?) ORDER BY r.starts_on, r.id LIMIT ?",
        (
            equipment_id,
            equipment_id,
            customer_id,
            customer_id,
            status,
            status,
            limit,
        ),
    )


def _require_deposit_return(rental: dict[str, object], amount_cents: int) -> None:
    validate.require_non_negative(amount_cents, "deposit_returned_cents")
    deposit = store.as_int(rental["deposit_cents"])
    if amount_cents > deposit:
        raise ConflictError(
            "deposit_return_exceeds_deposit",
            f"cannot return {amount_cents} of a {deposit} deposit " f"on rental {rental['id']}",
        )


def _set_rental_status(
    conn: sqlite3.Connection,
    actor: str,
    rental_id: int,
    status: str,
    action: str,
    detail: str = "",
) -> None:
    conn.execute("UPDATE equipment_rentals SET status = ? WHERE id = ?", (status, rental_id))
    store.audit(conn, actor, action, "equipment_rental", rental_id, detail)


def checkout_rental(conn: sqlite3.Connection, actor: str, rental_id: int) -> dict[str, object]:
    with store.write_transaction(conn):
        current = get_rental(conn, rental_id)
        store.require_state(
            current, "booked", "invalid_rental_transition", "rental", rental_id, "out"
        )
        _set_rental_status(conn, actor, rental_id, "out", "checkout")
    return get_rental(conn, rental_id)


def return_rental(
    conn: sqlite3.Connection,
    actor: str,
    rental_id: int,
    *,
    deposit_returned_cents: int | None = None,
) -> dict[str, object]:
    """Record the physical return, optionally settling the deposit too.

    Leaving ``deposit_returned_cents`` unset keeps the deposit outstanding
    until :func:`return_deposit` records the settlement.
    """
    with store.write_transaction(conn):
        current = get_rental(conn, rental_id)
        store.require_state(
            current,
            "out",
            "invalid_rental_transition",
            "rental",
            rental_id,
            "returned",
        )
        detail = ""
        if deposit_returned_cents is not None:
            _require_deposit_return(current, deposit_returned_cents)
            conn.execute(
                "UPDATE equipment_rentals SET deposit_returned_cents = ? " "WHERE id = ?",
                (deposit_returned_cents, rental_id),
            )
            detail = f"deposit returned {deposit_returned_cents}"
        _set_rental_status(conn, actor, rental_id, "returned", "return", detail)
    return get_rental(conn, rental_id)


def cancel_rental(conn: sqlite3.Connection, actor: str, rental_id: int) -> dict[str, object]:
    with store.write_transaction(conn):
        current = get_rental(conn, rental_id)
        store.require_state(
            current,
            "booked",
            "invalid_rental_transition",
            "rental",
            rental_id,
            "cancelled",
        )
        _set_rental_status(conn, actor, rental_id, "cancelled", "cancel")
    return get_rental(conn, rental_id)


def return_deposit(
    conn: sqlite3.Connection,
    actor: str,
    rental_id: int,
    amount_cents: int,
) -> dict[str, object]:
    """Settle a returned rental's deposit, keeping any shortfall.

    The amount handed back may not exceed the deposit taken; the
    difference is forfeited (damage, cleaning) and reported as such.
    """
    with store.write_transaction(conn):
        current = get_rental(conn, rental_id)
        store.require_state(current, "returned", "rental_not_returned", "rental", rental_id)
        if current["deposit_returned_cents"] is not None:
            raise StateError(
                "deposit_already_returned",
                f"rental {rental_id} deposit was already settled at "
                f"{current['deposit_returned_cents']}",
            )
        _require_deposit_return(current, amount_cents)
        conn.execute(
            "UPDATE equipment_rentals SET deposit_returned_cents = ? WHERE id = ?",
            (amount_cents, rental_id),
        )
        store.audit(
            conn,
            actor,
            "deposit_return",
            "equipment_rental",
            rental_id,
            f"deposit returned {amount_cents}",
        )
    return get_rental(conn, rental_id)


def invoice_rental(
    conn: sqlite3.Connection,
    actor: str,
    *,
    rental_id: int,
    due_date: str,
) -> dict[str, object]:
    """Invoice a returned rental once, whole days at the snapshot rate."""
    validate.parse_date(due_date, "due_date")
    with store.write_transaction(conn):
        rental = get_rental(conn, rental_id)
        store.require_state(rental, "returned", "rental_not_returned", "rental", rental_id)
        store.require_not_invoiced(rental, "rental_already_invoiced", "rental", rental_id)
        if store.as_int(rental["daily_cents"]) == 0:
            raise StateError(
                "no_rental_charge",
                f"rental {rental_id} is free; there is nothing to invoice",
            )
        invoice = create_invoice(
            conn,
            actor,
            customer_id=store.as_int(rental["customer_id"]),
            due_date=due_date,
            lines=[
                (
                    f"equipment {rental['equipment_code']} "
                    f"({rental['equipment_name']}) "
                    f"{rental['starts_on']}..{rental['ends_on']}",
                    store.as_int(rental["days"]),
                    store.as_int(rental["daily_cents"]),
                )
            ],
        )
        invoice_id = store.as_int(invoice["id"])
        conn.execute(
            "UPDATE equipment_rentals SET invoiced_invoice_id = ? WHERE id = ?",
            (invoice_id, rental_id),
        )
        store.audit(conn, actor, "invoice", "equipment_rental", rental_id)
    return invoice


def overdue_rentals(conn: sqlite3.Connection, today: date) -> list[dict[str, object]]:
    """Rentals still out past their end date, most overdue first."""
    rows = store.fetch_all(
        conn,
        "SELECT r.*, e.code AS equipment_code, e.name AS equipment_name, "
        "c.name AS customer_name FROM equipment_rentals r "
        "JOIN equipment e ON e.id = r.equipment_id "
        "JOIN customers c ON c.id = r.customer_id "
        "WHERE r.status = 'out' AND r.ends_on < ? ORDER BY r.ends_on, r.id",
        (today.isoformat(),),
    )
    for row in rows:
        ends = validate.parse_date(str(row["ends_on"]), "ends_on")
        row["days_overdue"] = (today - ends).days
    return rows


def rentals_report(conn: sqlite3.Connection, today: date) -> dict[str, object]:
    """Fleet and rental counts, utilisation today, deposits, revenue.

    Utilisation is the share of rentable (non-retired) equipment held by a
    booked or out rental covering today, floored to basis points; it is
    ``None`` when there is no rentable equipment rather than a fabricated
    rate. Deposits held counts booked/out rentals plus returned rentals
    whose deposit is not yet settled.
    """
    equipment_by_status = store.grouped_counts(
        conn,
        "SELECT status, COUNT(*) FROM equipment GROUP BY status",
        EQUIPMENT_STATUSES,
    )
    rentals_by_status = store.grouped_counts(
        conn,
        "SELECT status, COUNT(*) FROM equipment_rentals GROUP BY status",
        RENTAL_STATUSES,
    )
    rentable = store.fetch_count(conn, "SELECT COUNT(*) FROM equipment WHERE status != 'retired'")
    in_use = store.fetch_count(
        conn,
        "SELECT COUNT(DISTINCT equipment_id) FROM equipment_rentals "
        "WHERE status IN ('booked', 'out') AND starts_on <= ? AND ? < ends_on",
        (today.isoformat(), today.isoformat()),
    )
    deposits = store.fetch_all(
        conn,
        "SELECT "
        "COALESCE(SUM(CASE WHEN status IN ('booked', 'out') "
        "OR (status = 'returned' AND deposit_returned_cents IS NULL) "
        "THEN deposit_cents ELSE 0 END), 0) AS held, "
        "COALESCE(SUM(CASE WHEN status = 'returned' "
        "AND deposit_returned_cents IS NOT NULL "
        "THEN deposit_cents - deposit_returned_cents ELSE 0 END), 0) "
        "AS forfeited, "
        "COALESCE(SUM(deposit_returned_cents), 0) AS returned "
        "FROM equipment_rentals",
    )[0]
    revenue = store.fetch_all(
        conn,
        "SELECT COUNT(DISTINCT r.id) AS invoiced, "
        "COALESCE(SUM(l.quantity * l.unit_cents), 0) AS cents "
        "FROM equipment_rentals r "
        "JOIN invoice_lines l ON l.invoice_id = r.invoiced_invoice_id",
    )[0]
    return {
        "as_of": today.isoformat(),
        "equipment_by_status": equipment_by_status,
        "rentals_by_status": rentals_by_status,
        "rentable_equipment": rentable,
        "equipment_in_use_today": in_use,
        "utilisation_basis_points": (in_use * 10000 // rentable if rentable else None),
        "overdue_rentals": len(overdue_rentals(conn, today)),
        "deposits_held_cents": store.as_int(deposits["held"]),
        "deposits_forfeited_cents": store.as_int(deposits["forfeited"]),
        "deposits_returned_cents": store.as_int(deposits["returned"]),
        "invoiced_rentals": store.as_int(revenue["invoiced"]),
        "invoiced_revenue_cents": store.as_int(revenue["cents"]),
    }
