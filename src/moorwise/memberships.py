"""Club memberships: tiers, annual terms, guest passes, and discounts.

A membership runs for one 365-day term from its start date, half-open:
``[starts_on, ends_on)``. Joining invoices the tier's annual fee once as a
draft invoice (a free tier raises no invoice); renewing extends the term by
another 365 days, resets the guest-pass allowance for the new year, and
invoices the fee again. Every charge is recorded in ``membership_invoices``
so revenue reporting survives renewal overwriting ``invoiced_invoice_id``
(which always points at the most recent fee invoice).

A customer may hold only one active membership covering any given day:
joining or renewing into a window another active membership already covers
is refused, never merged. Guest passes are spent against the tier's yearly
allowance and refused beyond it. The member discount applies only while an
active membership covers the day in question and is floored to whole cents.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from moorwise.billing import create_invoice
from moorwise.errors import ConflictError, StateError, ValidationError
from moorwise.registry import get_customer
from moorwise.store import as_int, audit, fetch_one, rows_to_dicts, utc_now, write_transaction
from moorwise.validate import (
    parse_date,
    require_code,
    require_non_negative,
    require_positive,
    require_text,
)

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS membership_tiers (
    id INTEGER PRIMARY KEY,
    code TEXT UNIQUE NOT NULL,
    name TEXT NOT NULL,
    annual_cents INTEGER NOT NULL CHECK (annual_cents >= 0),
    discount_bp INTEGER NOT NULL DEFAULT 0
        CHECK (discount_bp BETWEEN 0 AND 5000),
    guest_passes_per_year INTEGER NOT NULL DEFAULT 0
        CHECK (guest_passes_per_year >= 0),
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS memberships (
    id INTEGER PRIMARY KEY,
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    tier_id INTEGER NOT NULL REFERENCES membership_tiers(id),
    starts_on TEXT NOT NULL,
    ends_on TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'active'
        CHECK (status IN ('active', 'expired', 'cancelled')),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    guest_passes_used INTEGER NOT NULL DEFAULT 0
        CHECK (guest_passes_used >= 0),
    renewals INTEGER NOT NULL DEFAULT 0 CHECK (renewals >= 0),
    created_at TEXT NOT NULL,
    CHECK (ends_on > starts_on)
);
CREATE TABLE IF NOT EXISTS membership_invoices (
    id INTEGER PRIMARY KEY,
    membership_id INTEGER NOT NULL REFERENCES memberships(id),
    invoice_id INTEGER REFERENCES invoices(id),
    kind TEXT NOT NULL CHECK (kind IN ('join', 'renewal')),
    amount_cents INTEGER NOT NULL CHECK (amount_cents >= 0),
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS memberships_customer_status
    ON memberships (customer_id, status, starts_on, ends_on);
CREATE INDEX IF NOT EXISTS membership_invoices_membership
    ON membership_invoices (membership_id);
"""

MEMBERSHIP_STATUSES = ("active", "expired", "cancelled")
TERM_DAYS = 365
MAX_DISCOUNT_BP = 5000

_SELECT = (
    "SELECT m.*, c.name AS customer_name, t.code AS tier_code, "
    "t.name AS tier_name, t.annual_cents AS annual_cents, "
    "t.discount_bp AS discount_bp, "
    "t.guest_passes_per_year AS guest_passes_per_year "
    "FROM memberships m "
    "JOIN customers c ON c.id = m.customer_id "
    "JOIN membership_tiers t ON t.id = m.tier_id "
)


def _with_remaining(membership: dict[str, object]) -> dict[str, object]:
    membership["guest_passes_remaining"] = as_int(membership["guest_passes_per_year"]) - as_int(
        membership["guest_passes_used"]
    )
    return membership


