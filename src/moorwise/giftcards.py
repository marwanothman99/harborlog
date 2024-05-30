"""Gift cards: prepaid balances redeemed against invoices.

A card is a liability until it is spent, expires, or is cancelled, so the
balance is stored on the card and every redemption writes both a payment
row (method ``other``, reference ``gift card <code>``, because the
payments table CHECK has no ``gift_card`` method) and a redemption row
linking card to invoice. The two writes share one transaction with the
balance update, so the liability can never drift from the payments.

Redemption defaults to the smaller of the card balance and the invoice
balance. An explicitly requested amount larger than either is refused,
never clamped: the office decides how much of a card to spend. A card is
redeemable through its expiry date inclusive; the sweep moves cards past
that date to ``expired`` and their remaining balance leaves the
outstanding liability (it is still reported separately, not hidden).
"""

from __future__ import annotations

import secrets
import sqlite3
from datetime import date

from moorwise import store, validate
from moorwise.billing import get_invoice, record_payment
from moorwise.errors import ConflictError, NotFoundError, StateError
from moorwise.registry import get_customer

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS gift_cards (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    initial_cents INTEGER NOT NULL CHECK (initial_cents > 0),
    balance_cents INTEGER NOT NULL CHECK (balance_cents >= 0),
    status TEXT NOT NULL DEFAULT 'active'
        CHECK (status IN ('active', 'redeemed', 'expired', 'cancelled')),
    expires_on TEXT NOT NULL,
    purchased_by_customer_id INTEGER REFERENCES customers(id),
    created_at TEXT NOT NULL,
    CHECK (balance_cents <= initial_cents)
);
CREATE TABLE IF NOT EXISTS gift_card_redemptions (
    id INTEGER PRIMARY KEY,
    card_id INTEGER NOT NULL REFERENCES gift_cards(id),
    invoice_id INTEGER NOT NULL REFERENCES invoices(id),
    amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS gift_cards_status_expiry
    ON gift_cards (status, expires_on);
CREATE INDEX IF NOT EXISTS gift_card_redemptions_card
    ON gift_card_redemptions (card_id, id);
"""

GIFT_CARD_STATUSES = ("active", "redeemed", "expired", "cancelled")

# Unambiguous alphabet: no 0/O or 1/I to misread off a printed card.
_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
_CARD_SELECT = (
    "SELECT g.*, cu.name AS purchased_by_name, "
    "COALESCE((SELECT SUM(amount_cents) FROM gift_card_redemptions "
    "WHERE card_id = g.id), 0) AS redeemed_cents "
    "FROM gift_cards g "
    "LEFT JOIN customers cu ON cu.id = g.purchased_by_customer_id "
)


def _generate_code(conn: sqlite3.Connection) -> str:
    """A fresh ``GC-XXXX-XXXX`` code that no existing card uses."""
    for _ in range(20):
        groups = ["".join(secrets.choice(_CODE_ALPHABET) for _ in range(4)) for _ in range(2)]
        code = f"GC-{groups[0]}-{groups[1]}"
        clash = store.fetch_first(conn, "SELECT id FROM gift_cards WHERE code = ?", (code,))
        if clash is None:
            return code
    raise ConflictError("gift_card_code_exhausted", "could not generate a unique gift card code")


def issue_gift_card(
    conn: sqlite3.Connection,
    actor: str,
    *,
    amount_cents: int,
    expires_on: str,
    code: str = "",
    purchased_by_customer_id: int = 0,
    today: date | None = None,
) -> dict[str, object]:
    """Issue an active card; the code is generated unless one is supplied."""
    validate.require_positive(amount_cents, "amount_cents")
    expiry = validate.parse_date(expires_on, "expires_on")
    if expiry < (today or date.today()):
        raise StateError(
            "gift_card_already_expired",
            f"expires_on {expires_on} is in the past; the card would be born expired",
        )
    clean_code = validate.require_code(code.strip().upper(), "code") if code.strip() else ""
    with store.write_transaction(conn):
        if purchased_by_customer_id:
            get_customer(conn, purchased_by_customer_id)
        if clean_code:
            clash = store.fetch_first(
                conn, "SELECT id FROM gift_cards WHERE code = ?", (clean_code,)
            )
            if clash is not None:
                raise ConflictError(
                    "duplicate_gift_card_code", f"gift card code {clean_code} already exists"
                )
        else:
            clean_code = _generate_code(conn)
        card_id = store.insert_row(
            conn,
            "INSERT INTO gift_cards (code, initial_cents, balance_cents, status, "
            "expires_on, purchased_by_customer_id, created_at) "
            "VALUES (?, ?, ?, 'active', ?, ?, ?)",
            (
                clean_code,
                amount_cents,
                amount_cents,
                expires_on,
                purchased_by_customer_id or None,
                store.utc_now(),
            ),
        )
        store.audit(conn, actor, "issue", "gift_card", card_id, clean_code)
    return get_gift_card(conn, card_id)


def get_gift_card(conn: sqlite3.Connection, card_id: int) -> dict[str, object]:
    return store.fetch_by_id(conn, _CARD_SELECT + "WHERE g.id = ?", card_id, "card_id", "gift_card")


def get_gift_card_by_code(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    clean_code = validate.require_code(code.strip().upper(), "code")
    found = store.row_dict(
        conn.execute(_CARD_SELECT + "WHERE g.code = ?", (clean_code,)).fetchone()
    )
    if found is None:
        raise NotFoundError("gift_card_not_found", f"gift card {clean_code} does not exist")
    return found


def list_gift_cards(
    conn: sqlite3.Connection,
    *,
    status: str = "",
    purchased_by_customer_id: int = 0,
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", GIFT_CARD_STATUSES))
    return store.fetch_all(
        conn,
        _CARD_SELECT
        + "WHERE (? = '' OR g.status = ?) "
        + "AND (? = 0 OR g.purchased_by_customer_id = ?) "
        + "ORDER BY g.id LIMIT ?",
        (status, status, purchased_by_customer_id, purchased_by_customer_id, limit),
    )


def redeem_gift_card(
    conn: sqlite3.Connection,
    actor: str,
    *,
    card_id: int,
    invoice_id: int,
    amount_cents: int = 0,
    received_date: str = "",
    today: date | None = None,
) -> dict[str, object]:
    """Spend a card against an issued/partial invoice.

    ``amount_cents=0`` spends the smaller of the card and invoice
    balances; an explicit amount above either balance is refused.
    """
    if amount_cents:
        validate.require_positive(amount_cents, "amount_cents")
    when = received_date or date.today().isoformat()
    validate.parse_date(when, "received_date")
    with store.write_transaction(conn):
        card = get_gift_card(conn, card_id)
        store.require_state(
            card, "active", "gift_card_not_active", "gift card", card_id, "redeemed"
        )
        if validate.parse_date(str(card["expires_on"]), "expires_on") < (today or date.today()):
            raise StateError(
                "gift_card_expired",
                f"gift card {card_id} expired on {card['expires_on']}",
            )
        invoice = get_invoice(conn, invoice_id)
        store.require_state(
            invoice, ("issued", "partial"), "invoice_not_payable", "invoice", invoice_id
        )
        balance = store.as_int(card["balance_cents"])
        owed = store.as_int(invoice["balance_cents"])
        amount = amount_cents or min(balance, owed)
        if amount > balance:
            raise ConflictError(
                "redemption_exceeds_card_balance",
                f"redemption {amount} exceeds gift card balance {balance}",
            )
        if amount > owed:
            raise ConflictError(
                "redemption_exceeds_invoice_balance",
                f"redemption {amount} exceeds balance {owed} on invoice {invoice_id}",
            )
        paid_invoice = record_payment(
            conn,
            actor,
            invoice_id=invoice_id,
            amount_cents=amount,
            method="other",
            received_date=when,
            reference=f"gift card {card['code']}",
        )
        store.insert_row(
            conn,
            "INSERT INTO gift_card_redemptions (card_id, invoice_id, amount_cents, "
            "created_at) VALUES (?, ?, ?, ?)",
            (card_id, invoice_id, amount, store.utc_now()),
        )
        remaining = balance - amount
        conn.execute(
            "UPDATE gift_cards SET balance_cents = ?, status = ? WHERE id = ?",
            (remaining, "redeemed" if remaining == 0 else "active", card_id),
        )
        store.audit(conn, actor, "redeem", "gift_card", card_id, f"invoice {invoice_id} {amount}")
    return {
        "gift_card": get_gift_card(conn, card_id),
        "invoice": paid_invoice,
        "redeemed_cents": amount,
    }


def cancel_gift_card(conn: sqlite3.Connection, actor: str, card_id: int) -> dict[str, object]:
    """Cancel an untouched card; a partly spent card keeps its liability."""
    with store.write_transaction(conn):
        card = get_gift_card(conn, card_id)
        store.require_state(
            card, "active", "gift_card_not_active", "gift card", card_id, "cancelled"
        )
        if store.as_int(card["redeemed_cents"]) > 0:
            raise StateError(
                "gift_card_already_used",
                f"gift card {card_id} has redemptions and cannot be cancelled",
            )
        conn.execute("UPDATE gift_cards SET status = 'cancelled' WHERE id = ?", (card_id,))
        store.audit(conn, actor, "cancel", "gift_card", card_id, str(card["code"]))
    return get_gift_card(conn, card_id)


def expire_gift_cards(
    conn: sqlite3.Connection, actor: str, today: date | None = None
) -> list[dict[str, object]]:
    """Sweep active cards past their expiry date; returns the expired rows."""
    as_of = (today or date.today()).isoformat()
    with store.write_transaction(conn):
        rows = store.fetch_all(
            conn,
            "SELECT id FROM gift_cards WHERE status = 'active' AND expires_on < ? " "ORDER BY id",
            (as_of,),
        )
        for row in rows:
            card_id = store.as_int(row["id"])
            conn.execute("UPDATE gift_cards SET status = 'expired' WHERE id = ?", (card_id,))
            store.audit(conn, actor, "expire", "gift_card", card_id, as_of)
    return [get_gift_card(conn, store.as_int(row["id"])) for row in rows]


def list_redemptions(conn: sqlite3.Connection, card_id: int) -> list[dict[str, object]]:
    get_gift_card(conn, card_id)
    return store.fetch_all(
        conn,
        "SELECT * FROM gift_card_redemptions WHERE card_id = ? ORDER BY id",
        (card_id,),
    )


def gift_cards_report(conn: sqlite3.Connection) -> dict[str, object]:
    """Liability still owed on active cards, plus lifetime totals."""
    by_status = store.grouped_counts(
        conn,
        "SELECT status, COUNT(*) FROM gift_cards GROUP BY status",
        GIFT_CARD_STATUSES,
    )

    def total(query: str) -> int:
        return store.fetch_count(conn, query)

    return {
        "by_status": by_status,
        "total_cards": sum(by_status.values()),
        "issued_cents": total("SELECT COALESCE(SUM(initial_cents), 0) FROM gift_cards"),
        "outstanding_liability_cents": total(
            "SELECT COALESCE(SUM(balance_cents), 0) FROM gift_cards WHERE status = 'active'"
        ),
        "redeemed_cents": total("SELECT COALESCE(SUM(amount_cents), 0) FROM gift_card_redemptions"),
        "expired_balance_cents": total(
            "SELECT COALESCE(SUM(balance_cents), 0) FROM gift_cards WHERE status = 'expired'"
        ),
        "cancelled_balance_cents": total(
            "SELECT COALESCE(SUM(balance_cents), 0) FROM gift_cards " "WHERE status = 'cancelled'"
        ),
    }
