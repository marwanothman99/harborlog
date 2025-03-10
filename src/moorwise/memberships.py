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

from moorwise import store, validate
from moorwise.billing import create_invoice
from moorwise.errors import ConflictError, StateError, ValidationError
from moorwise.registry import get_customer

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
    membership["guest_passes_remaining"] = store.as_int(
        membership["guest_passes_per_year"]
    ) - store.as_int(membership["guest_passes_used"])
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
    clean_code = validate.require_code(code, "code")
    clean_name = validate.require_text(name, "name")
    validate.require_non_negative(annual_cents, "annual_cents")
    validate.require_non_negative(discount_bp, "discount_bp")
    if discount_bp > MAX_DISCOUNT_BP:
        raise ValidationError(
            "discount_too_large",
            f"discount_bp must be at most {MAX_DISCOUNT_BP}, got {discount_bp}",
        )
    validate.require_non_negative(guest_passes_per_year, "guest_passes_per_year")
    with store.write_transaction(conn):
        store.require_unique(conn, "membership_tiers", "code", clean_code, "duplicate_tier_code")
        tier_id = store.insert_row(
            conn,
            "INSERT INTO membership_tiers (code, name, annual_cents, discount_bp, "
            "guest_passes_per_year, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (
                clean_code,
                clean_name,
                annual_cents,
                discount_bp,
                guest_passes_per_year,
                store.utc_now(),
            ),
        )
        store.audit(conn, actor, "create", "membership_tier", tier_id, clean_code)
    return get_tier(conn, tier_id)


def get_tier(conn: sqlite3.Connection, tier_id: int) -> dict[str, object]:
    return store.fetch_by_id(
        conn, "SELECT * FROM membership_tiers WHERE id = ?", tier_id, "tier_id", "membership_tier"
    )


