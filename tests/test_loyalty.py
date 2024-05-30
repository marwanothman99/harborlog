import sqlite3
from collections.abc import Iterator

import pytest

from moorwise.billing import create_invoice, issue_invoice, record_payment
from moorwise.errors import ConflictError, NotFoundError, StateError, ValidationError
from moorwise.loyalty import (
    SCHEMA_SQL,
    adjust_points,
    earn_points,
    expire_points,
    get_account,
    list_accounts,
    list_events,
    loyalty_report,
    redeem_points,
    tier_for_lifetime,
)
from moorwise.registry import create_customer
from moorwise.store import connect

ACTOR = "test-operator"


@pytest.fixture()
def conn() -> Iterator[sqlite3.Connection]:
    connection = connect(":memory:")
    connection.executescript(SCHEMA_SQL)
    create_customer(connection, ACTOR, name="Ada", email="ada@example.com")
    create_customer(connection, ACTOR, name="Ben", email="ben@example.com")
    yield connection
    connection.close()


def paid_invoice(conn: sqlite3.Connection, customer_id: int, total_cents: int) -> int:
    invoice = create_invoice(
        conn,
        ACTOR,
        customer_id=customer_id,
        due_date="2027-02-01",
        lines=[("Berth fees", 1, total_cents)],
    )
    invoice_id = int(str(invoice["id"]))
    issue_invoice(conn, ACTOR, invoice_id, "2027-01-01")
    record_payment(
        conn,
        ACTOR,
        invoice_id=invoice_id,
        amount_cents=total_cents,
        method="card",
        received_date="2027-01-15",
    )
    return invoice_id


def test_tier_thresholds_are_inclusive() -> None:
    assert tier_for_lifetime(0) == "bronze"
    assert tier_for_lifetime(999) == "bronze"
    assert tier_for_lifetime(1000) == "silver"
    assert tier_for_lifetime(4999) == "silver"
    assert tier_for_lifetime(5000) == "gold"
    with pytest.raises(ValidationError):
        tier_for_lifetime(-1)


def test_account_default_is_explicit_and_not_created_by_read(
    conn: sqlite3.Connection,
) -> None:
    account = get_account(conn, 1)
    assert account["points"] == 0
    assert account["lifetime_points"] == 0
    assert account["tier"] == "bronze"
    assert account["customer_name"] == "Ada"
    assert account["is_default"] is True
    assert list_accounts(conn) == []
    with pytest.raises(NotFoundError):
        get_account(conn, 99)


def test_earn_floors_to_whole_points_and_only_once(
    conn: sqlite3.Connection,
) -> None:
    invoice_id = paid_invoice(conn, 1, 12345)
    result = earn_points(conn, ACTOR, customer_id=1, invoice_id=invoice_id)
    assert result["points_moved"] == 123
    assert result["points"] == 123
    assert result["lifetime_points"] == 123
    assert result["tier"] == "bronze"
    assert result["is_default"] is False

    with pytest.raises(ConflictError) as caught:
        earn_points(conn, ACTOR, customer_id=1, invoice_id=invoice_id)
    assert caught.value.code == "points_already_earned"
    assert get_account(conn, 1)["points"] == 123


def test_earn_refuses_unpaid_mismatched_and_tiny_invoices(
    conn: sqlite3.Connection,
) -> None:
    draft = create_invoice(
        conn,
        ACTOR,
        customer_id=1,
        due_date="2027-02-01",
        lines=[("Berth fees", 1, 10000)],
    )
    with pytest.raises(StateError) as caught:
        earn_points(conn, ACTOR, customer_id=1, invoice_id=int(str(draft["id"])))
    assert caught.value.code == "invoice_not_paid"

    other = paid_invoice(conn, 2, 10000)
    with pytest.raises(ValidationError) as caught:
        earn_points(conn, ACTOR, customer_id=1, invoice_id=other)
    assert caught.value.code == "invoice_customer_mismatch"

    tiny = paid_invoice(conn, 1, 99)
    with pytest.raises(StateError) as caught:
        earn_points(conn, ACTOR, customer_id=1, invoice_id=tiny)
    assert caught.value.code == "no_points_earned"
    assert get_account(conn, 1)["is_default"] is True


def test_redeem_returns_cent_value_and_never_overdraws(
    conn: sqlite3.Connection,
) -> None:
    earn_points(conn, ACTOR, customer_id=1, invoice_id=paid_invoice(conn, 1, 12345))
    result = redeem_points(conn, ACTOR, customer_id=1, points=23, reference="desk")
    assert result["redeemed_points"] == 23
    assert result["value_cents"] == 23
    assert result["points"] == 100
    assert result["lifetime_points"] == 123

    with pytest.raises(StateError) as caught:
        redeem_points(conn, ACTOR, customer_id=1, points=101)
    assert caught.value.code == "insufficient_points"
    assert get_account(conn, 1)["points"] == 100
    with pytest.raises(ValidationError):
        redeem_points(conn, ACTOR, customer_id=1, points=0)
    with pytest.raises(ValidationError):
        redeem_points(conn, ACTOR, customer_id=1, points=True)  # type: ignore[arg-type]