def create_tier(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    name: str,
    annual_cents: int,
    discount_bp: int = 0,
    guest_passes_per_year: int = 0,
) -> dict[str, object]:
    clean_code = require_code(code, "code")
    clean_name = require_text(name, "name")
    require_non_negative(annual_cents, "annual_cents")
    require_non_negative(discount_bp, "discount_bp")
    if discount_bp > MAX_DISCOUNT_BP:
        raise ValidationError(
            "discount_too_large",
            f"discount_bp must be at most {MAX_DISCOUNT_BP}, got {discount_bp}",
        )
    require_non_negative(guest_passes_per_year, "guest_passes_per_year")
    with write_transaction(conn):
        clash = conn.execute(
            "SELECT id FROM membership_tiers WHERE code = ?", (clean_code,)
        ).fetchone()
        if clash:
            raise ConflictError(
                "duplicate_tier_code", f"a membership tier already uses code {clean_code}"
            )
        cur = conn.execute(
            "INSERT INTO membership_tiers (code, name, annual_cents, discount_bp, "
            "guest_passes_per_year, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (
                clean_code,
                clean_name,
                annual_cents,
                discount_bp,
                guest_passes_per_year,
                utc_now(),
            ),
        )
        tier_id = int(cur.lastrowid or 0)
        audit(conn, actor, "create", "membership_tier", tier_id, clean_code)
    return get_tier(conn, tier_id)


def get_tier(conn: sqlite3.Connection, tier_id: int) -> dict[str, object]:
    return fetch_one(
        conn,
        "SELECT * FROM membership_tiers WHERE id = ?",
        require_positive(tier_id, "tier_id"),
        "membership_tier",
    )


def list_tiers(conn: sqlite3.Connection, *, limit: int = 500) -> list[dict[str, object]]:
    require_positive(limit, "limit")
    rows = conn.execute(
        "SELECT * FROM membership_tiers ORDER BY annual_cents, code LIMIT ?",
        (limit,),
    ).fetchall()
    return rows_to_dicts(rows)


def _charge_fee(
    conn: sqlite3.Connection,
    actor: str,
    *,
    membership_id: int,
    customer_id: int,
    tier: dict[str, object],
    kind: str,
    due: date,
) -> int | None:
    """Invoice the annual fee once; a free tier raises no invoice.

    Runs inside the caller's transaction. Returns the invoice id, or None
    when the tier is free. The charge row is recorded either way so the
    join/renewal itself stays auditable in revenue reporting.
    """
    annual = as_int(tier["annual_cents"])
    invoice_id: int | None = None
    if annual > 0:
        invoice = create_invoice(
            conn,
            actor,
            customer_id=customer_id,
            due_date=due.isoformat(),
            lines=[(f"Membership {tier['code']} annual fee", 1, annual)],
        )
        invoice_id = as_int(invoice["id"])
    conn.execute(
        "INSERT INTO membership_invoices (membership_id, invoice_id, kind, "
        "amount_cents, created_at) VALUES (?, ?, ?, ?, ?)",
        (membership_id, invoice_id, kind, annual, utc_now()),
    )
    conn.execute(
        "UPDATE memberships SET invoiced_invoice_id = ? WHERE id = ?",
        (invoice_id, membership_id),
    )
    return invoice_id


def _check_no_overlap(
    conn: sqlite3.Connection,
    *,
    customer_id: int,
    starts: date,
    ends: date,
    exclude_id: int = 0,
) -> None:
    """Refuse a window another active membership of the customer covers."""
    clash = conn.execute(
        "SELECT id FROM memberships WHERE customer_id = ? AND status = 'active' "
        "AND id != ? AND starts_on < ? AND ends_on > ? ORDER BY id LIMIT 1",
        (customer_id, exclude_id, ends.isoformat(), starts.isoformat()),
    ).fetchone()
    if clash:
        raise ConflictError(
            "membership_overlap",
            f"customer {customer_id} already has active membership "
            f"{clash[0]} covering part of {starts} to {ends}",
        )


