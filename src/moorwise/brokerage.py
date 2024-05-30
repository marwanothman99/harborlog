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

from moorwise import store, validate
from moorwise.billing import create_invoice
from moorwise.errors import StateError, ValidationError
from moorwise.registry import get_customer, get_vessel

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
    validate.require_positive(asking_cents, "asking_cents")
    validate.require_non_negative(commission_bp, "commission_bp")
    if commission_bp > MAX_COMMISSION_BP:
        raise ValidationError(
            "commission_bp_out_of_range",
            f"commission_bp must be between 0 and {MAX_COMMISSION_BP}, " f"got {commission_bp}",
        )
    when = listed_on or date.today().isoformat()
    validate.parse_date(when, "listed_on")
    with store.write_transaction(conn):
        vessel = get_vessel(conn, vessel_id)
        store.require_state(vessel, "active", "vessel_not_active", "vessel", vessel_id)
        store.require_no_clash(
            conn,
            "SELECT id FROM listings WHERE vessel_id = ? "
            "AND status IN ('listed', 'under_offer')",
            (vessel_id,),
            "vessel_already_listed",
            f"vessel {vessel_id} already has open listing " "{clash}; withdraw or sell it first",
        )
        listing_id = store.insert_row(
            conn,
            "INSERT INTO listings (vessel_id, seller_customer_id, asking_cents, "
            "commission_bp, status, listed_on, created_at) "
            "VALUES (?, ?, ?, ?, 'listed', ?, ?)",
            (
                vessel_id,
                store.as_int(vessel["customer_id"]),
                asking_cents,
                commission_bp,
                when,
                store.utc_now(),
            ),
        )
        store.audit(
            conn,
            actor,
            "create",
            "listing",
            listing_id,
            f"asking {asking_cents} commission_bp {commission_bp}",
        )
    return get_listing(conn, listing_id)


def get_listing(conn: sqlite3.Connection, listing_id: int) -> dict[str, object]:
    return store.fetch_by_id(
        conn, _LISTING_SELECT + "WHERE l.id = ?", listing_id, "listing_id", "listing"
    )


