"""Loyalty points earned on paid invoices and redeemed for value.

One point is earned per whole 100 cents of a paid invoice's total, once
per invoice: re-earning the same invoice is refused, never double-counted.
A point redeems for exactly one cent of value. Redemption returns the
cent value for the caller to apply (a credit note, a discount line);
nothing here moves money itself.

Tiers follow lifetime earned points, not the current balance, so
spending points never demotes a member: silver at 1,000 lifetime points,
gold at 5,000. Expiry is a manual office action against a stated amount;
points do not silently vanish on a schedule nobody configured.
"""

from __future__ import annotations

import sqlite3

from moorwise import store, validate
from moorwise.billing import get_invoice
from moorwise.errors import ConflictError, StateError, ValidationError
from moorwise.registry import get_customer

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS loyalty_accounts (
    customer_id INTEGER PRIMARY KEY REFERENCES customers(id),
    points INTEGER NOT NULL DEFAULT 0 CHECK (points >= 0),
    lifetime_points INTEGER NOT NULL DEFAULT 0 CHECK (lifetime_points >= 0),
    tier TEXT NOT NULL DEFAULT 'bronze'
        CHECK (tier IN ('bronze', 'silver', 'gold')),
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS loyalty_events (
    id INTEGER PRIMARY KEY,
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    kind TEXT NOT NULL CHECK (kind IN ('earn', 'redeem', 'expire', 'adjust')),
    points INTEGER NOT NULL CHECK (points != 0),
    reference TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS loyalty_events_customer
    ON loyalty_events (customer_id, id);
CREATE UNIQUE INDEX IF NOT EXISTS loyalty_events_earn_reference
    ON loyalty_events (reference) WHERE kind = 'earn' AND reference != '';
"""

TIERS = ("bronze", "silver", "gold")
EVENT_KINDS = ("earn", "redeem", "expire", "adjust")

CENTS_PER_POINT_EARNED = 100
CENTS_PER_POINT_REDEEMED = 1
SILVER_LIFETIME_POINTS = 1000
GOLD_LIFETIME_POINTS = 5000

_SELECT_ACCOUNT = (
    "SELECT a.*, cu.name AS customer_name FROM loyalty_accounts a "
    "JOIN customers cu ON cu.id = a.customer_id "
)
_SELECT_EVENT = (
    "SELECT e.*, cu.name AS customer_name FROM loyalty_events e "
    "JOIN customers cu ON cu.id = e.customer_id "
)


def tier_for_lifetime(lifetime_points: int) -> str:
    """Tier for a lifetime total; thresholds are inclusive."""
    validate.require_non_negative(lifetime_points, "lifetime_points")
    if lifetime_points >= GOLD_LIFETIME_POINTS:
        return "gold"
    if lifetime_points >= SILVER_LIFETIME_POINTS:
        return "silver"
    return "bronze"


def get_account(conn: sqlite3.Connection, customer_id: int) -> dict[str, object]:
    """A customer's loyalty account, or the explicit empty default.

    A customer who has never earned has no row; that is reported as a
    zero bronze account flagged ``is_default``, never as an error and
    never silently created by a read.
    """
    customer = get_customer(conn, validate.require_positive(customer_id, "customer_id"))
    row = store.fetch_first(conn, _SELECT_ACCOUNT + "WHERE a.customer_id = ?", (customer_id,))
    if row is None:
        return {
            "customer_id": customer_id,
            "customer_name": customer["name"],
            "points": 0,
            "lifetime_points": 0,
            "tier": "bronze",
            "updated_at": None,
            "is_default": True,
        }
    account = dict(row)
    account["is_default"] = False
    return account


def list_accounts(
    conn: sqlite3.Connection, *, tier: str = "", limit: int = 500
) -> list[dict[str, object]]:
    """Accounts that exist, richest balance first, optionally by tier."""
    store.require_list_options(limit, (tier, "tier", TIERS))
    rows = store.fetch_all(
        conn,
        _SELECT_ACCOUNT + "WHERE (? = '' OR a.tier = ?) "
        "ORDER BY a.points DESC, a.customer_id LIMIT ?",
        (tier, tier, limit),
    )
    for row in rows:
        row["is_default"] = False
    return rows


def list_events(
    conn: sqlite3.Connection,
    *,
    customer_id: int = 0,
    kind: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    """Point movements, newest first, optionally filtered."""
    store.require_list_options(limit, (kind, "kind", EVENT_KINDS))
    if customer_id:
        validate.require_positive(customer_id, "customer_id")
    return store.fetch_all(
        conn,
        _SELECT_EVENT + "WHERE (? = 0 OR e.customer_id = ?) "
        "AND (? = '' OR e.kind = ?) ORDER BY e.id DESC LIMIT ?",
        (customer_id, customer_id, kind, kind, limit),
    )


def _apply(
    conn: sqlite3.Connection,
    actor: str,
    *,
    customer_id: int,
    kind: str,
    delta: int,
    reference: str,
    count_lifetime: bool,
) -> dict[str, object]:
    """Move a balance by ``delta`` and record the event, atomically.

    The balance is re-read inside the write transaction; a movement that
    would take it below zero is refused whole, never clamped to what is
    available.
    """
    with store.write_transaction(conn):
        get_customer(conn, validate.require_positive(customer_id, "customer_id"))
        account = get_account(conn, customer_id)
        balance = store.as_int(account["points"])
        if balance + delta < 0:
            raise StateError(
                "insufficient_points",
                f"customer {customer_id} has {balance} points; " f"cannot move {delta}",
            )
        lifetime = store.as_int(account["lifetime_points"])
        if count_lifetime and delta > 0:
            lifetime += delta
        conn.execute(
            "INSERT INTO loyalty_accounts "
            "(customer_id, points, lifetime_points, tier, updated_at) "
            "VALUES (?, ?, ?, ?, ?) "
            "ON CONFLICT(customer_id) DO UPDATE SET "
            "points = excluded.points, "
            "lifetime_points = excluded.lifetime_points, "
            "tier = excluded.tier, updated_at = excluded.updated_at",
            (
                customer_id,
                balance + delta,
                lifetime,
                tier_for_lifetime(lifetime),
                store.utc_now(),
            ),
        )
        event_id = store.insert_row(
            conn,
            "INSERT INTO loyalty_events "
            "(customer_id, kind, points, reference, created_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (customer_id, kind, delta, reference, store.utc_now()),
        )
        store.audit(conn, actor, kind, "loyalty_account", customer_id, reference or str(delta))
    result = get_account(conn, customer_id)
    result["event_id"] = event_id
    result["points_moved"] = delta
    return result


def earn_points(
    conn: sqlite3.Connection, actor: str, *, customer_id: int, invoice_id: int
) -> dict[str, object]:
    """Earn one point per whole 100 cents of a paid invoice, once.

    The invoice must belong to the customer and be fully paid; an
    invoice too small to earn a whole point is refused rather than
    recorded as a zero movement.
    """
    validate.require_positive(customer_id, "customer_id")
    invoice = get_invoice(conn, validate.require_positive(invoice_id, "invoice_id"))
    if store.as_int(invoice["customer_id"]) != customer_id:
        raise ValidationError(
            "invoice_customer_mismatch",
            f"invoice {invoice_id} does not belong to customer {customer_id}",
        )
    if invoice["status"] != "paid":
        raise StateError(
            "invoice_not_paid",
            f"invoice {invoice_id} is {invoice['status']}; points earn on payment",
        )
    points = store.as_int(invoice["total_cents"]) // CENTS_PER_POINT_EARNED
    if points == 0:
        raise StateError(
            "no_points_earned",
            f"invoice {invoice_id} totals under {CENTS_PER_POINT_EARNED} cents",
        )
    reference = f"invoice:{invoice_id}"
    with store.write_transaction(conn):
        already = store.fetch_first(
            conn,
            "SELECT id FROM loyalty_events WHERE kind = 'earn' AND reference = ?",
            (reference,),
        )
        if already is not None:
            raise ConflictError(
                "points_already_earned",
                f"invoice {invoice_id} has already earned its points",
            )
        return _apply(
            conn,
            actor,
            customer_id=customer_id,
            kind="earn",
            delta=points,
            reference=reference,
            count_lifetime=True,
        )


def redeem_points(
    conn: sqlite3.Connection,
    actor: str,
    *,
    customer_id: int,
    points: int,
    reference: str = "",
) -> dict[str, object]:
    """Redeem points at one cent each; returns the cent value to apply."""
    validate.require_positive(points, "points")
    clean_reference = validate.require_text(reference, "reference") if reference.strip() else ""
    result = _apply(
        conn,
        actor,
        customer_id=customer_id,
        kind="redeem",
        delta=-points,
        reference=clean_reference,
        count_lifetime=False,
    )
    result["redeemed_points"] = points
    result["value_cents"] = points * CENTS_PER_POINT_REDEEMED
    return result


def expire_points(
    conn: sqlite3.Connection,
    actor: str,
    *,
    customer_id: int,
    points: int,
    reference: str = "",
) -> dict[str, object]:
    """Expire a stated number of points; lifetime and tier are untouched."""
    validate.require_positive(points, "points")
    clean_reference = validate.require_text(reference, "reference") if reference.strip() else ""
    return _apply(
        conn,
        actor,
        customer_id=customer_id,
        kind="expire",
        delta=-points,
        reference=clean_reference,
        count_lifetime=False,
    )


def adjust_points(
    conn: sqlite3.Connection,
    actor: str,
    *,
    customer_id: int,
    points: int,
    reference: str,
) -> dict[str, object]:
    """Manual correction, signed and always explained by a reference.

    A positive adjustment counts toward lifetime (a goodwill grant can
    promote); a negative one never demotes, matching redemption.
    """
    if isinstance(points, bool) or points == 0:
        raise ValidationError("invalid_adjustment", "points must be a nonzero integer")
    clean_reference = validate.require_text(reference, "reference")
    return _apply(
        conn,
        actor,
        customer_id=customer_id,
        kind="adjust",
        delta=points,
        reference=clean_reference,
        count_lifetime=True,
    )


def loyalty_report(conn: sqlite3.Connection) -> dict[str, object]:
    """Members by tier and the outstanding points liability in cents."""
    by_tier = store.grouped_counts(
        conn, "SELECT tier, COUNT(*) FROM loyalty_accounts GROUP BY tier", TIERS
    )
    totals = store.fetch_all(
        conn,
        "SELECT COALESCE(SUM(points), 0) AS outstanding, "
        "COALESCE(SUM(lifetime_points), 0) AS lifetime FROM loyalty_accounts",
    )[0]
    outstanding = store.as_int(totals["outstanding"])
    movements = store.fetch_all(
        conn,
        "SELECT kind, COALESCE(SUM(points), 0) AS total " "FROM loyalty_events GROUP BY kind",
    )
    by_kind = {kind: 0 for kind in EVENT_KINDS}
    for movement in movements:
        by_kind[str(movement["kind"])] = store.as_int(movement["total"])
    return {
        "members": sum(by_tier.values()),
        "by_tier": by_tier,
        "outstanding_points": outstanding,
        "liability_cents": outstanding * CENTS_PER_POINT_REDEEMED,
        "lifetime_points": store.as_int(totals["lifetime"]),
        "points_by_kind": by_kind,
        "events_by_kind": store.grouped_counts(
            conn, "SELECT kind, COUNT(*) FROM loyalty_events GROUP BY kind", EVENT_KINDS
        ),
    }
