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
due back that day, not yet overdue."""

from __future__ import annotations

import sqlite3
from datetime import date

from moorwise import hire_common, store, validate
from moorwise.billing import create_invoice
from moorwise.errors import ConflictError, StateError

EQUIPMENT_STATUSES = ("available", "maintenance", "retired")
RENTAL_STATUSES = hire_common.BOOKED_HIRE_STATUSES
_SPEC = hire_common.FleetSpec(
    "equipment", "equipment", "equipment_rentals", "equipment_rental", "equipment_id"
)
_RENTAL_SELECT = (
    "SELECT r.*, e.code AS equipment_code, e.name AS equipment_name, "
    "c.name AS customer_name FROM equipment_rentals r "
    "JOIN equipment e ON e.id = r.equipment_id "
    "JOIN customers c ON c.id = r.customer_id "
)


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
    equipment_id = hire_common.create_item(
        conn,
        actor,
        _SPEC,
        code=clean_code,
        columns=("name", "kind", "daily_cents", "deposit_cents"),
        values=(clean_name, clean_kind, daily_cents, deposit_cents),
        audit_detail=clean_code,
    )
    return get_equipment(conn, equipment_id)


def get_equipment(conn: sqlite3.Connection, equipment_id: int) -> dict[str, object]:
    return hire_common.get_item(conn, _SPEC, equipment_id, "equipment_id")


def list_equipment(
    conn: sqlite3.Connection, *, status: str = "", kind: str = "", limit: int = 500
) -> list[dict[str, object]]:
    return hire_common.list_items(
        conn,
        _SPEC,
        limit=limit,
        filters=(("status", status, EQUIPMENT_STATUSES), ("kind", kind, None)),
    )


def set_equipment_status(
    conn: sqlite3.Connection,
    actor: str,
    equipment_id: int,
    status: str,
    today: date | None = None,
) -> dict[str, object]:
    """Move equipment in/out of service, guarding live rentals."""

    def guard(conn: sqlite3.Connection, _equipment: dict[str, object]) -> None:
        if status != "available":
            hire_common.require_no_active(
                conn,
                "SELECT COUNT(*) FROM equipment_rentals WHERE equipment_id = ? "
                "AND status IN ('booked', 'out') AND ends_on > ?",
                (equipment_id, (today or date.today()).isoformat()),
                "equipment_has_active_rentals",
                f"equipment {equipment_id} has {{active}} current/future rental(s)",
            )

    hire_common.set_manual_status(
        conn,
        actor,
        _SPEC,
        equipment_id,
        "equipment_id",
        status,
        choices=EQUIPMENT_STATUSES,
        guard=guard,
    )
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
        hire_common.require_active_customer(conn, customer_id)
        store.require_state(
            equipment, "available", "equipment_not_available", "equipment", equipment["code"]
        )
        hire_common.book_window(
            conn,
            _SPEC,
            item_id=equipment_id,
            start=start,
            end=end,
            code="equipment_occupied",
            message=(
                f"equipment {equipment['code']} is already rented in that window "
                "by rental {clash}"
            ),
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
        conn, _RENTAL_SELECT + "WHERE r.id = ?", rental_id, "rental_id", "rental"
    )
    days = hire_common.window_days(rental)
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
    return hire_common.list_hires(
        conn,
        _SPEC,
        _RENTAL_SELECT,
        alias="r",
        order_column="starts_on",
        item_id=equipment_id,
        customer_id=customer_id,
        status=status,
        statuses=RENTAL_STATUSES,
        limit=limit,
    )


def _require_deposit_return(rental: dict[str, object], amount_cents: int) -> None:
    validate.require_non_negative(amount_cents, "deposit_returned_cents")
    deposit = store.as_int(rental["deposit_cents"])
    if amount_cents > deposit:
        raise ConflictError(
            "deposit_return_exceeds_deposit",
            f"cannot return {amount_cents} of a {deposit} deposit on rental {rental['id']}",
        )


def _transition(
    conn: sqlite3.Connection, actor: str, rental_id: int, allowed: str, target: str, action: str
) -> dict[str, object]:
    with store.write_transaction(conn):
        current = get_rental(conn, rental_id)
        store.require_state(
            current, allowed, "invalid_rental_transition", "rental", rental_id, target
        )
        hire_common.set_record_status(conn, actor, _SPEC, rental_id, target, action)
    return get_rental(conn, rental_id)


def checkout_rental(conn: sqlite3.Connection, actor: str, rental_id: int) -> dict[str, object]:
    return _transition(conn, actor, rental_id, "booked", "out", "checkout")


def cancel_rental(conn: sqlite3.Connection, actor: str, rental_id: int) -> dict[str, object]:
    return _transition(conn, actor, rental_id, "booked", "cancelled", "cancel")


def return_rental(
    conn: sqlite3.Connection,
    actor: str,
    rental_id: int,
    *,
    deposit_returned_cents: int | None = None,
) -> dict[str, object]:
    """Record the physical return, optionally settling the deposit too."""
    with store.write_transaction(conn):
        current = get_rental(conn, rental_id)
        store.require_state(
            current, "out", "invalid_rental_transition", "rental", rental_id, "returned"
        )
        detail = ""
        if deposit_returned_cents is not None:
            _require_deposit_return(current, deposit_returned_cents)
            conn.execute(
                "UPDATE equipment_rentals SET deposit_returned_cents = ? WHERE id = ?",
                (deposit_returned_cents, rental_id),
            )
            detail = f"deposit returned {deposit_returned_cents}"
        hire_common.set_record_status(conn, actor, _SPEC, rental_id, "returned", "return", detail)
    return get_rental(conn, rental_id)


def return_deposit(
    conn: sqlite3.Connection, actor: str, rental_id: int, amount_cents: int
) -> dict[str, object]:
    """Settle a returned rental's deposit, keeping any shortfall."""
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
    conn: sqlite3.Connection, actor: str, *, rental_id: int, due_date: str
) -> dict[str, object]:
    """Invoice a returned rental once, whole days at the snapshot rate."""
    validate.parse_date(due_date, "due_date")
    with store.write_transaction(conn):
        rental = get_rental(conn, rental_id)
        store.require_state(rental, "returned", "rental_not_returned", "rental", rental_id)
        store.require_not_invoiced(rental, "rental_already_invoiced", "rental", rental_id)
        if store.as_int(rental["daily_cents"]) == 0:
            raise StateError(
                "no_rental_charge", f"rental {rental_id} is free; there is nothing to invoice"
            )
        invoice = create_invoice(
            conn,
            actor,
            customer_id=store.as_int(rental["customer_id"]),
            due_date=due_date,
            lines=[
                (
                    f"equipment {rental['equipment_code']} ({rental['equipment_name']}) "
                    f"{rental['starts_on']}..{rental['ends_on']}",
                    store.as_int(rental["days"]),
                    store.as_int(rental["daily_cents"]),
                )
            ],
        )
        conn.execute(
            "UPDATE equipment_rentals SET invoiced_invoice_id = ? WHERE id = ?",
            (store.as_int(invoice["id"]), rental_id),
        )
        store.audit(conn, actor, "invoice", "equipment_rental", rental_id)
    return invoice


