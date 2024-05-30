import re
import sqlite3
from collections.abc import Iterator
from datetime import date

import pytest

from moorwise.billing import create_invoice, get_invoice, issue_invoice
from moorwise.errors import ConflictError, NotFoundError, StateError, ValidationError
from moorwise.giftcards import (
    SCHEMA_SQL,
    cancel_gift_card,
    expire_gift_cards,
    get_gift_card,
    get_gift_card_by_code,
    gift_cards_report,
    issue_gift_card,
    list_gift_cards,
    list_redemptions,
    redeem_gift_card,
)
from moorwise.registry import create_customer
from moorwise.store import connect
from tests.conftest import ACTOR

TODAY = date(2027, 1, 1)


@pytest.fixture()
def conn() -> Iterator[sqlite3.Connection]:
    connection = connect(":memory:")
    connection.executescript(SCHEMA_SQL)
    create_customer(connection, ACTOR, name="Ada Lovelace", email="ada@example.com")
    yield connection
    connection.close()


def _issue(conn: sqlite3.Connection, **overrides: object) -> dict[str, object]:
    kwargs: dict[str, object] = {
        "amount_cents": 10000,
        "expires_on": "2027-12-31",
        "today": TODAY,
    }
    kwargs.update(overrides)
    return issue_gift_card(conn, ACTOR, **kwargs)  # type: ignore[arg-type]


def _invoice(conn: sqlite3.Connection, amount_cents: int, *, issue: bool = True) -> int:
    invoice = create_invoice(
        conn,
        ACTOR,
        customer_id=1,
        due_date="2027-02-01",
        lines=[("Berth fees", 1, amount_cents)],
    )
    invoice_id = int(str(invoice["id"]))
    if issue:
        issue_invoice(conn, ACTOR, invoice_id, "2027-01-15")
    return invoice_id


def _redeem(conn: sqlite3.Connection, **overrides: object) -> dict[str, object]:
    kwargs: dict[str, object] = {
        "card_id": 1,
        "invoice_id": 1,
        "received_date": "2027-01-20",
        "today": date(2027, 1, 20),
    }
    kwargs.update(overrides)
    return redeem_gift_card(conn, ACTOR, **kwargs)  # type: ignore[arg-type]


def test_issue_supplied_code_is_normalized(conn: sqlite3.Connection) -> None:
    card = _issue(conn, code=" marina-50 ", purchased_by_customer_id=1)
    assert card["code"] == "MARINA-50"
    assert card["status"] == "active"
    assert card["initial_cents"] == 10000
    assert card["balance_cents"] == 10000
    assert card["redeemed_cents"] == 0
    assert card["purchased_by_name"] == "Ada Lovelace"
    assert get_gift_card_by_code(conn, "marina-50")["id"] == 1


def test_issue_generated_codes_are_unique_and_formatted(conn: sqlite3.Connection) -> None:
    first = _issue(conn)
    second = _issue(conn)
    assert first["code"] != second["code"]
    for card in (first, second):
        assert re.fullmatch(r"GC-[A-Z2-9]{4}-[A-Z2-9]{4}", str(card["code"]))
        assert card["purchased_by_customer_id"] is None
        assert card["purchased_by_name"] is None


def test_issue_refusals(conn: sqlite3.Connection) -> None:
    _issue(conn, code="DUP-1")
    with pytest.raises(ConflictError) as excinfo:
        _issue(conn, code="dup-1")
    assert excinfo.value.code == "duplicate_gift_card_code"
    with pytest.raises(ValidationError) as excinfo:
        _issue(conn, code="bad code!")
    assert excinfo.value.code == "invalid_code"
    for bad_amount in (0, -500, True):
        with pytest.raises(ValidationError) as excinfo:
            _issue(conn, amount_cents=bad_amount)
        assert excinfo.value.code == "not_positive"
    with pytest.raises(StateError) as excinfo:
        _issue(conn, expires_on="2026-12-31")
    assert excinfo.value.code == "gift_card_already_expired"
    with pytest.raises(NotFoundError) as excinfo:
        _issue(conn, purchased_by_customer_id=99)
    assert excinfo.value.code == "customer_not_found"
    # Only the first card exists: every refusal left no row behind.
    assert [card["code"] for card in list_gift_cards(conn)] == ["DUP-1"]


