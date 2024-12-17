"""Boat shows and exhibitor stands.

A show runs over an inclusive date range: a one-day show starts and
ends on the same day. Stands are reserved first and then confirmed;
only a confirmed stand can be invoiced, exactly once, as a
single-line draft invoice to its customer. A stand with no customer
record can be reserved and confirmed (an exhibitor who has not been
set up as a customer yet) but cannot be invoiced until it has one --
there is nowhere for the invoice to go, and guessing would bill the
wrong account. A zero-price stand (a sponsor's courtesy stand, say)
confirms normally but is refused at invoicing rather than raising a
zero invoice.

Stand codes are unique within a show, cancelled stands included:
the code names a physical pitch on the show plan, so reissuing it
mid-show would make the plan, signage, and paperwork ambiguous.
Codes are normalised to upper case so ``a1`` cannot slip past the
uniqueness rule as a second spelling of ``A1``.

Reserving or confirming after the show has ended is refused;
cancelling and invoicing afterwards are allowed, since paperwork
and billing routinely finish after the gates close.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

from moorwise import billing, store, validate
from moorwise.errors import StateError, ValidationError
from moorwise.registry import get_customer

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS boat_shows (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    starts_on TEXT NOT NULL,
    ends_on TEXT NOT NULL,
    created_at TEXT NOT NULL,
    CHECK (ends_on >= starts_on)
);
CREATE TABLE IF NOT EXISTS exhibitor_stands (
    id INTEGER PRIMARY KEY,
    show_id INTEGER NOT NULL REFERENCES boat_shows(id),
    exhibitor TEXT NOT NULL,
    stand_code TEXT NOT NULL,
    area_m2 INTEGER NOT NULL CHECK (area_m2 > 0),
    price_cents INTEGER NOT NULL CHECK (price_cents >= 0),
    status TEXT NOT NULL DEFAULT 'reserved'
        CHECK (status IN ('reserved', 'confirmed', 'cancelled')),
    invoice_id INTEGER REFERENCES invoices(id),
    customer_id INTEGER REFERENCES customers(id),
    created_at TEXT NOT NULL,
    UNIQUE (show_id, stand_code),
    CHECK (invoice_id IS NULL OR status = 'confirmed')
);
CREATE INDEX IF NOT EXISTS exhibitor_stands_show_status
    ON exhibitor_stands (show_id, status);
CREATE INDEX IF NOT EXISTS exhibitor_stands_customer_status
    ON exhibitor_stands (customer_id, status);
CREATE INDEX IF NOT EXISTS boat_shows_starts_on
    ON boat_shows (starts_on);
"""

STAND_STATUSES = ("reserved", "confirmed", "cancelled")

_STAND_SELECT = (
    "SELECT s.*, b.name AS show_name, b.starts_on AS show_starts_on, "
    "b.ends_on AS show_ends_on, c.name AS customer_name "
    "FROM exhibitor_stands s JOIN boat_shows b ON b.id = s.show_id "
    "LEFT JOIN customers c ON c.id = s.customer_id"
)