def join_membership(
    conn: sqlite3.Connection,
    actor: str,
    *,
    customer_id: int,
    tier_id: int,
    starts_on: str,
    due_date: str = "",
) -> dict[str, object]:
    """Start a 365-day term and invoice the annual fee as a draft."""
    starts = parse_date(starts_on, "starts_on")
    ends = starts + timedelta(days=TERM_DAYS)
    due = parse_date(due_date, "due_date") if due_date else starts + timedelta(days=30)
    with write_transaction(conn):
        customer = get_customer(conn, customer_id)
        if customer["status"] != "active":
            raise StateError(
                "customer_not_active",
                f"customer {customer_id} is {customer['status']} and cannot join",
            )
        tier = get_tier(conn, tier_id)
        _check_no_overlap(conn, customer_id=customer_id, starts=starts, ends=ends)
        cur = conn.execute(
            "INSERT INTO memberships (customer_id, tier_id, starts_on, ends_on, "
            "status, created_at) VALUES (?, ?, ?, ?, 'active', ?)",
            (customer_id, tier_id, starts.isoformat(), ends.isoformat(), utc_now()),
        )
        membership_id = int(cur.lastrowid or 0)
        _charge_fee(
            conn,
            actor,
            membership_id=membership_id,
            customer_id=customer_id,
            tier=tier,
            kind="join",
            due=due,
        )
        audit(conn, actor, "join", "membership", membership_id, str(tier["code"]))
    return get_membership(conn, membership_id)


def get_membership(conn: sqlite3.Connection, membership_id: int) -> dict[str, object]:
    found = fetch_one(
        conn,
        _SELECT + "WHERE m.id = ?",
        require_positive(membership_id, "membership_id"),
        "membership",
    )
    return _with_remaining(found)