def list_listings(
    conn: sqlite3.Connection,
    *,
    vessel_id: int = 0,
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", LISTING_STATUSES))
    return store.fetch_all(
        conn,
        _LISTING_SELECT + "WHERE (? = 0 OR l.vessel_id = ?) AND (? = '' OR l.status = ?) "
        "ORDER BY l.id LIMIT ?",
        (vessel_id, vessel_id, status, status, limit),
    )


def withdraw_listing(conn: sqlite3.Connection, actor: str, listing_id: int) -> dict[str, object]:
    """Withdraw an open listing; its live offers are withdrawn with it."""
    with store.write_transaction(conn):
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
        store.set_status(
            conn, actor, "listings", listing_id, "withdrawn", action="withdraw", detail=""
        )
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
    validate.require_positive(amount_cents, "amount_cents")
    when = offered_on or date.today().isoformat()
    validate.parse_date(when, "offered_on")
    with store.write_transaction(conn):
        listing = get_listing(conn, listing_id)
        store.require_state(
            listing, OPEN_LISTING_STATUSES, "listing_not_open", "listing", listing_id
        )
        buyer = get_customer(conn, buyer_customer_id)
        store.require_state(buyer, "active", "customer_not_active", "customer", buyer_customer_id)
        if buyer_customer_id == store.as_int(listing["seller_customer_id"]):
            raise ValidationError(
                "buyer_is_seller",
                f"customer {buyer_customer_id} owns the vessel and cannot "
                "offer on their own listing",
            )
        store.require_no_clash(
            conn,
            "SELECT id FROM offers WHERE listing_id = ? "
            "AND buyer_customer_id = ? AND status = 'pending'",
            (listing_id, buyer_customer_id),
            "duplicate_pending_offer",
            f"customer {buyer_customer_id} already has pending offer "
            f"{{clash}} on listing {listing_id}; withdraw it first",
        )
        offer_id = store.insert_row(
            conn,
            "INSERT INTO offers (listing_id, buyer_customer_id, amount_cents, "
            "status, offered_on, created_at) "
            "VALUES (?, ?, ?, 'pending', ?, ?)",
            (listing_id, buyer_customer_id, amount_cents, when, store.utc_now()),
        )
        store.audit(conn, actor, "offer", "offer", offer_id, f"amount {amount_cents}")
    return get_offer(conn, offer_id)


def get_offer(conn: sqlite3.Connection, offer_id: int) -> dict[str, object]:
    return store.fetch_by_id(conn, _OFFER_SELECT + "WHERE o.id = ?", offer_id, "offer_id", "offer")


def list_offers(
    conn: sqlite3.Connection,
    *,
    listing_id: int = 0,
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", OFFER_STATUSES))
    return store.fetch_all(
        conn,
        _OFFER_SELECT + "WHERE (? = 0 OR o.listing_id = ?) AND (? = '' OR o.status = ?) "
        "ORDER BY o.amount_cents DESC, o.id LIMIT ?",
        (listing_id, listing_id, status, status, limit),
    )


def accept_offer(conn: sqlite3.Connection, actor: str, offer_id: int) -> dict[str, object]:
    """Accept one pending offer, rejecting every other pending offer."""
    with store.write_transaction(conn):
        offer = get_offer(conn, offer_id)
        store.require_state(offer, "pending", "offer_not_pending", "offer", offer_id)
        listing_id = store.as_int(offer["listing_id"])
        listing = get_listing(conn, listing_id)
        store.require_state(
            listing, OPEN_LISTING_STATUSES, "listing_not_open", "listing", listing_id
        )
        accepted = store.fetch_first(
            conn,
            "SELECT id FROM offers WHERE listing_id = ? AND status = 'accepted'",
            (listing_id,),
        )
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
        store.set_status(conn, actor, "offers", offer_id, "accepted", action="accept", detail="")
        conn.execute("UPDATE listings SET status = 'under_offer' WHERE id = ?", (listing_id,))
    return get_offer(conn, offer_id)


def reject_offer(conn: sqlite3.Connection, actor: str, offer_id: int) -> dict[str, object]:
    with store.write_transaction(conn):
        offer = get_offer(conn, offer_id)
        store.require_state(offer, "pending", "offer_not_pending", "offer", offer_id)
        store.set_status(conn, actor, "offers", offer_id, "rejected", action="reject", detail="")
    return get_offer(conn, offer_id)


def withdraw_offer(conn: sqlite3.Connection, actor: str, offer_id: int) -> dict[str, object]:
    """Withdraw a pending or accepted offer.

    Withdrawing the accepted offer returns an under-offer listing to
    ``listed`` so backup offers can be accepted.
    """
    with store.write_transaction(conn):
        offer = get_offer(conn, offer_id)
        store.require_state(
            offer, ("pending", "accepted"), "offer_not_withdrawable", "offer", offer_id
        )
        store.set_status(conn, actor, "offers", offer_id, "withdrawn", action="withdraw", detail="")
        if offer["status"] == "accepted":
            conn.execute(
                "UPDATE listings SET status = 'listed' WHERE id = ? " "AND status = 'under_offer'",
                (store.as_int(offer["listing_id"]),),
            )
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
    validate.require_positive(sale_cents, "sale_cents")
    validate.parse_date(due_date, "due_date")
    when = sold_on or date.today().isoformat()
    validate.parse_date(when, "sold_on")
    with store.write_transaction(conn):
        listing = get_listing(conn, listing_id)
        store.require_state(
            listing, "under_offer", "listing_not_under_offer", "listing", listing_id
        )
        accepted = store.fetch_first(
            conn,
            "SELECT id, buyer_customer_id FROM offers "
            "WHERE listing_id = ? AND status = 'accepted'",
            (listing_id,),
        )
        if accepted is None:
            raise StateError(
                "no_accepted_offer",
                f"listing {listing_id} has no accepted offer to complete",
            )
        commission_cents = sale_cents * store.as_int(listing["commission_bp"]) // 10000
        seller_id = store.as_int(listing["seller_customer_id"])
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
        invoice_id = store.as_int(invoice["id"])
        conn.execute(
            "UPDATE listings SET status = 'sold', sale_cents = ?, "
            "commission_cents = ?, commission_invoice_id = ?, sold_on = ? "
            "WHERE id = ?",
            (sale_cents, commission_cents, invoice_id, when, listing_id),
        )
        conn.execute(
            "UPDATE vessels SET customer_id = ? WHERE id = ?",
            (int(accepted[1]), store.as_int(listing["vessel_id"])),
        )
        store.audit(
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
    counts = store.grouped_counts(
        conn, "SELECT status, COUNT(*) FROM listings GROUP BY status", LISTING_STATUSES
    )
    return {
        "by_status": counts,
        "total_listings": sum(counts.values()),
        "sold_count": counts["sold"],
        "total_sale_cents": store.fetch_count(
            conn,
            "SELECT COALESCE(SUM(sale_cents), 0) FROM listings WHERE status = 'sold'",
        ),
        "commission_invoiced_cents": store.fetch_count(
            conn,
            "SELECT COALESCE(SUM(commission_cents), 0) FROM listings WHERE status = 'sold'",
        ),
    }
