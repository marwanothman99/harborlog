"""Dock carts: the hand carts customers borrow to move gear along the dock.

A cart is either on the rack (``available``), out with a customer
(``in_use``), in the workshop (``maintenance``), or gone from the fleet
(``retired``). ``in_use`` is never set by hand: checking a cart out moves
it there, returning it puts it back to ``available``, and marking a
checkout ``lost`` retires the cart, since a cart that never came back is
no longer part of the fleet. Manual status changes are therefore refused
while a cart is out.

A checkout still ``out`` more than four hours after it left is overdue;
exactly four hours is not, so the boundary is strict."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta

from moorwise import hire_common, store, validate

CART_STATUSES = ("available", "in_use", "maintenance", "retired")
MANUAL_CART_STATUSES = hire_common.MANUAL_FLEET_STATUSES
CHECKOUT_STATUSES = hire_common.HIRE_STATUSES
OVERDUE_AFTER = timedelta(hours=4)
_SPEC = hire_common.FleetSpec(
    "carts",
    "cart",
    "cart_checkouts",
    "cart_checkout",
    "cart_id",
    start_column="checked_out_at",
    out_status="in_use",
)
_CHECKOUT_SELECT = (
    "SELECT co.*, ct.code AS cart_code, c.name AS customer_name "
    "FROM cart_checkouts co JOIN carts ct ON ct.id = co.cart_id "
    "JOIN customers c ON c.id = co.customer_id "
)


def create_cart(conn: sqlite3.Connection, actor: str, *, code: str) -> dict[str, object]:
    clean_code = validate.require_code(code, "code")
    cart_id = hire_common.create_item(conn, actor, _SPEC, code=clean_code, audit_detail=clean_code)
    return get_cart(conn, cart_id)


def get_cart(conn: sqlite3.Connection, cart_id: int) -> dict[str, object]:
    return hire_common.get_item(conn, _SPEC, cart_id, "cart_id")


def list_carts(
    conn: sqlite3.Connection, *, status: str = "", limit: int = 500
) -> list[dict[str, object]]:
    return hire_common.list_items(
        conn, _SPEC, limit=limit, filters=(("status", status, CART_STATUSES),)
    )


def set_cart_status(
    conn: sqlite3.Connection, actor: str, cart_id: int, status: str
) -> dict[str, object]:
    """Move a cart in/out of service by hand; refused while it is out."""
    hire_common.set_manual_status(
        conn,
        actor,
        _SPEC,
        cart_id,
        "cart_id",
        status,
        out_status="in_use",
        out_code="cart_in_use",
        out_message="cart {code} is out with a customer; return or lose the checkout first",
    )
    return get_cart(conn, cart_id)


def checkout_cart(
    conn: sqlite3.Connection,
    actor: str,
    *,
    cart_id: int,
    customer_id: int,
    checked_out_at: str = "",
) -> dict[str, object]:
    """Lend an available cart to an active customer, atomically."""
    start = hire_common.moment(checked_out_at, "checked_out_at")
    with store.write_transaction(conn):
        cart = get_cart(conn, cart_id)
        hire_common.require_active_customer(conn, customer_id)
        store.require_state(cart, "available", "cart_not_available", "cart", cart["code"])
        checkout_id = hire_common.start_hire(
            conn,
            actor,
            _SPEC,
            item_id=cart_id,
            customer_id=customer_id,
            start=start,
            action="checkout",
            charge_column=False,
            audit_detail=(
                f"cart {cart['code']} to customer {customer_id} " f"at {hire_common.stamp(start)}"
            ),
        )
    return get_checkout(conn, checkout_id)


def get_checkout(conn: sqlite3.Connection, checkout_id: int) -> dict[str, object]:
    return hire_common.get_hire(
        conn,
        _SPEC,
        _CHECKOUT_SELECT,
        checkout_id,
        alias="co",
        field="checkout_id",
        minimum_hours=None,
    )


def list_checkouts(
    conn: sqlite3.Connection,
    *,
    cart_id: int = 0,
    customer_id: int = 0,
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    return hire_common.list_hires(
        conn,
        _SPEC,
        _CHECKOUT_SELECT,
        alias="co",
        order_column="checked_out_at",
        item_id=cart_id,
        customer_id=customer_id,
        status=status,
        statuses=CHECKOUT_STATUSES,
        limit=limit,
        minimum_hours=None,
    )


def return_cart(
    conn: sqlite3.Connection, actor: str, checkout_id: int, *, returned_at: str = ""
) -> dict[str, object]:
    """Take a cart back; it returns to the rack as available."""
    end = hire_common.moment(returned_at, "returned_at")
    with store.write_transaction(conn):
        current = get_checkout(conn, checkout_id)
        store.require_state(
            current,
            "out",
            "invalid_checkout_transition",
            "cart_checkout",
            checkout_id,
            "returned",
        )
        hire_common.return_minutes(
            current, end, start_column="checked_out_at", error_code="returned_before_checkout"
        )
        hire_common.close_hire(
            conn,
            actor,
            _SPEC,
            current,
            checkout_id,
            target="returned",
            action="return",
            audit_detail=f"cart {current['cart_code']} back at {hire_common.stamp(end)}",
            returned_stamp=hire_common.stamp(end),
            fleet_status="available",
        )
    return get_checkout(conn, checkout_id)


def mark_lost(conn: sqlite3.Connection, actor: str, checkout_id: int) -> dict[str, object]:
    """Write off a cart that never came back; the cart is retired."""
    hire_common.mark_lost(
        conn,
        actor,
        _SPEC,
        _CHECKOUT_SELECT,
        checkout_id,
        alias="co",
        field="checkout_id",
        code_key="cart_code",
        audit_detail="cart {code} lost; retired from the fleet",
        minimum_hours=None,
    )
    return get_checkout(conn, checkout_id)


def overdue_checkouts(
    conn: sqlite3.Connection, now: datetime | None = None
) -> list[dict[str, object]]:
    """Checkouts out more than four hours; exactly four is not overdue."""
    return hire_common.overdue_hires(
        conn,
        _SPEC,
        _CHECKOUT_SELECT,
        alias="co",
        now=now,
        after=OVERDUE_AFTER,
        minimum_hours=None,
    )


def carts_report(conn: sqlite3.Connection, now: datetime | None = None) -> dict[str, object]:
    """Fleet counts, utilisation, and overdue checkouts."""
    moment = hire_common.now_minute(now)
    by_status = hire_common.status_counts(conn, "carts", CART_STATUSES)
    working = hire_common.working_fleet(by_status)
    in_use = by_status["in_use"]
    return {
        "as_of": hire_common.stamp(moment),
        "carts_by_status": by_status,
        "checkouts_by_status": hire_common.status_counts(conn, "cart_checkouts", CHECKOUT_STATUSES),
        "total_carts": sum(by_status.values()),
        "working_fleet": working,
        "carts_in_use": in_use,
        "utilisation_basis_points": hire_common.utilisation_basis_points(in_use, working),
        "overdue_checkouts": len(overdue_checkouts(conn, moment)),
    }
