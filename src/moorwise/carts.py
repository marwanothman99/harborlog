"""Dock carts: the hand carts customers borrow to move gear along the dock.

A cart is either on the rack (``available``), out with a customer
(``in_use``), in the workshop (``maintenance``), or gone from the fleet
(``retired``). ``in_use`` is never set by hand: checking a cart out moves
it there, returning it puts it back to ``available``, and marking a
checkout ``lost`` retires the cart, since a cart that never came back is
no longer part of the fleet. Manual status changes are therefore refused
while a cart is out.

A checkout still ``out`` more than four hours after it left is overdue;
exactly four hours is not, so the boundary is strict.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone

from moorwise import store, validate
from moorwise.crew import parse_datetime
from moorwise.errors import ConflictError, StateError, ValidationError
from moorwise.registry import get_customer

CART_STATUSES = ("available", "in_use", "maintenance", "retired")
# in_use is reached only through a checkout, never set by hand.
MANUAL_CART_STATUSES = ("available", "maintenance", "retired")
CHECKOUT_STATUSES = ("out", "returned", "lost")
OVERDUE_AFTER = timedelta(hours=4)
_DATETIME_FORMAT = "%Y-%m-%dT%H:%M"

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS carts (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'in_use', 'maintenance', 'retired')),
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS cart_checkouts (
    id INTEGER PRIMARY KEY,
    cart_id INTEGER NOT NULL REFERENCES carts(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    checked_out_at TEXT NOT NULL,
    returned_at TEXT,
    status TEXT NOT NULL DEFAULT 'out'
        CHECK (status IN ('out', 'returned', 'lost')),
    created_at TEXT NOT NULL,
    CHECK ((status = 'returned') = (returned_at IS NOT NULL)),
    CHECK (returned_at IS NULL OR returned_at >= checked_out_at)
);
CREATE UNIQUE INDEX IF NOT EXISTS cart_checkouts_one_out_per_cart
    ON cart_checkouts (cart_id) WHERE status = 'out';
CREATE INDEX IF NOT EXISTS cart_checkouts_status_out
    ON cart_checkouts (status, checked_out_at);
CREATE INDEX IF NOT EXISTS cart_checkouts_customer_status
    ON cart_checkouts (customer_id, status, checked_out_at);
"""


def _stamp(moment: datetime) -> str:
    return moment.strftime(_DATETIME_FORMAT)


def _now(now: datetime | None) -> datetime:
    moment = now if now is not None else datetime.now(timezone.utc).replace(tzinfo=None)
    return moment.replace(second=0, microsecond=0)


def _moment(value: str, field: str) -> datetime:
    return parse_datetime(value, field) if value else _now(None)


def create_cart(conn: sqlite3.Connection, actor: str, *, code: str) -> dict[str, object]:
    clean_code = validate.require_code(code, "code")
    with store.write_transaction(conn):
        # store.require_unique's allowlist does not cover this table yet.
        clash = store.fetch_first(conn, "SELECT id FROM carts WHERE code = ?", (clean_code,))
        if clash is not None:
            raise ConflictError(
                "duplicate_cart_code",
                f"code {clean_code} already exists in carts",
            )
        cart_id = store.insert_row(
            conn,
            "INSERT INTO carts (code, status, created_at) VALUES (?, 'available', ?)",
            (clean_code, store.utc_now()),
        )
        store.audit(conn, actor, "create", "cart", cart_id, clean_code)
    return get_cart(conn, cart_id)


def get_cart(conn: sqlite3.Connection, cart_id: int) -> dict[str, object]:
    return store.fetch_by_id(conn, "SELECT * FROM carts WHERE id = ?", cart_id, "cart_id", "cart")


