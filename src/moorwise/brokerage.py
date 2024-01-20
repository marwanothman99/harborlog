"""Boat brokerage: sale listings, buyer offers, and commission invoicing.

A vessel has at most one open listing (``listed`` or ``under_offer``) at a
time, enforced both in code and by a partial unique index. Accepting an
offer moves the listing to ``under_offer`` and rejects every other pending
offer; further offers may still arrive as backups, but a second acceptance
is refused until the accepted offer is withdrawn, which returns the listing
to ``listed``. Completing a sale invoices the seller for the commission
(``sale_cents * commission_bp // 10000``, floored, never rounded up),
transfers vessel ownership to the buyer, and marks the listing ``sold``.
Money is integer USD cents throughout.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from moorwise.billing import create_invoice
from moorwise.errors import ConflictError, StateError, ValidationError
from moorwise.registry import get_customer, get_vessel
from moorwise.store import as_int, audit, fetch_one, rows_to_dicts, utc_now, write_transaction
from moorwise.validate import parse_date, require_choice, require_non_negative, require_positive

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS listings (
    id INTEGER PRIMARY KEY,
    vessel_id INTEGER NOT NULL REFERENCES vessels(id),
    seller_customer_id INTEGER NOT NULL REFERENCES customers(id),
    asking_cents INTEGER NOT NULL CHECK (asking_cents > 0),
    commission_bp INTEGER NOT NULL CHECK (commission_bp BETWEEN 0 AND 2000),
    status TEXT NOT NULL DEFAULT 'listed'
        CHECK (status IN ('listed', 'under_offer', 'sold', 'withdrawn')),
    listed_on TEXT NOT NULL,
    sale_cents INTEGER CHECK (sale_cents IS NULL OR sale_cents > 0),
    commission_cents INTEGER CHECK (commission_cents IS NULL OR commission_cents >= 0),
    commission_invoice_id INTEGER REFERENCES invoices(id),
    sold_on TEXT,
    created_at TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS listings_one_open_per_vessel
    ON listings (vessel_id) WHERE status IN ('listed', 'under_offer');
CREATE TABLE IF NOT EXISTS offers (
    id INTEGER PRIMARY KEY,
    listing_id INTEGER NOT NULL REFERENCES listings(id),
    buyer_customer_id INTEGER NOT NULL REFERENCES customers(id),
    amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'accepted', 'rejected', 'withdrawn')),
    offered_on TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS offers_listing_status
    ON offers (listing_id, status);
"""

LISTING_STATUSES = ("listed", "under_offer", "sold", "withdrawn")
OFFER_STATUSES = ("pending", "accepted", "rejected", "withdrawn")
OPEN_LISTING_STATUSES = ("listed", "under_offer")
MAX_COMMISSION_BP = 2000

_LISTING_SELECT = (
    "SELECT l.*, v.name AS vessel_name, cu.name AS seller_name "
    "FROM listings l "
    "JOIN vessels v ON v.id = l.vessel_id "
    "JOIN customers cu ON cu.id = l.seller_customer_id "
)
_OFFER_SELECT = (
    "SELECT o.*, cu.name AS buyer_name, l.vessel_id AS vessel_id "
    "FROM offers o JOIN customers cu ON cu.id = o.buyer_customer_id "
    "JOIN listings l ON l.id = o.listing_id "
)