def _require_int(value: int, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValidationError("invalid_integer", f"{field} must be an integer")
    return value


def _require_today(today: date | None) -> date:
    if today is None:
        return date.today()
    if isinstance(today, datetime) or not isinstance(today, date):
        raise ValidationError("invalid_date", "today must be a date (YYYY-MM-DD)")
    return today


def _require_show_not_ended(show: dict[str, object], today: date) -> None:
    if today.isoformat() > str(show["ends_on"]):
        raise StateError(
            "boat_show_ended",
            f"boat_show {show['id']} ended on {show['ends_on']}",
        )


def create_show(
    conn: sqlite3.Connection,
    actor: str,
    *,
    name: str,
    starts_on: str,
    ends_on: str,
) -> dict[str, object]:
    """Create a show over an inclusive range; one-day shows are allowed."""
    clean_name = validate.require_text(name, "name")
    starts = validate.parse_date(starts_on, "starts_on")
    ends = validate.parse_date(ends_on, "ends_on")
    if ends < starts:
        raise ValidationError(
            "invalid_interval",
            f"ends_on {ends.isoformat()} is before starts_on {starts.isoformat()}",
        )
    with store.write_transaction(conn):
        show_id = store.insert_row(
            conn,
            "INSERT INTO boat_shows (name, starts_on, ends_on, created_at) " "VALUES (?, ?, ?, ?)",
            (clean_name, starts.isoformat(), ends.isoformat(), store.utc_now()),
        )
        store.audit(
            conn,
            actor,
            "create",
            "boat_show",
            show_id,
            f"{clean_name} {starts.isoformat()} to {ends.isoformat()}",
        )
    return get_show(conn, show_id)


def get_show(conn: sqlite3.Connection, show_id: int) -> dict[str, object]:
    return store.fetch_by_id(
        conn, "SELECT * FROM boat_shows WHERE id = ?", show_id, "show_id", "boat_show"
    )


def list_shows(conn: sqlite3.Connection, *, limit: int = 500) -> list[dict[str, object]]:
    store.require_list_options(limit)
    return store.fetch_all(
        conn,
        "SELECT * FROM boat_shows ORDER BY starts_on, id LIMIT ?",
        (limit,),
    )


def reserve_stand(
    conn: sqlite3.Connection,
    actor: str,
    *,
    show_id: int,
    exhibitor: str,
    stand_code: str,
    area_m2: int,
    price_cents: int,
    customer_id: int = 0,
    today: date | None = None,
) -> dict[str, object]:
    """Reserve one stand code at a show that has not ended.

    ``customer_id`` 0 means no customer record yet; a named customer
    must exist and be active, since they are who will be billed.
    """
    clean_exhibitor = validate.require_text(exhibitor, "exhibitor")
    clean_code = validate.require_code(stand_code, "stand_code").upper()
    area = validate.require_positive(_require_int(area_m2, "area_m2"), "area_m2")
    price = validate.require_non_negative(_require_int(price_cents, "price_cents"), "price_cents")
    _require_int(customer_id, "customer_id")
    if customer_id < 0:
        raise ValidationError("negative_value", "customer_id must not be negative")
    checked_today = _require_today(today)
    with store.write_transaction(conn):
        show = get_show(conn, show_id)
        _require_show_not_ended(show, checked_today)
        if customer_id:
            customer = get_customer(conn, customer_id)
            store.require_state(customer, "active", "customer_not_active", "customer", customer_id)
        store.require_no_clash(
            conn,
            "SELECT id FROM exhibitor_stands WHERE show_id = ? AND stand_code = ?",
            (show_id, clean_code),
            "duplicate_stand_code",
            f"stand {clean_code} already exists at boat_show {show_id} (stand {{clash}})",
        )
        stand_id = store.insert_row(
            conn,
            "INSERT INTO exhibitor_stands (show_id, exhibitor, stand_code, area_m2, "
            "price_cents, status, invoice_id, customer_id, created_at) "
            "VALUES (?, ?, ?, ?, ?, 'reserved', NULL, ?, ?)",
            (
                show_id,
                clean_exhibitor,
                clean_code,
                area,
                price,
                customer_id or None,
                store.utc_now(),
            ),
        )
        store.audit(
            conn,
            actor,
            "reserve",
            "exhibitor_stand",
            stand_id,
            f"{clean_code} {clean_exhibitor} at {show['name']}",
        )
    return get_stand(conn, stand_id)


def get_stand(conn: sqlite3.Connection, stand_id: int) -> dict[str, object]:
    return store.fetch_by_id(
        conn, _STAND_SELECT + " WHERE s.id = ?", stand_id, "stand_id", "exhibitor_stand"
    )


def list_stands(
    conn: sqlite3.Connection,
    *,
    show_id: int = 0,
    customer_id: int = 0,
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", STAND_STATUSES))
    return store.fetch_all(
        conn,
        _STAND_SELECT + " WHERE (? = 0 OR s.show_id = ?) "
        "AND (? = 0 OR s.customer_id = ?) AND (? = '' OR s.status = ?) "
        "ORDER BY s.show_id, s.stand_code, s.id LIMIT ?",
        (show_id, show_id, customer_id, customer_id, status, status, limit),
    )


def confirm_stand(
    conn: sqlite3.Connection,
    actor: str,
    stand_id: int,
    *,
    today: date | None = None,
) -> dict[str, object]:
    """Confirm a reserved stand; only confirmed stands can be invoiced."""
    checked_today = _require_today(today)
    with store.write_transaction(conn):
        stand = get_stand(conn, stand_id)
        store.require_state(
            stand,
            "reserved",
            "invalid_exhibitor_stand_transition",
            "exhibitor_stand",
            stand_id,
            "confirmed",
        )
        _require_show_not_ended(
            {"id": stand["show_id"], "ends_on": stand["show_ends_on"]}, checked_today
        )
        # store.set_status's allowlist does not cover this table yet.
        conn.execute("UPDATE exhibitor_stands SET status = 'confirmed' WHERE id = ?", (stand_id,))
        store.audit(conn, actor, "confirm", "exhibitor_stand", stand_id)
    return get_stand(conn, stand_id)


def cancel_stand(conn: sqlite3.Connection, actor: str, stand_id: int) -> dict[str, object]:
    """Cancel a reserved or confirmed stand that has not been invoiced."""
    with store.write_transaction(conn):
        stand = get_stand(conn, stand_id)
        store.require_state(
            stand,
            ("reserved", "confirmed"),
            "invalid_exhibitor_stand_transition",
            "exhibitor_stand",
            stand_id,
            "cancelled",
        )
        if stand["invoice_id"] is not None:
            raise StateError(
                "exhibitor_stand_invoiced",
                f"exhibitor_stand {stand_id} was invoiced as invoice "
                f"{stand['invoice_id']} and cannot be cancelled",
            )
        conn.execute("UPDATE exhibitor_stands SET status = 'cancelled' WHERE id = ?", (stand_id,))
        store.audit(conn, actor, "cancel", "exhibitor_stand", stand_id)
    return get_stand(conn, stand_id)


def invoice_stand(
    conn: sqlite3.Connection, actor: str, *, stand_id: int, due_date: str
) -> dict[str, object]:
    """Invoice a confirmed stand once, at its booked price, as a draft."""
    validate.parse_date(due_date, "due_date")
    with store.write_transaction(conn):
        stand = get_stand(conn, stand_id)
        store.require_state(
            stand, "confirmed", "exhibitor_stand_not_confirmed", "exhibitor_stand", stand_id
        )
        # The link column is invoice_id, so store.require_not_invoiced
        # (which reads invoiced_invoice_id) does not apply here.
        if stand["invoice_id"] is not None:
            raise StateError(
                "exhibitor_stand_already_invoiced",
                f"exhibitor_stand {stand_id} was already invoiced as "
                f"invoice {stand['invoice_id']}",
            )
        if stand["customer_id"] is None:
            raise StateError(
                "exhibitor_stand_has_no_customer",
                f"exhibitor_stand {stand_id} has no customer to invoice",
            )
        price = store.as_int(stand["price_cents"])
        if price == 0:
            raise StateError("no_stand_fee", f"exhibitor_stand {stand_id} has a zero price")
        invoice = billing.create_invoice(
            conn,
            actor,
            customer_id=store.as_int(stand["customer_id"]),
            due_date=due_date,
            lines=[
                (
                    f"Boat show stand {stand['stand_code']} {stand['show_name']} "
                    f"{stand['show_starts_on']} to {stand['show_ends_on']}",
                    1,
                    price,
                )
            ],
        )
        invoice_id = store.as_int(invoice["id"])
        conn.execute(
            "UPDATE exhibitor_stands SET invoice_id = ? WHERE id = ?",
            (invoice_id, stand_id),
        )
        store.audit(conn, actor, "invoice", "exhibitor_stand", stand_id, f"invoice {invoice_id}")
    return get_stand(conn, stand_id)


def _stand_totals(conn: sqlite3.Connection, show_id: int) -> dict[str, object]:
    """Occupancy and revenue over one show, or every show when 0.

    Occupancy counts reserved and confirmed stands (and their area)
    against every stand on the plan, cancelled included, since a
    cancelled pitch is space the show failed to sell. Invoiced
    revenue is summed from the invoice lines stands link to, so it
    reflects what was billed; reserved and confirmed-uninvoiced
    figures use booked prices as pipeline.
    """
    stands_by_status = store.grouped_counts(
        conn,
        "SELECT status, COUNT(*) FROM exhibitor_stands "
        "WHERE (? = 0 OR show_id = ?) GROUP BY status",
        STAND_STATUSES,
        (show_id, show_id),
    )
    totals = store.fetch_all(
        conn,
        "SELECT COUNT(*) AS stands, "
        "COALESCE(SUM(area_m2), 0) AS total_area_m2, "
        "COALESCE(SUM(CASE WHEN status IN ('reserved', 'confirmed') "
        "THEN area_m2 ELSE 0 END), 0) AS occupied_area_m2, "
        "COALESCE(SUM(CASE WHEN status = 'reserved' "
        "THEN price_cents ELSE 0 END), 0) AS reserved_cents, "
        "COALESCE(SUM(CASE WHEN status = 'confirmed' AND invoice_id IS NULL "
        "THEN 1 ELSE 0 END), 0) AS uninvoiced_confirmed_stands, "
        "COALESCE(SUM(CASE WHEN status = 'confirmed' AND invoice_id IS NULL "
        "THEN price_cents ELSE 0 END), 0) AS uninvoiced_confirmed_cents, "
        "COALESCE(SUM(invoice_id IS NOT NULL), 0) AS invoiced_stands "
        "FROM exhibitor_stands WHERE (? = 0 OR show_id = ?)",
        (show_id, show_id),
    )[0]
    invoiced_revenue = store.fetch_count(
        conn,
        "SELECT COALESCE(SUM(il.quantity * il.unit_cents), 0) "
        "FROM invoice_lines il JOIN exhibitor_stands s ON s.invoice_id = il.invoice_id "
        "WHERE (? = 0 OR s.show_id = ?)",
        (show_id, show_id),
    )
    stands = store.as_int(totals["stands"])
    occupied = stands_by_status["reserved"] + stands_by_status["confirmed"]
    total_area = store.as_int(totals["total_area_m2"])
    occupied_area = store.as_int(totals["occupied_area_m2"])
    return {
        "stands": stands,
        "stands_by_status": stands_by_status,
        "occupied_stands": occupied,
        "occupancy_basis_points": occupied * 10000 // stands if stands else None,
        "total_area_m2": total_area,
        "occupied_area_m2": occupied_area,
        "area_occupancy_basis_points": (
            occupied_area * 10000 // total_area if total_area else None
        ),
        "reserved_cents": store.as_int(totals["reserved_cents"]),
        "uninvoiced_confirmed_stands": store.as_int(totals["uninvoiced_confirmed_stands"]),
        "uninvoiced_confirmed_cents": store.as_int(totals["uninvoiced_confirmed_cents"]),
        "invoiced_stands": store.as_int(totals["invoiced_stands"]),
        "invoiced_revenue_cents": invoiced_revenue,
    }


def show_report(conn: sqlite3.Connection, show_id: int) -> dict[str, object]:
    """Occupancy and revenue for one show."""
    show = get_show(conn, show_id)
    return {"show": show, **_stand_totals(conn, store.as_int(show["id"]))}


def boat_show_report(conn: sqlite3.Connection) -> dict[str, object]:
    """Occupancy and revenue across every show, with a per-show split."""
    by_show = []
    for show in list_shows(conn):
        entry: dict[str, object] = {
            "show_id": show["id"],
            "name": show["name"],
            "starts_on": show["starts_on"],
            "ends_on": show["ends_on"],
        }
        entry.update(_stand_totals(conn, store.as_int(show["id"])))
        by_show.append(entry)
    return {
        "shows": store.fetch_count(conn, "SELECT COUNT(*) FROM boat_shows"),
        **_stand_totals(conn, 0),
        "by_show": by_show,
    }