def list_tiers(conn: sqlite3.Connection, *, limit: int = 500) -> list[dict[str, object]]:
    store.require_list_options(limit)
    return store.fetch_all(
        conn,
        "SELECT * FROM membership_tiers ORDER BY annual_cents, code LIMIT ?",
        (limit,),
    )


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
    annual = store.as_int(tier["annual_cents"])
    invoice_id: int | None = None
    if annual > 0:
        invoice = create_invoice(
            conn,
            actor,
            customer_id=customer_id,
            due_date=due.isoformat(),
            lines=[(f"Membership {tier['code']} annual fee", 1, annual)],
        )
        invoice_id = store.as_int(invoice["id"])
    store.insert_row(
        conn,
        "INSERT INTO membership_invoices (membership_id, invoice_id, kind, "
        "amount_cents, created_at) VALUES (?, ?, ?, ?, ?)",
        (membership_id, invoice_id, kind, annual, store.utc_now()),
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
    store.require_no_clash(
        conn,
        "SELECT id FROM memberships WHERE customer_id = ? AND status = 'active' "
        "AND id != ? AND starts_on < ? AND ends_on > ? ORDER BY id LIMIT 1",
        (customer_id, exclude_id, ends.isoformat(), starts.isoformat()),
        "membership_overlap",
        f"customer {customer_id} already has active membership "
        f"{{clash}} covering part of {starts} to {ends}",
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
    starts = validate.parse_date(starts_on, "starts_on")
    ends = starts + timedelta(days=TERM_DAYS)
    due = validate.parse_date(due_date, "due_date") if due_date else starts + timedelta(days=30)
    with store.write_transaction(conn):
        customer = get_customer(conn, customer_id)
        store.require_state(customer, "active", "customer_not_active", "customer", customer_id)
        tier = get_tier(conn, tier_id)
        _check_no_overlap(conn, customer_id=customer_id, starts=starts, ends=ends)
        membership_id = store.insert_row(
            conn,
            "INSERT INTO memberships (customer_id, tier_id, starts_on, ends_on, "
            "status, created_at) VALUES (?, ?, ?, ?, 'active', ?)",
            (customer_id, tier_id, starts.isoformat(), ends.isoformat(), store.utc_now()),
        )
        _charge_fee(
            conn,
            actor,
            membership_id=membership_id,
            customer_id=customer_id,
            tier=tier,
            kind="join",
            due=due,
        )
        store.audit(conn, actor, "join", "membership", membership_id, str(tier["code"]))
    return get_membership(conn, membership_id)


def get_membership(conn: sqlite3.Connection, membership_id: int) -> dict[str, object]:
    found = store.fetch_by_id(
        conn, _SELECT + "WHERE m.id = ?", membership_id, "membership_id", "membership"
    )
    return _with_remaining(found)


def list_memberships(
    conn: sqlite3.Connection,
    *,
    customer_id: int = 0,
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(limit)
    validate.require_non_negative(customer_id, "customer_id")
    if status and status not in MEMBERSHIP_STATUSES:
        raise ValidationError(
            "invalid_status", f"status must be one of {MEMBERSHIP_STATUSES}, got {status!r}"
        )
    rows = store.fetch_all(
        conn,
        _SELECT + "WHERE (? = 0 OR m.customer_id = ?) AND (? = '' OR m.status = ?) "
        "ORDER BY m.starts_on, m.id LIMIT ?",
        (customer_id, customer_id, status, status, limit),
    )
    return [_with_remaining(row) for row in rows]


def renew_membership(
    conn: sqlite3.Connection,
    actor: str,
    membership_id: int,
    *,
    due_date: str = "",
) -> dict[str, object]:
    """Extend the term by 365 days, reset guest passes, invoice the fee again."""
    with store.write_transaction(conn):
        current = get_membership(conn, membership_id)
        store.require_state(
            current, ("active", "expired"), "membership_cancelled", "membership", membership_id
        )
        starts = validate.parse_date(str(current["starts_on"]), "starts_on")
        ends = validate.parse_date(str(current["ends_on"]), "ends_on") + timedelta(days=TERM_DAYS)
        _check_no_overlap(
            conn,
            customer_id=store.as_int(current["customer_id"]),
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
            validate.parse_date(due_date, "due_date")
            if due_date
            else ends - timedelta(days=TERM_DAYS) + timedelta(days=30)
        )
        _charge_fee(
            conn,
            actor,
            membership_id=membership_id,
            customer_id=store.as_int(current["customer_id"]),
            tier=get_tier(conn, store.as_int(current["tier_id"])),
            kind="renewal",
            due=due,
        )
        store.audit(conn, actor, "renew", "membership", membership_id, ends.isoformat())
    return get_membership(conn, membership_id)


def cancel_membership(
    conn: sqlite3.Connection, actor: str, membership_id: int
) -> dict[str, object]:
    with store.write_transaction(conn):
        current = get_membership(conn, membership_id)
        store.require_state(current, "active", "membership_not_active", "membership", membership_id)
        store.set_status(
            conn, actor, "memberships", membership_id, "cancelled", action="cancel", detail=""
        )
    return get_membership(conn, membership_id)


def expire_memberships(
    conn: sqlite3.Connection, actor: str, today: date
) -> list[dict[str, object]]:
    """Mark active memberships whose term has ended as expired."""
    if not isinstance(today, date):
        raise ValidationError("invalid_date", "today must be a date")
    with store.write_transaction(conn):
        rows = store.fetch_all(
            conn,
            "SELECT id FROM memberships WHERE status = 'active' AND ends_on <= ? ORDER BY id",
            (today.isoformat(),),
        )
        expired = []
        for row in rows:
            membership_id = store.as_int(row["id"])
            store.set_status(
                conn,
                actor,
                "memberships",
                membership_id,
                "expired",
                action="expire",
                detail=today.isoformat(),
            )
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
    with store.write_transaction(conn):
        current = get_membership(conn, membership_id)
        if current["status"] != "active" or not (
            str(current["starts_on"]) <= day.isoformat() < str(current["ends_on"])
        ):
            raise StateError(
                "membership_not_current",
                f"membership {membership_id} does not cover {day}",
            )
        allowance = store.as_int(current["guest_passes_per_year"])
        used = store.as_int(current["guest_passes_used"])
        if used >= allowance:
            raise ConflictError(
                "guest_passes_exhausted",
                f"membership {membership_id} has used all {allowance} guest passes",
            )
        conn.execute(
            "UPDATE memberships SET guest_passes_used = guest_passes_used + 1 " "WHERE id = ?",
            (membership_id,),
        )
        store.audit(
            conn,
            actor,
            "guest_pass",
            "membership",
            membership_id,
            f"{used + 1}/{allowance}",
        )
    return get_membership(conn, membership_id)


def has_active_membership(conn: sqlite3.Connection, customer_id: int, on_day: date) -> bool:
    """Whether an active membership covers ``on_day`` (half-open term)."""
    if not isinstance(on_day, date):
        raise ValidationError("invalid_date", "on_day must be a date")
    row = store.fetch_first(
        conn,
        "SELECT id FROM memberships WHERE customer_id = ? "
        "AND status = 'active' AND starts_on <= ? AND ends_on > ? LIMIT 1",
        (customer_id, on_day.isoformat(), on_day.isoformat()),
    )
    return row is not None


def member_discount(
    conn: sqlite3.Connection, customer_id: int, amount_cents: int, today: date
) -> int:
    """Discount in cents, floored, if an active membership covers ``today``."""
    validate.require_non_negative(amount_cents, "amount_cents")
    if not isinstance(today, date):
        raise ValidationError("invalid_date", "today must be a date")
    get_customer(conn, customer_id)
    row = store.fetch_first(
        conn,
        "SELECT t.discount_bp FROM memberships m "
        "JOIN membership_tiers t ON t.id = m.tier_id "
        "WHERE m.customer_id = ? AND m.status = 'active' "
        "AND m.starts_on <= ? AND m.ends_on > ? ORDER BY m.id LIMIT 1",
        (customer_id, today.isoformat(), today.isoformat()),
    )
    if row is None:
        return 0
    return amount_cents * int(row[0]) // 10000


def memberships_report(conn: sqlite3.Connection) -> dict[str, object]:
    """Active members by tier plus all membership fee revenue invoiced."""
    by_tier = store.fetch_all(
        conn,
        "SELECT t.id AS tier_id, t.code AS tier_code, t.name AS tier_name, "
        "COUNT(m.id) AS active_members, "
        "COALESCE(SUM(CASE WHEN m.status = 'active' "
        "THEN t.annual_cents ELSE 0 END), 0) AS active_annual_cents "
        "FROM membership_tiers t "
        "LEFT JOIN memberships m ON m.tier_id = t.id AND m.status = 'active' "
        "GROUP BY t.id ORDER BY t.annual_cents, t.code",
    )
    revenue = store.fetch_all(
        conn,
        "SELECT COALESCE(SUM(amount_cents), 0) AS revenue_cents, COUNT(*) AS charges "
        "FROM membership_invoices",
    )[0]
    return {
        "by_tier": by_tier,
        "active_members": sum(store.as_int(row["active_members"]) for row in by_tier),
        "active_annual_cents": sum(store.as_int(row["active_annual_cents"]) for row in by_tier),
        "revenue_invoiced_cents": store.as_int(revenue["revenue_cents"]),
        "charges": store.as_int(revenue["charges"]),
    }
