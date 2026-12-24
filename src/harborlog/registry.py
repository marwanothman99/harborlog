"""Customers, vessels, and berths: the marina's standing records."""

from __future__ import annotations

import sqlite3
from datetime import date

from harborlog.errors import ConflictError, NotFoundError, StateError
from harborlog.store import audit, row_dict, rows_to_dicts, utc_now, write_transaction
from harborlog.validate import (
    escape_like,
    parse_date,
    require_choice,
    require_code,
    require_email,
    require_non_negative,
    require_positive,
    require_text,
)

CUSTOMER_KINDS = ("individual", "company")
CUSTOMER_STATUSES = ("active", "suspended", "closed")
VESSEL_TYPES = ("sail", "motor", "catamaran", "houseboat", "commercial", "other")
VESSEL_STATUSES = ("active", "sold", "removed")
BERTH_STATUSES = ("available", "maintenance", "closed")


_GET_QUERIES = {
    "customer": "SELECT * FROM customers WHERE id = ?",
    "vessel": "SELECT * FROM vessels WHERE id = ?",
    "berth": "SELECT * FROM berths WHERE id = ?",
}


def _get(conn: sqlite3.Connection, label: str, record_id: int) -> dict[str, object]:
    row = conn.execute(_GET_QUERIES[label], (record_id,)).fetchone()
    found = row_dict(row)
    if found is None:
        raise NotFoundError(f"{label}_not_found", f"{label} {record_id} does not exist")
    return found


def create_customer(
    conn: sqlite3.Connection,
    actor: str,
    *,
    name: str,
    email: str,
    phone: str = "",
    kind: str = "individual",
    notes: str = "",
) -> dict[str, object]:
    clean_name = require_text(name, "name")
    clean_email = require_email(email)
    clean_kind = require_choice(kind, "kind", CUSTOMER_KINDS)
    with write_transaction(conn):
        clash = conn.execute("SELECT id FROM customers WHERE email = ?", (clean_email,)).fetchone()
        if clash:
            raise ConflictError("duplicate_email", f"a customer already uses email {clean_email}")
        cur = conn.execute(
            "INSERT INTO customers (name, email, phone, kind, status, notes, created_at) "
            "VALUES (?, ?, ?, ?, 'active', ?, ?)",
            (clean_name, clean_email, phone.strip(), clean_kind, notes.strip(), utc_now()),
        )
        customer_id = int(cur.lastrowid or 0)
        audit(conn, actor, "create", "customer", customer_id, clean_email)
    return _get(conn, "customer", customer_id)


def get_customer(conn: sqlite3.Connection, customer_id: int) -> dict[str, object]:
    return _get(conn, "customer", require_positive(customer_id, "customer_id"))


def list_customers(
    conn: sqlite3.Connection, *, search: str = "", status: str = "", limit: int = 500
) -> list[dict[str, object]]:
    require_positive(limit, "limit")
    if status:
        require_choice(status, "status", CUSTOMER_STATUSES)
    rows = conn.execute(
        "SELECT * FROM customers WHERE (? = '' OR status = ?) "
        "AND (? = '' OR name LIKE ? ESCAPE '\\' OR email LIKE ? ESCAPE '\\') "
        "ORDER BY name, id LIMIT ?",
        (
            status,
            status,
            search,
            f"%{escape_like(search)}%",
            f"%{escape_like(search)}%",
            limit,
        ),
    ).fetchall()
    return rows_to_dicts(rows)


def set_customer_status(
    conn: sqlite3.Connection, actor: str, customer_id: int, status: str
) -> dict[str, object]:
    require_choice(status, "status", CUSTOMER_STATUSES)
    with write_transaction(conn):
        current = get_customer(conn, customer_id)
        if current["status"] == "closed" and status != "closed":
            raise StateError(
                "customer_closed", f"customer {customer_id} is closed and cannot reopen"
            )
        if status == "closed":
            open_invoices = conn.execute(
                "SELECT COUNT(*) FROM invoices WHERE customer_id = ? "
                "AND status IN ('issued', 'partial')",
                (customer_id,),
            ).fetchone()[0]
            if open_invoices:
                raise StateError(
                    "customer_has_open_invoices",
                    f"customer {customer_id} has {open_invoices} unpaid invoice(s)",
                )
        conn.execute("UPDATE customers SET status = ? WHERE id = ?", (status, customer_id))
        audit(conn, actor, "status", "customer", customer_id, status)
    return get_customer(conn, customer_id)