def overdue_rentals(conn: sqlite3.Connection, today: date) -> list[dict[str, object]]:
    """Rentals still out past their end date, most overdue first."""
    return hire_common.overdue_window_rows(conn, _RENTAL_SELECT, alias="r", today=today)


def rentals_report(conn: sqlite3.Connection, today: date) -> dict[str, object]:
    """Fleet and rental counts, utilisation today, deposits, revenue."""
    rentable = hire_common.rentable_count(conn, _SPEC)
    in_use = hire_common.in_use_today(conn, _SPEC, today)
    deposits = store.fetch_all(
        conn,
        "SELECT "
        "COALESCE(SUM(CASE WHEN status IN ('booked', 'out') "
        "OR (status = 'returned' AND deposit_returned_cents IS NULL) "
        "THEN deposit_cents ELSE 0 END), 0) AS held, "
        "COALESCE(SUM(CASE WHEN status = 'returned' "
        "AND deposit_returned_cents IS NOT NULL "
        "THEN deposit_cents - deposit_returned_cents ELSE 0 END), 0) AS forfeited, "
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
        "equipment_by_status": hire_common.status_counts(conn, "equipment", EQUIPMENT_STATUSES),
        "rentals_by_status": hire_common.status_counts(conn, "equipment_rentals", RENTAL_STATUSES),
        "rentable_equipment": rentable,
        "equipment_in_use_today": in_use,
        "utilisation_basis_points": hire_common.utilisation_basis_points(in_use, rentable),
        "overdue_rentals": len(overdue_rentals(conn, today)),
        "deposits_held_cents": store.as_int(deposits["held"]),
        "deposits_forfeited_cents": store.as_int(deposits["forfeited"]),
        "deposits_returned_cents": store.as_int(deposits["returned"]),
        "invoiced_rentals": store.as_int(revenue["invoiced"]),
        "invoiced_revenue_cents": store.as_int(revenue["cents"]),
    }