def list_carts(
    conn: sqlite3.Connection,
    *,
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", CART_STATUSES))
    return store.fetch_all(
        conn,
        "SELECT * FROM carts WHERE (? = '' OR status = ?) ORDER BY code LIMIT ?",
        (status, status, limit),
    )


def set_cart_status(
    conn: sqlite3.Connection,
    actor: str,
    cart_id: int,
    status: str,
) -> dict[str, object]:
    """Move a cart in/out of service by hand; refused while it is out.

    ``in_use`` is not a manual target: only a checkout puts a cart there,
    and only returning (or losing) that checkout takes it out again.
    """
    validate.require_choice(status, "status", MANUAL_CART_STATUSES)
    with store.write_transaction(conn):
        cart = get_cart(conn, cart_id)
        if cart["status"] == "in_use":
            raise StateError(
                "cart_in_use",
                f"cart {cart['code']} is out with a customer; " "return or lose the checkout first",
            )
        conn.execute("UPDATE carts SET status = ? WHERE id = ?", (status, cart_id))
        store.audit(conn, actor, "status", "cart", cart_id, status)
    return get_cart(conn, cart_id)


def checkout_cart(
    conn: sqlite3.Connection,
    actor: str,
    *,
    cart_id: int,
    customer_id: int,
    checked_out_at: str = "",
) -> dict[str, object]:
    """Lend an available cart to an active customer.

    ``checked_out_at`` defaults to the current UTC minute. The cart moves
    to ``in_use`` in the same transaction, so it cannot be lent twice.
    """
    start = _moment(checked_out_at, "checked_out_at")
    with store.write_transaction(conn):
        cart = get_cart(conn, cart_id)
        customer = get_customer(conn, customer_id)
        store.require_state(customer, "active", "customer_not_active", "customer", customer_id)
        store.require_state(cart, "available", "cart_not_available", "cart", cart["code"])
        checkout_id = store.insert_row(
            conn,
            "INSERT INTO cart_checkouts (cart_id, customer_id, checked_out_at, "
            "returned_at, status, created_at) VALUES (?, ?, ?, NULL, 'out', ?)",
            (cart_id, customer_id, _stamp(start), store.utc_now()),
        )
        conn.execute("UPDATE carts SET status = 'in_use' WHERE id = ?", (cart_id,))
        store.audit(
            conn,
            actor,
            "checkout",
            "cart_checkout",
            checkout_id,
            f"cart {cart['code']} to customer {customer_id} at {_stamp(start)}",
        )
    return get_checkout(conn, checkout_id)


_CHECKOUT_SELECT = (
    "SELECT co.*, ct.code AS cart_code, c.name AS customer_name "
    "FROM cart_checkouts co "
    "JOIN carts ct ON ct.id = co.cart_id "
    "JOIN customers c ON c.id = co.customer_id "
)


def _with_duration(checkout: dict[str, object]) -> dict[str, object]:
    returned_at = checkout["returned_at"]
    if returned_at is None:
        checkout["duration_minutes"] = None
    else:
        start = parse_datetime(str(checkout["checked_out_at"]), "checked_out_at")
        end = parse_datetime(str(returned_at), "returned_at")
        checkout["duration_minutes"] = int((end - start).total_seconds()) // 60
    return checkout


def get_checkout(conn: sqlite3.Connection, checkout_id: int) -> dict[str, object]:
    return _with_duration(
        store.fetch_by_id(
            conn,
            _CHECKOUT_SELECT + "WHERE co.id = ?",
            checkout_id,
            "checkout_id",
            "cart_checkout",
        )
    )


def list_checkouts(
    conn: sqlite3.Connection,
    *,
    cart_id: int = 0,
    customer_id: int = 0,
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", CHECKOUT_STATUSES))
    rows = store.fetch_all(
        conn,
        _CHECKOUT_SELECT + "WHERE (? = 0 OR co.cart_id = ?) "
        "AND (? = 0 OR co.customer_id = ?) AND (? = '' OR co.status = ?) "
        "ORDER BY co.checked_out_at, co.id LIMIT ?",
        (cart_id, cart_id, customer_id, customer_id, status, status, limit),
    )
    return [_with_duration(row) for row in rows]


def return_cart(
    conn: sqlite3.Connection,
    actor: str,
    checkout_id: int,
    *,
    returned_at: str = "",
) -> dict[str, object]:
    """Take a cart back; it returns to the rack as ``available``.

    ``returned_at`` defaults to the current UTC minute and may not
    predate the checkout.
    """
    end = _moment(returned_at, "returned_at")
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
        start = parse_datetime(str(current["checked_out_at"]), "checked_out_at")
        if end < start:
            raise ValidationError(
                "returned_before_checkout",
                f"returned_at {_stamp(end)} is before checked_out_at {_stamp(start)}",
            )
        conn.execute(
            "UPDATE cart_checkouts SET status = 'returned', returned_at = ? WHERE id = ?",
            (_stamp(end), checkout_id),
        )
        conn.execute(
            "UPDATE carts SET status = 'available' WHERE id = ?",
            (store.as_int(current["cart_id"]),),
        )
        store.audit(
            conn,
            actor,
            "return",
            "cart_checkout",
            checkout_id,
            f"cart {current['cart_code']} back at {_stamp(end)}",
        )
    return get_checkout(conn, checkout_id)


def mark_lost(conn: sqlite3.Connection, actor: str, checkout_id: int) -> dict[str, object]:
    """Write off a cart that never came back; the cart is retired."""
    with store.write_transaction(conn):
        current = get_checkout(conn, checkout_id)
        store.require_state(
            current,
            "out",
            "invalid_checkout_transition",
            "cart_checkout",
            checkout_id,
            "lost",
        )
        conn.execute("UPDATE cart_checkouts SET status = 'lost' WHERE id = ?", (checkout_id,))
        conn.execute(
            "UPDATE carts SET status = 'retired' WHERE id = ?",
            (store.as_int(current["cart_id"]),),
        )
        store.audit(
            conn,
            actor,
            "lost",
            "cart_checkout",
            checkout_id,
            f"cart {current['cart_code']} lost; retired from the fleet",
        )
    return get_checkout(conn, checkout_id)


def overdue_checkouts(
    conn: sqlite3.Connection,
    now: datetime | None = None,
) -> list[dict[str, object]]:
    """Checkouts still out more than four hours after they left.

    Exactly four hours out is not overdue yet. Oldest checkout first,
    each row carrying how long it has been out and by how much it is
    past the limit, in whole minutes.
    """
    moment = _now(now)
    rows = store.fetch_all(
        conn,
        _CHECKOUT_SELECT + "WHERE co.status = 'out' AND co.checked_out_at < ? "
        "ORDER BY co.checked_out_at, co.id",
        (_stamp(moment - OVERDUE_AFTER),),
    )
    overdue: list[dict[str, object]] = []
    for row in rows:
        start = parse_datetime(str(row["checked_out_at"]), "checked_out_at")
        minutes_out = int((moment - start).total_seconds()) // 60
        row["minutes_out"] = minutes_out
        row["overdue_by_minutes"] = minutes_out - int(OVERDUE_AFTER.total_seconds()) // 60
        overdue.append(_with_duration(row))
    return overdue


def carts_report(conn: sqlite3.Connection, now: datetime | None = None) -> dict[str, object]:
    """Fleet counts, utilisation, and overdue checkouts.

    Utilisation is the share of the working fleet (every cart not
    retired, including ones in maintenance) currently out, floored to
    basis points; it is ``None`` when the working fleet is empty rather
    than a fabricated rate.
    """
    moment = _now(now)
    carts_by_status = store.grouped_counts(
        conn,
        "SELECT status, COUNT(*) FROM carts GROUP BY status",
        CART_STATUSES,
    )
    checkouts_by_status = store.grouped_counts(
        conn,
        "SELECT status, COUNT(*) FROM cart_checkouts GROUP BY status",
        CHECKOUT_STATUSES,
    )
    working_fleet = sum(count for status, count in carts_by_status.items() if status != "retired")
    in_use = carts_by_status["in_use"]
    return {
        "as_of": _stamp(moment),
        "carts_by_status": carts_by_status,
        "checkouts_by_status": checkouts_by_status,
        "total_carts": sum(carts_by_status.values()),
        "working_fleet": working_fleet,
        "carts_in_use": in_use,
        "utilisation_basis_points": (in_use * 10000 // working_fleet if working_fleet else None),
        "overdue_checkouts": len(overdue_checkouts(conn, moment)),
    }