def create_vessel(
    conn: sqlite3.Connection,
    actor: str,
    *,
    customer_id: int,
    name: str,
    registration: str,
    vessel_type: str = "sail",
    length_cm: int,
    beam_cm: int,
    draft_cm: int,
    insurance_expiry: str = "",
) -> dict[str, object]:
    clean_name = require_text(name, "name")
    clean_reg = require_code(registration, "registration")
    require_choice(vessel_type, "vessel_type", VESSEL_TYPES)
    for field, value in (
        ("length_cm", length_cm),
        ("beam_cm", beam_cm),
        ("draft_cm", draft_cm),
    ):
        require_positive(value, field)
    expiry: date | None = (
        parse_date(insurance_expiry, "insurance_expiry") if insurance_expiry else None
    )
    with write_transaction(conn):
        customer = get_customer(conn, customer_id)
        if customer["status"] != "active":
            raise StateError(
                "customer_not_active",
                f"customer {customer_id} is {customer['status']}; vessels need an active owner",
            )
        clash = conn.execute(
            "SELECT id FROM vessels WHERE registration = ?", (clean_reg,)
        ).fetchone()
        if clash:
            raise ConflictError(
                "duplicate_registration", f"registration {clean_reg} is already recorded"
            )
        cur = conn.execute(
            "INSERT INTO vessels (customer_id, name, registration, vessel_type, "
            "length_cm, beam_cm, draft_cm, insurance_expiry, status, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'active', ?)",
            (
                customer_id,
                clean_name,
                clean_reg,
                vessel_type,
                length_cm,
                beam_cm,
                draft_cm,
                expiry.isoformat() if expiry else None,
                utc_now(),
            ),
        )
        vessel_id = int(cur.lastrowid or 0)
        audit(conn, actor, "create", "vessel", vessel_id, clean_reg)
    return get_vessel(conn, vessel_id)


def get_vessel(conn: sqlite3.Connection, vessel_id: int) -> dict[str, object]:
    return _get(conn, "vessel", require_positive(vessel_id, "vessel_id"))


def list_vessels(
    conn: sqlite3.Connection, *, customer_id: int = 0, limit: int = 500
) -> list[dict[str, object]]:
    require_positive(limit, "limit")
    rows = conn.execute(
        "SELECT * FROM vessels WHERE (? = 0 OR customer_id = ?) ORDER BY name, id LIMIT ?",
        (customer_id, customer_id, limit),
    ).fetchall()
    return rows_to_dicts(rows)


def create_berth(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    pontoon: str,
    length_cm: int,
    beam_cm: int,
    draft_cm: int,
    nightly_cents: int,
    has_power: bool = False,
    has_water: bool = False,
) -> dict[str, object]:
    clean_code = require_code(code, "code")
    clean_pontoon = require_text(pontoon, "pontoon", max_length=32)
    for field, value in (
        ("length_cm", length_cm),
        ("beam_cm", beam_cm),
        ("draft_cm", draft_cm),
    ):
        require_positive(value, field)
    require_non_negative(nightly_cents, "nightly_cents")
    with write_transaction(conn):
        clash = conn.execute("SELECT id FROM berths WHERE code = ?", (clean_code,)).fetchone()
        if clash:
            raise ConflictError("duplicate_berth_code", f"berth code {clean_code} exists")
        cur = conn.execute(
            "INSERT INTO berths (code, pontoon, length_cm, beam_cm, draft_cm, "
            "has_power, has_water, nightly_cents, status, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'available', ?)",
            (
                clean_code,
                clean_pontoon,
                length_cm,
                beam_cm,
                draft_cm,
                int(has_power),
                int(has_water),
                nightly_cents,
                utc_now(),
            ),
        )
        berth_id = int(cur.lastrowid or 0)
        audit(conn, actor, "create", "berth", berth_id, clean_code)
    return get_berth(conn, berth_id)


def get_berth(conn: sqlite3.Connection, berth_id: int) -> dict[str, object]:
    return _get(conn, "berth", require_positive(berth_id, "berth_id"))


def list_berths(
    conn: sqlite3.Connection, *, pontoon: str = "", status: str = "", limit: int = 500
) -> list[dict[str, object]]:
    require_positive(limit, "limit")
    if status:
        require_choice(status, "status", BERTH_STATUSES)
    rows = conn.execute(
        "SELECT * FROM berths WHERE (? = '' OR pontoon = ?) "
        "AND (? = '' OR status = ?) ORDER BY code LIMIT ?",
        (pontoon, pontoon, status, status, limit),
    ).fetchall()
    return rows_to_dicts(rows)


def set_berth_status(
    conn: sqlite3.Connection,
    actor: str,
    berth_id: int,
    status: str,
    today: date | None = None,
) -> dict[str, object]:
    require_choice(status, "status", BERTH_STATUSES)
    with write_transaction(conn):
        get_berth(conn, berth_id)
        if status != "available":
            active = conn.execute(
                "SELECT COUNT(*) FROM reservations WHERE berth_id = ? "
                "AND status IN ('booked', 'checked_in') AND end_date > ?",
                (berth_id, (today or date.today()).isoformat()),
            ).fetchone()[0]
            contracts = conn.execute(
                "SELECT COUNT(*) FROM contracts WHERE berth_id = ? "
                "AND status = 'active' AND end_date > ?",
                (berth_id, (today or date.today()).isoformat()),
            ).fetchone()[0]
            if active or contracts:
                raise StateError(
                    "berth_has_future_bookings",
                    f"berth {berth_id} has {active} current/future booking(s) "
                    f"and {contracts} active contract(s)",
                )
        conn.execute("UPDATE berths SET status = ? WHERE id = ?", (status, berth_id))
        audit(conn, actor, "status", "berth", berth_id, status)
    return get_berth(conn, berth_id)