def create_listing(
    conn: sqlite3.Connection,
    actor: str,
    *,
    vessel_id: int,
    asking_cents: int,
    commission_bp: int,
    listed_on: str = "",
) -> dict[str, object]:
    """List a vessel for sale; one open listing per vessel."""
    require_positive(asking_cents, "asking_cents")
    require_non_negative(commission_bp, "commission_bp")
    if commission_bp > MAX_COMMISSION_BP:
        raise ValidationError(
            "commission_bp_out_of_range",
            f"commission_bp must be between 0 and {MAX_COMMISSION_BP}, " f"got {commission_bp}",
        )
    when = listed_on or date.today().isoformat()
    parse_date(when, "listed_on")
    with write_transaction(conn):
        vessel = get_vessel(conn, vessel_id)
        if vessel["status"] != "active":
            raise StateError(
                "vessel_not_active",
                f"vessel {vessel_id} is {vessel['status']}; only active " "vessels can be listed",
            )
        open_listing = conn.execute(
            "SELECT id FROM listings WHERE vessel_id = ? "
            "AND status IN ('listed', 'under_offer')",
            (vessel_id,),
        ).fetchone()
        if open_listing is not None:
            raise ConflictError(
                "vessel_already_listed",
                f"vessel {vessel_id} already has open listing "
                f"{open_listing[0]}; withdraw or sell it first",
            )
        cur = conn.execute(
            "INSERT INTO listings (vessel_id, seller_customer_id, asking_cents, "
            "commission_bp, status, listed_on, created_at) "
            "VALUES (?, ?, ?, ?, 'listed', ?, ?)",
            (
                vessel_id,
                as_int(vessel["customer_id"]),
                asking_cents,
                commission_bp,
                when,
                utc_now(),
            ),
        )
        listing_id = int(cur.lastrowid or 0)
        audit(
            conn,
            actor,
            "create",
            "listing",
            listing_id,
            f"asking {asking_cents} commission_bp {commission_bp}",
        )
    return get_listing(conn, listing_id)


def get_listing(conn: sqlite3.Connection, listing_id: int) -> dict[str, object]:
    require_positive(listing_id, "listing_id")
    return fetch_one(conn, _LISTING_SELECT + "WHERE l.id = ?", listing_id, "listing")