def test_expire_and_adjust_keep_lifetime_rules(conn: sqlite3.Connection) -> None:
    adjust_points(conn, ACTOR, customer_id=1, points=1000, reference="welcome grant")
    account = get_account(conn, 1)
    assert account["points"] == 1000
    assert account["tier"] == "silver"

    expire_points(conn, ACTOR, customer_id=1, points=400, reference="annual expiry")
    account = get_account(conn, 1)
    assert account["points"] == 600
    assert account["lifetime_points"] == 1000
    assert account["tier"] == "silver"

    adjust_points(conn, ACTOR, customer_id=1, points=-100, reference="correction")
    account = get_account(conn, 1)
    assert account["points"] == 500
    assert account["lifetime_points"] == 1000

    with pytest.raises(StateError):
        expire_points(conn, ACTOR, customer_id=1, points=501)
    with pytest.raises(ValidationError):
        adjust_points(conn, ACTOR, customer_id=1, points=0, reference="noop")
    with pytest.raises(ValidationError):
        adjust_points(conn, ACTOR, customer_id=1, points=5, reference="  ")


def test_gold_promotion_and_event_listing(conn: sqlite3.Connection) -> None:
    earn_points(conn, ACTOR, customer_id=1, invoice_id=paid_invoice(conn, 1, 500000))
    assert get_account(conn, 1)["tier"] == "gold"
    redeem_points(conn, ACTOR, customer_id=1, points=5000)
    account = get_account(conn, 1)
    assert account["points"] == 0
    assert account["tier"] == "gold"

    events = list_events(conn, customer_id=1)
    assert [(event["kind"], event["points"]) for event in events] == [
        ("redeem", -5000),
        ("earn", 5000),
    ]
    assert events[1]["reference"] == "invoice:1"
    assert [event["kind"] for event in list_events(conn, kind="earn")] == ["earn"]
    with pytest.raises(ValidationError):
        list_events(conn, kind="bogus")


def test_report_counts_members_and_liability(conn: sqlite3.Connection) -> None:
    earn_points(conn, ACTOR, customer_id=1, invoice_id=paid_invoice(conn, 1, 12345))
    adjust_points(conn, ACTOR, customer_id=2, points=1000, reference="grant")
    redeem_points(conn, ACTOR, customer_id=1, points=23)
    expire_points(conn, ACTOR, customer_id=2, points=250)

    report = loyalty_report(conn)
    assert report == {
        "members": 2,
        "by_tier": {"bronze": 1, "silver": 1, "gold": 0},
        "outstanding_points": 850,
        "liability_cents": 850,
        "lifetime_points": 1123,
        "points_by_kind": {"earn": 123, "redeem": -23, "expire": -250, "adjust": 1000},
        "events_by_kind": {"earn": 1, "redeem": 1, "expire": 1, "adjust": 1},
    }
    assert [row["customer_id"] for row in list_accounts(conn, tier="silver")] == [2]


def test_empty_report_is_zero_filled(conn: sqlite3.Connection) -> None:
    assert loyalty_report(conn) == {
        "members": 0,
        "by_tier": {"bronze": 0, "silver": 0, "gold": 0},
        "outstanding_points": 0,
        "liability_cents": 0,
        "lifetime_points": 0,
        "points_by_kind": {"earn": 0, "redeem": 0, "expire": 0, "adjust": 0},
        "events_by_kind": {"earn": 0, "redeem": 0, "expire": 0, "adjust": 0},
    }


def test_mutations_are_audited(conn: sqlite3.Connection) -> None:
    earn_points(conn, ACTOR, customer_id=1, invoice_id=paid_invoice(conn, 1, 10000))
    redeem_points(conn, ACTOR, customer_id=1, points=10)
    expire_points(conn, ACTOR, customer_id=1, points=5)
    adjust_points(conn, ACTOR, customer_id=1, points=3, reference="goodwill")
    rows = conn.execute(
        "SELECT action, entity, entity_id FROM audit_log "
        "WHERE entity = 'loyalty_account' ORDER BY id"
    ).fetchall()
    assert [tuple(row) for row in rows] == [
        ("earn", "loyalty_account", 1),
        ("redeem", "loyalty_account", 1),
        ("expire", "loyalty_account", 1),
        ("adjust", "loyalty_account", 1),
    ]