def test_redeem_defaults_to_smaller_of_card_and_invoice(conn: sqlite3.Connection) -> None:
    _issue(conn, code="GC-TEST-1")
    invoice_id = _invoice(conn, 6000)
    result = _redeem(conn, invoice_id=invoice_id)
    assert result["redeemed_cents"] == 6000
    card = result["gift_card"]
    assert isinstance(card, dict)
    assert card["balance_cents"] == 4000
    assert card["status"] == "active"
    assert card["redeemed_cents"] == 6000
    invoice = result["invoice"]
    assert isinstance(invoice, dict)
    assert invoice["status"] == "paid"
    assert invoice["balance_cents"] == 0
    payment = conn.execute(
        "SELECT amount_cents, method, reference FROM payments WHERE invoice_id = ?",
        (invoice_id,),
    ).fetchone()
    assert tuple(payment) == (6000, "other", "gift card GC-TEST-1")
    redemptions = list_redemptions(conn, 1)
    assert len(redemptions) == 1
    assert redemptions[0]["amount_cents"] == 6000
    assert redemptions[0]["invoice_id"] == invoice_id


def test_redeem_explicit_partial_amounts_until_redeemed(conn: sqlite3.Connection) -> None:
    _issue(conn, amount_cents=5000)
    invoice_id = _invoice(conn, 9000)
    result = _redeem(conn, invoice_id=invoice_id, amount_cents=2000)
    assert result["redeemed_cents"] == 2000
    invoice = result["invoice"]
    assert isinstance(invoice, dict)
    assert invoice["status"] == "partial"
    assert invoice["balance_cents"] == 7000
    # Spending the rest of the card flips it to redeemed.
    result = _redeem(conn, invoice_id=invoice_id)
    assert result["redeemed_cents"] == 3000
    card = result["gift_card"]
    assert isinstance(card, dict)
    assert card["balance_cents"] == 0
    assert card["status"] == "redeemed"
    assert get_invoice(conn, invoice_id)["balance_cents"] == 4000
    with pytest.raises(StateError) as excinfo:
        _redeem(conn, invoice_id=invoice_id)
    assert excinfo.value.code == "gift_card_not_active"


def test_redeem_explicit_amount_is_never_clamped(conn: sqlite3.Connection) -> None:
    _issue(conn, amount_cents=5000)
    invoice_id = _invoice(conn, 9000)
    with pytest.raises(ConflictError) as excinfo:
        _redeem(conn, invoice_id=invoice_id, amount_cents=5001)
    assert excinfo.value.code == "redemption_exceeds_card_balance"
    small_invoice = _invoice(conn, 3000)
    with pytest.raises(ConflictError) as excinfo:
        _redeem(conn, invoice_id=small_invoice, amount_cents=3001)
    assert excinfo.value.code == "redemption_exceeds_invoice_balance"
    # Both refusals left card, invoices, and payments untouched.
    assert get_gift_card(conn, 1)["balance_cents"] == 5000
    assert get_invoice(conn, invoice_id)["paid_cents"] == 0
    assert get_invoice(conn, small_invoice)["paid_cents"] == 0
    assert list_redemptions(conn, 1) == []


def test_redeem_needs_payable_invoice(conn: sqlite3.Connection) -> None:
    _issue(conn)
    draft_id = _invoice(conn, 4000, issue=False)
    with pytest.raises(StateError) as excinfo:
        _redeem(conn, invoice_id=draft_id)
    assert excinfo.value.code == "invoice_not_payable"
    with pytest.raises(NotFoundError) as excinfo:
        _redeem(conn, invoice_id=99)
    assert excinfo.value.code == "invoice_not_found"
    with pytest.raises(NotFoundError) as excinfo:
        _redeem(conn, card_id=99)
    assert excinfo.value.code == "gift_card_not_found"


def test_expiry_sweep_and_redeem_after_expiry(conn: sqlite3.Connection) -> None:
    _issue(conn, amount_cents=7000, expires_on="2027-06-30")
    _issue(conn, amount_cents=3000, expires_on="2027-12-31")
    invoice_id = _invoice(conn, 9000)
    # Redeemable through the expiry date itself.
    result = _redeem(conn, invoice_id=invoice_id, amount_cents=1000, today=date(2027, 6, 30))
    assert result["redeemed_cents"] == 1000
    with pytest.raises(StateError) as excinfo:
        _redeem(conn, invoice_id=invoice_id, today=date(2027, 7, 1))
    assert excinfo.value.code == "gift_card_expired"
    expired = expire_gift_cards(conn, ACTOR, date(2027, 7, 1))
    assert [card["id"] for card in expired] == [1]
    assert expired[0]["status"] == "expired"
    assert expired[0]["balance_cents"] == 6000
    # The sweep is idempotent and leaves the live card alone.
    assert expire_gift_cards(conn, ACTOR, date(2027, 7, 1)) == []
    assert get_gift_card(conn, 2)["status"] == "active"