def list_listings(
    conn: sqlite3.Connection,
    *,
    vessel_id: int = 0,
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    require_positive(limit, "limit")
    if status:
        require_choice(status, "status", LISTING_STATUSES)
    rows = conn.execute(
        _LISTING_SELECT + "WHERE (? = 0 OR l.vessel_id = ?) AND (? = '' OR l.status = ?) "
        "ORDER BY l.id LIMIT ?",
        (vessel_id, vessel_id, status, status, limit),
    ).fetchall()
    return rows_to_dicts(rows)


def withdraw_listing(conn: sqlite3.Connection, actor: str, listing_id: int) -> dict[str, object]:
    """Withdraw an open listing; its live offers are withdrawn with it."""
    with write_transaction(conn):
        listing = get_listing(conn, listing_id)
        if listing["status"] == "sold":
            raise StateError(
                "listing_sold", f"listing {listing_id} is sold and cannot be withdrawn"
            )
        if listing["status"] == "withdrawn":
            raise StateError("listing_withdrawn", f"listing {listing_id} is already withdrawn")
        conn.execute(
            "UPDATE offers SET status = 'withdrawn' WHERE listing_id = ? "
            "AND status IN ('pending', 'accepted')",
            (listing_id,),
        )
        conn.execute("UPDATE listings SET status = 'withdrawn' WHERE id = ?", (listing_id,))
        audit(conn, actor, "withdraw", "listing", listing_id)
    return get_listing(conn, listing_id)


def make_offer(
    conn: sqlite3.Connection,
    actor: str,
    *,
    listing_id: int,
    buyer_customer_id: int,
    amount_cents: int,
    offered_on: str = "",
) -> dict[str, object]:
    """Record a buyer's offer on an open listing; the seller cannot bid."""
    require_positive(amount_cents, "amount_cents")
    when = offered_on or date.today().isoformat()
    parse_date(when, "offered_on")
    with write_transaction(conn):
        listing = get_listing(conn, listing_id)
        if listing["status"] not in OPEN_LISTING_STATUSES:
            raise StateError(
                "listing_not_open",
                f"listing {listing_id} is {listing['status']}; offers need "
                "a listed or under-offer listing",
            )
        buyer = get_customer(conn, buyer_customer_id)
        if buyer["status"] != "active":
            raise StateError(
                "customer_not_active",
                f"customer {buyer_customer_id} is {buyer['status']}; only "
                "active customers can make offers",
            )
        if buyer_customer_id == as_int(listing["seller_customer_id"]):
            raise ValidationError(
                "buyer_is_seller",
                f"customer {buyer_customer_id} owns the vessel and cannot "
                "offer on their own listing",
            )
        duplicate = conn.execute(
            "SELECT id FROM offers WHERE listing_id = ? "
            "AND buyer_customer_id = ? AND status = 'pending'",
            (listing_id, buyer_customer_id),
        ).fetchone()
        if duplicate is not None:
            raise ConflictError(
                "duplicate_pending_offer",
                f"customer {buyer_customer_id} already has pending offer "
                f"{duplicate[0]} on listing {listing_id}; withdraw it first",
            )
        cur = conn.execute(
            "INSERT INTO offers (listing_id, buyer_customer_id, amount_cents, "
            "status, offered_on, created_at) "
            "VALUES (?, ?, ?, 'pending', ?, ?)",
            (listing_id, buyer_customer_id, amount_cents, when, utc_now()),
        )
        offer_id = int(cur.lastrowid or 0)
        audit(conn, actor, "offer", "offer", offer_id, f"amount {amount_cents}")
    return get_offer(conn, offer_id)


def get_offer(conn: sqlite3.Connection, offer_id: int) -> dict[str, object]:
    require_positive(offer_id, "offer_id")
    return fetch_one(conn, _OFFER_SELECT + "WHERE o.id = ?", offer_id, "offer")


def list_offers(
    conn: sqlite3.Connection,
    *,
    listing_id: int = 0,
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    require_positive(limit, "limit")
    if status:
        require_choice(status, "status", OFFER_STATUSES)
    rows = conn.execute(
        _OFFER_SELECT + "WHERE (? = 0 OR o.listing_id = ?) AND (? = '' OR o.status = ?) "
        "ORDER BY o.amount_cents DESC, o.id LIMIT ?",
        (listing_id, listing_id, status, status, limit),
    ).fetchall()
    return rows_to_dicts(rows)


def accept_offer(conn: sqlite3.Connection, actor: str, offer_id: int) -> dict[str, object]:
    """Accept one pending offer, rejecting every other pending offer."""
    with write_transaction(conn):
        offer = get_offer(conn, offer_id)
        if offer["status"] != "pending":
            raise StateError(
                "offer_not_pending",
                f"offer {offer_id} is {offer['status']}; only pending " "offers can be accepted",
            )
        listing_id = as_int(offer["listing_id"])
        listing = get_listing(conn, listing_id)
        if listing["status"] not in OPEN_LISTING_STATUSES:
            raise StateError(
                "listing_not_open",
                f"listing {listing_id} is {listing['status']}; its offers " "cannot be accepted",
            )
        accepted = conn.execute(
            "SELECT id FROM offers WHERE listing_id = ? AND status = 'accepted'",
            (listing_id,),
        ).fetchone()
        if accepted is not None:
            raise StateError(
                "offer_already_accepted",
                f"listing {listing_id} already accepted offer {accepted[0]}; "
                "withdraw it before accepting another",
            )
        conn.execute(
            "UPDATE offers SET status = 'rejected' WHERE listing_id = ? "
            "AND status = 'pending' AND id != ?",
            (listing_id, offer_id),
        )
        conn.execute("UPDATE offers SET status = 'accepted' WHERE id = ?", (offer_id,))
        conn.execute("UPDATE listings SET status = 'under_offer' WHERE id = ?", (listing_id,))
        audit(conn, actor, "accept", "offer", offer_id)
    return get_offer(conn, offer_id)


def reject_offer(conn: sqlite3.Connection, actor: str, offer_id: int) -> dict[str, object]:
    with write_transaction(conn):
        offer = get_offer(conn, offer_id)
        if offer["status"] != "pending":
            raise StateError(
                "offer_not_pending",
                f"offer {offer_id} is {offer['status']}; only pending " "offers can be rejected",
            )
        conn.execute("UPDATE offers SET status = 'rejected' WHERE id = ?", (offer_id,))
        audit(conn, actor, "reject", "offer", offer_id)
    return get_offer(conn, offer_id)


def withdraw_offer(conn: sqlite3.Connection, actor: str, offer_id: int) -> dict[str, object]:
    """Withdraw a pending or accepted offer.

    Withdrawing the accepted offer returns an under-offer listing to
    ``listed`` so backup offers can be accepted.
    """
    with write_transaction(conn):
        offer = get_offer(conn, offer_id)
        if offer["status"] not in ("pending", "accepted"):
            raise StateError(
                "offer_not_withdrawable",
                f"offer {offer_id} is {offer['status']} and cannot be withdrawn",
            )
        conn.execute("UPDATE offers SET status = 'withdrawn' WHERE id = ?", (offer_id,))
        if offer["status"] == "accepted":
            conn.execute(
                "UPDATE listings SET status = 'listed' WHERE id = ? " "AND status = 'under_offer'",
                (as_int(offer["listing_id"]),),
            )
        audit(conn, actor, "withdraw", "offer", offer_id)
    return get_offer(conn, offer_id)


def complete_sale(
    conn: sqlite3.Connection,
    actor: str,
    *,
    listing_id: int,
    sale_cents: int,
    due_date: str,
    sold_on: str = "",
) -> dict[str, object]:
    """Complete an under-offer sale and invoice the seller's commission.

    Commission is ``sale_cents * commission_bp // 10000`` (floored). The
    invoice is created even when the commission is zero, so the sale always
    leaves the same paper trail. Vessel ownership moves to the buyer.
    """
    require_positive(sale_cents, "sale_cents")
    parse_date(due_date, "due_date")
    when = sold_on or date.today().isoformat()
    parse_date(when, "sold_on")
    with write_transaction(conn):
        listing = get_listing(conn, listing_id)
        if listing["status"] != "under_offer":
            raise StateError(
                "listing_not_under_offer",
                f"listing {listing_id} is {listing['status']}; a sale needs "
                "an under-offer listing with an accepted offer",
            )
        accepted = conn.execute(
            "SELECT id, buyer_customer_id FROM offers "
            "WHERE listing_id = ? AND status = 'accepted'",
            (listing_id,),
        ).fetchone()
        if accepted is None:
            raise StateError(
                "no_accepted_offer",
                f"listing {listing_id} has no accepted offer to complete",
            )
        commission_cents = sale_cents * as_int(listing["commission_bp"]) // 10000
        seller_id = as_int(listing["seller_customer_id"])
        invoice = create_invoice(
            conn,
            actor,
            customer_id=seller_id,
            due_date=due_date,
            lines=[
                (
                    f"Brokerage commission on {listing['vessel_name']} " f"(listing {listing_id})",
                    1,
                    commission_cents,
                )
            ],
        )
        invoice_id = as_int(invoice["id"])
        conn.execute(
            "UPDATE listings SET status = 'sold', sale_cents = ?, "
            "commission_cents = ?, commission_invoice_id = ?, sold_on = ? "
            "WHERE id = ?",
            (sale_cents, commission_cents, invoice_id, when, listing_id),
        )
        conn.execute(
            "UPDATE vessels SET customer_id = ? WHERE id = ?",
            (int(accepted[1]), as_int(listing["vessel_id"])),
        )
        audit(
            conn,
            actor,
            "sale",
            "listing",
            listing_id,
            f"sale {sale_cents} commission {commission_cents} " f"invoice {invoice_id}",
        )
    return {
        "listing": get_listing(conn, listing_id),
        "invoice": invoice,
        "sale_cents": sale_cents,
        "commission_cents": commission_cents,
    }


def brokerage_report(conn: sqlite3.Connection) -> dict[str, object]:
    """Listing counts by status and commission invoiced on completed sales."""
    counts = {status: 0 for status in LISTING_STATUSES}
    for row in conn.execute("SELECT status, COUNT(*) FROM listings GROUP BY status").fetchall():
        counts[str(row[0])] = int(row[1])
    totals = conn.execute(
        "SELECT COALESCE(SUM(sale_cents), 0), "
        "COALESCE(SUM(commission_cents), 0) FROM listings WHERE status = 'sold'"
    ).fetchone()
    return {
        "by_status": counts,
        "total_listings": sum(counts.values()),
        "sold_count": counts["sold"],
        "total_sale_cents": int(totals[0]),
        "commission_invoiced_cents": int(totals[1]),
    }