def list_memberships(
    conn: sqlite3.Connection,
    *,
    customer_id: int = 0,
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    require_positive(limit, "limit")
    require_non_negative(customer_id, "customer_id")
    if status and status not in MEMBERSHIP_STATUSES:
        raise ValidationError(
            "invalid_status", f"status must be one of {MEMBERSHIP_STATUSES}, got {status!r}"
        )
    rows = conn.execute(
        _SELECT + "WHERE (? = 0 OR m.customer_id = ?) AND (? = '' OR m.status = ?) "
        "ORDER BY m.starts_on, m.id LIMIT ?",
        (customer_id, customer_id, status, status, limit),
    ).fetchall()
    return [_with_remaining(row) for row in rows_to_dicts(rows)]


def renew_membership(
    conn: sqlite3.Connection,
    actor: str,
    membership_id: int,
    *,
    due_date: str = "",
) -> dict[str, object]:
    """Extend the term by 365 days, reset guest passes, invoice the fee again."""
    with write_transaction(conn):
        current = get_membership(conn, membership_id)
        if current["status"] == "cancelled":
            raise StateError(
                "membership_cancelled",
                f"membership {membership_id} is cancelled and cannot renew",
            )
        starts = parse_date(str(current["starts_on"]), "starts_on")
        ends = parse_date(str(current["ends_on"]), "ends_on") + timedelta(days=TERM_DAYS)
        _check_no_overlap(
            conn,
            customer_id=as_int(current["customer_id"]),
            starts=starts,
            ends=ends,
            exclude_id=membership_id,
        )
        conn.execute(
            "UPDATE memberships SET ends_on = ?, status = 'active', "
            "guest_passes_used = 0, renewals = renewals + 1 WHERE id = ?",
            (ends.isoformat(), membership_id),
        )
        due = (
            parse_date(due_date, "due_date")
            if due_date
            else ends - timedelta(days=TERM_DAYS) + timedelta(days=30)
        )
        _charge_fee(
            conn,
            actor,
            membership_id=membership_id,
            customer_id=as_int(current["customer_id"]),
            tier=get_tier(conn, as_int(current["tier_id"])),
            kind="renewal",
            due=due,
        )
        audit(conn, actor, "renew", "membership", membership_id, ends.isoformat())
    return get_membership(conn, membership_id)


def cancel_membership(
    conn: sqlite3.Connection, actor: str, membership_id: int
) -> dict[str, object]:
    with write_transaction(conn):
        current = get_membership(conn, membership_id)
        if current["status"] != "active":
            raise StateError(
                "membership_not_active",
                f"membership {membership_id} is {current['status']} and cannot cancel",
            )
        conn.execute(
            "UPDATE memberships SET status = 'cancelled' WHERE id = ?",
            (membership_id,),
        )
        audit(conn, actor, "cancel", "membership", membership_id)
    return get_membership(conn, membership_id)


def expire_memberships(
    conn: sqlite3.Connection, actor: str, today: date
) -> list[dict[str, object]]:
    """Mark active memberships whose term has ended as expired."""
    if not isinstance(today, date):
        raise ValidationError("invalid_date", "today must be a date")
    with write_transaction(conn):
        rows = conn.execute(
            "SELECT id FROM memberships WHERE status = 'active' AND ends_on <= ? " "ORDER BY id",
            (today.isoformat(),),
        ).fetchall()
        expired = []
        for row in rows:
            membership_id = int(row[0])
            conn.execute(
                "UPDATE memberships SET status = 'expired' WHERE id = ?",
                (membership_id,),
            )
            audit(conn, actor, "expire", "membership", membership_id, today.isoformat())
            expired.append(get_membership(conn, membership_id))
    return expired


def use_guest_pass(
    conn: sqlite3.Connection,
    actor: str,
    membership_id: int,
    *,
    today: date | None = None,
) -> dict[str, object]:
    """Spend one guest pass; refused beyond the tier's yearly allowance."""
    day = today or date.today()
    with write_transaction(conn):
        current = get_membership(conn, membership_id)
        if current["status"] != "active" or not (
            str(current["starts_on"]) <= day.isoformat() < str(current["ends_on"])
        ):
            raise StateError(
                "membership_not_current",
                f"membership {membership_id} does not cover {day}",
            )
        allowance = as_int(current["guest_passes_per_year"])
        used = as_int(current["guest_passes_used"])
        if used >= allowance:
            raise ConflictError(
                "guest_passes_exhausted",
                f"membership {membership_id} has used all {allowance} guest passes",
            )
        conn.execute(
            "UPDATE memberships SET guest_passes_used = guest_passes_used + 1 " "WHERE id = ?",
            (membership_id,),
        )
        audit(
            conn,
            actor,
            "guest_pass",
            "membership",
            membership_id,
            f"{used + 1}/{allowance}",
        )
    return get_membership(conn, membership_id)


def member_discount(
    conn: sqlite3.Connection, customer_id: int, amount_cents: int, today: date
) -> int:
    """Discount in cents, floored, if an active membership covers ``today``."""
    require_non_negative(amount_cents, "amount_cents")
    if not isinstance(today, date):
        raise ValidationError("invalid_date", "today must be a date")
    get_customer(conn, customer_id)
    row = conn.execute(
        "SELECT t.discount_bp FROM memberships m "
        "JOIN membership_tiers t ON t.id = m.tier_id "
        "WHERE m.customer_id = ? AND m.status = 'active' "
        "AND m.starts_on <= ? AND m.ends_on > ? ORDER BY m.id LIMIT 1",
        (customer_id, today.isoformat(), today.isoformat()),
    ).fetchone()
    if row is None:
        return 0
    return amount_cents * int(row[0]) // 10000


def memberships_report(conn: sqlite3.Connection) -> dict[str, object]:
    """Active members by tier plus all membership fee revenue invoiced."""
    rows = conn.execute(
        "SELECT t.id AS tier_id, t.code AS tier_code, t.name AS tier_name, "
        "COUNT(m.id) AS active_members, "
        "COALESCE(SUM(CASE WHEN m.status = 'active' "
        "THEN t.annual_cents ELSE 0 END), 0) AS active_annual_cents "
        "FROM membership_tiers t "
        "LEFT JOIN memberships m ON m.tier_id = t.id AND m.status = 'active' "
        "GROUP BY t.id ORDER BY t.annual_cents, t.code"
    ).fetchall()
    by_tier = rows_to_dicts(rows)
    revenue = conn.execute(
        "SELECT COALESCE(SUM(amount_cents), 0), COUNT(*) FROM membership_invoices"
    ).fetchone()
    return {
        "by_tier": by_tier,
        "active_members": sum(as_int(row["active_members"]) for row in by_tier),
        "active_annual_cents": sum(as_int(row["active_annual_cents"]) for row in by_tier),
        "revenue_invoiced_cents": int(revenue[0]),
        "charges": int(revenue[1]),
    }