def test_cancel_only_untouched_cards(conn: sqlite3.Connection) -> None:
    _issue(conn, amount_cents=8000)
    _issue(conn, amount_cents=8000)
    cancelled = cancel_gift_card(conn, ACTOR, 1)
    assert cancelled["status"] == "cancelled"
    assert cancelled["balance_cents"] == 8000
    with pytest.raises(StateError) as excinfo:
        cancel_gift_card(conn, ACTOR, 1)
    assert excinfo.value.code == "gift_card_not_active"
    invoice_id = _invoice(conn, 9000)
    _redeem(conn, card_id=2, invoice_id=invoice_id, amount_cents=1)
    with pytest.raises(StateError) as excinfo:
        cancel_gift_card(conn, ACTOR, 2)
    assert excinfo.value.code == "gift_card_already_used"
    assert get_gift_card(conn, 2)["status"] == "active"


def test_list_filters(conn: sqlite3.Connection) -> None:
    _issue(conn, purchased_by_customer_id=1)
    _issue(conn)
    cancel_gift_card(conn, ACTOR, 2)
    assert [card["id"] for card in list_gift_cards(conn, status="active")] == [1]
    assert [card["id"] for card in list_gift_cards(conn, status="cancelled")] == [2]
    assert [card["id"] for card in list_gift_cards(conn, purchased_by_customer_id=1)] == [1]
    with pytest.raises(ValidationError):
        list_gift_cards(conn, status="lost")
    with pytest.raises(NotFoundError) as excinfo:
        get_gift_card_by_code(conn, "NOPE-1")
    assert excinfo.value.code == "gift_card_not_found"
    with pytest.raises(NotFoundError):
        list_redemptions(conn, 99)


def test_report_exact_totals(conn: sqlite3.Connection) -> None:
    assert gift_cards_report(conn) == {
        "by_status": {"active": 0, "redeemed": 0, "expired": 0, "cancelled": 0},
        "total_cards": 0,
        "issued_cents": 0,
        "outstanding_liability_cents": 0,
        "redeemed_cents": 0,
        "expired_balance_cents": 0,
        "cancelled_balance_cents": 0,
    }
    _issue(conn, amount_cents=10000)  # stays active, partly spent
    _issue(conn, amount_cents=5000)  # fully redeemed
    _issue(conn, amount_cents=7000, expires_on="2027-06-30")  # expires untouched
    _issue(conn, amount_cents=2000)  # cancelled untouched
    invoice_id = _invoice(conn, 20000)
    _redeem(conn, card_id=1, invoice_id=invoice_id, amount_cents=4000)
    _redeem(conn, card_id=2, invoice_id=invoice_id)
    expire_gift_cards(conn, ACTOR, date(2027, 7, 1))
    cancel_gift_card(conn, ACTOR, 4)
    assert gift_cards_report(conn) == {
        "by_status": {"active": 1, "redeemed": 1, "expired": 1, "cancelled": 1},
        "total_cards": 4,
        "issued_cents": 24000,
        # Only card 1 still owes 10000 - 4000.
        "outstanding_liability_cents": 6000,
        "redeemed_cents": 9000,
        "expired_balance_cents": 7000,
        "cancelled_balance_cents": 2000,
    }


def test_audit_trail(conn: sqlite3.Connection) -> None:
    _issue(conn, code="GC-AUDIT", expires_on="2027-06-30")
    invoice_id = _invoice(conn, 4000)
    _redeem(conn, invoice_id=invoice_id, amount_cents=1500)
    expire_gift_cards(conn, ACTOR, date(2027, 7, 1))
    _issue(conn, code="GC-AUDIT-2")
    cancel_gift_card(conn, ACTOR, 2)
    rows = conn.execute(
        "SELECT action, entity, entity_id, detail FROM audit_log "
        "WHERE entity = 'gift_card' ORDER BY id"
    ).fetchall()
    assert [tuple(row) for row in rows] == [
        ("issue", "gift_card", 1, "GC-AUDIT"),
        ("redeem", "gift_card", 1, f"invoice {invoice_id} 1500"),
        ("expire", "gift_card", 1, "2027-07-01"),
        ("issue", "gift_card", 2, "GC-AUDIT-2"),
        ("cancel", "gift_card", 2, "GC-AUDIT-2"),
    ]
