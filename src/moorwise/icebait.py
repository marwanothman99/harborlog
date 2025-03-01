"""Ice and bait sales: perishable stock held in dated batches.

Ice melts and bait spoils, so stock is never a single counter: every
delivery is a batch with its own received and expiry dates, and a sale
draws from the earliest-expiring sellable batches first (FIFO), so the
stock closest to spoiling leaves first. A batch is sellable through its
expiry date inclusive; expired units never sell, are swept to
``expired`` by :func:`expire_batches`, and stay on the books until then
so spoilage is visible rather than silently vanishing.

A sale is a basket of ``(item_id, quantity)`` lines rung up in one
transaction: every line is checked against unexpired stock before
anything is written, so a short line refuses the whole basket. The
unit price is snapshotted onto each allocation line, so repricing an
item never rewrites a past sale. A refund returns every unit to the
batch it came from exactly once; returned units in a batch that has
since expired are back on the books but still cannot sell.

Walk-in sales carry no customer and cannot be invoiced; a named
customer must be active, and their completed sale invoices once.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from moorwise import store, validate
from moorwise.errors import ConflictError, NotFoundError, StateError, ValidationError

ITEM_KINDS = ("ice", "bait")
ITEM_STATUSES = ("active", "discontinued")
BATCH_STATUSES = ("active", "expired", "discarded")

_ITEM_SELECT = (
    "SELECT i.*, "
    "(SELECT COALESCE(SUM(quantity_remaining), 0) FROM bait_batches b "
    "WHERE b.item_id = i.id AND b.status = 'active' AND b.expires_on >= ?) "
    "AS on_hand, "
    "(SELECT COALESCE(SUM(quantity_remaining), 0) FROM bait_batches b "
    "WHERE b.item_id = i.id AND b.status != 'discarded' AND b.expires_on < ?) "
    "AS expired_units "
    "FROM bait_items i"
)


def _require_int(value: int, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValidationError("invalid_integer", f"{field} must be an integer")
    return value


def _item(row: dict[str, object]) -> dict[str, object]:
    row["low_stock"] = store.as_int(row["on_hand"]) <= store.as_int(row["reorder_level"])
    return row


def _batch(row: dict[str, object], as_of: date) -> dict[str, object]:
    row["expired"] = row["status"] != "discarded" and str(row["expires_on"]) < as_of.isoformat()
    row["days_to_expiry"] = (date.fromisoformat(str(row["expires_on"])) - as_of).days
    return row


def create_item(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    name: str,
    kind: str,
    unit: str,
    price_cents: int,
    reorder_level: int = 0,
) -> dict[str, object]:
    """Stock a new ice or bait item; codes are upper-case and unique."""
    clean_code = validate.require_code(code, "code").upper()
    clean_name = validate.require_text(name, "name")
    clean_kind = validate.require_choice(kind, "kind", ITEM_KINDS)
    clean_unit = validate.require_text(unit, "unit", max_length=40)
    price = validate.require_non_negative(_require_int(price_cents, "price_cents"), "price_cents")
    reorder = validate.require_non_negative(
        _require_int(reorder_level, "reorder_level"), "reorder_level"
    )
    with store.write_transaction(conn):
        clash = store.fetch_first(conn, "SELECT id FROM bait_items WHERE code = ?", (clean_code,))
        if clash is not None:
            raise ConflictError(
                "duplicate_bait_item_code", f"code {clean_code} already exists in bait_items"
            )
        item_id = store.insert_row(
            conn,
            "INSERT INTO bait_items (code, name, kind, unit, price_cents, "
            "reorder_level, status, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, 'active', ?)",
            (
                clean_code,
                clean_name,
                clean_kind,
                clean_unit,
                price,
                reorder,
                store.utc_now(),
            ),
        )
        store.audit(conn, actor, "create", "bait_item", item_id, clean_code)
    return get_item(conn, item_id)


def get_item(
    conn: sqlite3.Connection, item_id: int, *, as_of: date | None = None
) -> dict[str, object]:
    """One item with sellable and expired units as of a date."""
    day = (as_of or date.today()).isoformat()
    checked = validate.require_positive(_require_int(item_id, "item_id"), "item_id")
    row = store.fetch_first(conn, _ITEM_SELECT + " WHERE i.id = ?", (day, day, checked))
    if row is None:
        raise NotFoundError("bait_item_not_found", f"bait item {checked} does not exist")
    return _item(dict(row))


def list_items(
    conn: sqlite3.Connection,
    *,
    kind: str = "",
    status: str = "",
    limit: int = 500,
    as_of: date | None = None,
) -> list[dict[str, object]]:
    """Items in code order, optionally filtered by kind and status."""
    store.require_list_options(limit, (kind, "kind", ITEM_KINDS), (status, "status", ITEM_STATUSES))
    day = (as_of or date.today()).isoformat()
    rows = store.fetch_all(
        conn,
        _ITEM_SELECT + " WHERE (? = '' OR i.kind = ?) AND (? = '' OR i.status = ?) "
        "ORDER BY i.code, i.id LIMIT ?",
        (day, day, kind, kind, status, status, limit),
    )
    return [_item(row) for row in rows]


def set_item_status(
    conn: sqlite3.Connection, actor: str, item_id: int, status: str
) -> dict[str, object]:
    """Discontinue an item, or return it to active sale."""
    validate.require_choice(status, "status", ITEM_STATUSES)
    with store.write_transaction(conn):
        item = get_item(conn, item_id)
        if item["status"] == status:
            raise StateError(
                "bait_item_status_unchanged", f"bait item {item_id} is already {status}"
            )
        conn.execute("UPDATE bait_items SET status = ? WHERE id = ?", (status, item_id))
        store.audit(conn, actor, "status", "bait_item", item_id, status)
    return get_item(conn, item_id)


def set_price(
    conn: sqlite3.Connection, actor: str, item_id: int, price_cents: int
) -> dict[str, object]:
    """Reprice an item; past sale lines keep their snapshot."""
    price = validate.require_non_negative(_require_int(price_cents, "price_cents"), "price_cents")
    with store.write_transaction(conn):
        get_item(conn, item_id)
        conn.execute("UPDATE bait_items SET price_cents = ? WHERE id = ?", (price, item_id))
        store.audit(conn, actor, "price", "bait_item", item_id, str(price))
    return get_item(conn, item_id)


def receive_batch(
    conn: sqlite3.Connection,
    actor: str,
    *,
    item_id: int,
    batch_code: str,
    quantity: int,
    received_on: str,
    expires_on: str,
    cost_cents: int = 0,
) -> dict[str, object]:
    """Receive one dated delivery of an active item into stock."""
    clean_code = validate.require_code(batch_code, "batch_code").upper()
    amount = validate.require_positive(_require_int(quantity, "quantity"), "quantity")
    received = validate.parse_date(received_on, "received_on")
    expires = validate.parse_date(expires_on, "expires_on")
    if expires < received:
        raise ValidationError(
            "batch_expires_before_received",
            f"batch expires {expires_on} before it is received {received_on}",
        )
    cost = validate.require_non_negative(_require_int(cost_cents, "cost_cents"), "cost_cents")
    with store.write_transaction(conn):
        item = get_item(conn, item_id, as_of=received)
        store.require_state(item, "active", "bait_item_discontinued", "bait item", item_id)
        clash = store.fetch_first(
            conn,
            "SELECT id FROM bait_batches WHERE item_id = ? AND batch_code = ?",
            (item_id, clean_code),
        )
        if clash is not None:
            raise ConflictError(
                "duplicate_batch_code",
                f"batch {clean_code} already exists for bait item {item_id}",
            )
        batch_id = store.insert_row(
            conn,
            "INSERT INTO bait_batches (item_id, batch_code, quantity_received, "
            "quantity_remaining, received_on, expires_on, cost_cents, status, "
            "created_at) VALUES (?, ?, ?, ?, ?, ?, ?, 'active', ?)",
            (
                item_id,
                clean_code,
                amount,
                amount,
                received.isoformat(),
                expires.isoformat(),
                cost,
                store.utc_now(),
            ),
        )
        store.audit(conn, actor, "receive", "bait_batch", batch_id, f"{clean_code} +{amount}")
    return get_batch(conn, batch_id, as_of=received)


def get_batch(
    conn: sqlite3.Connection, batch_id: int, *, as_of: date | None = None
) -> dict[str, object]:
    """One batch with its item named and expiry state computed."""
    row = store.fetch_by_id(
        conn,
        "SELECT b.*, i.code AS item_code, i.name AS item_name, i.kind AS kind, "
        "i.unit AS unit FROM bait_batches b JOIN bait_items i ON i.id = b.item_id "
        "WHERE b.id = ?",
        batch_id,
        "batch_id",
        "bait_batch",
    )
    return _batch(row, as_of or date.today())


def list_batches(
    conn: sqlite3.Connection,
    *,
    item_id: int = 0,
    status: str = "",
    limit: int = 500,
    as_of: date | None = None,
) -> list[dict[str, object]]:
    """Batches earliest expiry first, optionally filtered."""
    store.require_list_options(limit, (status, "status", BATCH_STATUSES))
    rows = store.fetch_all(
        conn,
        "SELECT b.*, i.code AS item_code, i.name AS item_name, i.kind AS kind, "
        "i.unit AS unit FROM bait_batches b JOIN bait_items i ON i.id = b.item_id "
        "WHERE (? = 0 OR b.item_id = ?) AND (? = '' OR b.status = ?) "
        "ORDER BY b.expires_on, b.received_on, b.id LIMIT ?",
        (item_id, item_id, status, status, limit),
    )
    day = as_of or date.today()
    return [_batch(row, day) for row in rows]


def expire_batches(
    conn: sqlite3.Connection, actor: str, *, as_of: date | None = None
) -> dict[str, object]:
    """Sweep batches past expiry to ``expired``, auditing each one.

    Idempotent: a batch already swept is not swept or audited again,
    and a batch expiring today is still sellable today.
    """
    day = as_of or date.today()
    with store.write_transaction(conn):
        stale = store.fetch_all(
            conn,
            "SELECT id, quantity_remaining FROM bait_batches "
            "WHERE status = 'active' AND expires_on < ? ORDER BY id",
            (day.isoformat(),),
        )
        units = 0
        for batch in stale:
            batch_id = store.as_int(batch["id"])
            units += store.as_int(batch["quantity_remaining"])
            conn.execute("UPDATE bait_batches SET status = 'expired' WHERE id = ?", (batch_id,))
            store.audit(
                conn,
                actor,
                "expire",
                "bait_batch",
                batch_id,
                str(batch["quantity_remaining"]),
            )
    return {
        "as_of": day.isoformat(),
        "batches_expired": len(stale),
        "units_expired": units,
    }


def discard_batch(
    conn: sqlite3.Connection, actor: str, batch_id: int, *, reason: str = ""
) -> dict[str, object]:
    """Write off a batch's remaining units, e.g. melted or spoiled early."""
    clean_reason = validate.require_text(reason, "reason") if reason else ""
    with store.write_transaction(conn):
        batch = get_batch(conn, batch_id)
        if batch["status"] == "discarded":
            raise StateError(
                "batch_already_discarded", f"bait batch {batch_id} is already discarded"
            )
        remaining = store.as_int(batch["quantity_remaining"])
        conn.execute(
            "UPDATE bait_batches SET status = 'discarded', quantity_remaining = 0 " "WHERE id = ?",
            (batch_id,),
        )
        detail = f"{remaining} written off"
        if clean_reason:
            detail = f"{detail}: {clean_reason}"
        store.audit(conn, actor, "discard", "bait_batch", batch_id, detail)
    return get_batch(conn, batch_id)
