import sqlite3
from collections.abc import Iterator

import pytest

from moorwise.brokerage import (
    SCHEMA_SQL,
    accept_offer,
    brokerage_report,
    complete_sale,
    create_listing,
    get_listing,
    get_offer,
    list_listings,
    list_offers,
    make_offer,
    reject_offer,
    withdraw_listing,
    withdraw_offer,
)
from moorwise.errors import ConflictError, StateError, ValidationError
from moorwise.registry import create_customer, create_vessel, get_vessel
from moorwise.store import connect

ACTOR = "test-operator"
SELLER = 1
BUYER = 2
OTHER_BUYER = 3
VESSEL = 1


@pytest.fixture()
def conn() -> Iterator[sqlite3.Connection]:
    connection = connect(":memory:")
    connection.executescript(SCHEMA_SQL)
    create_customer(connection, ACTOR, name="Ada", email="ada@example.com")
    create_customer(connection, ACTOR, name="Ben", email="ben@example.com")
    create_customer(connection, ACTOR, name="Cleo", email="cleo@example.com")
    create_vessel(
        connection,
        ACTOR,
        customer_id=SELLER,
        name="Analytical",
        registration="REG-1",
        length_cm=1000,
        beam_cm=350,
        draft_cm=180,
    )
    yield connection
    connection.close()


def listed(conn: sqlite3.Connection, commission_bp: int = 500) -> int:
    listing = create_listing(
        conn,
        ACTOR,
        vessel_id=VESSEL,
        asking_cents=5_000_000,
        commission_bp=commission_bp,
        listed_on="2027-01-05",
    )
    return int(str(listing["id"]))


def offer(conn: sqlite3.Connection, listing_id: int, buyer: int, amount: int) -> int:
    made = make_offer(
        conn,
        ACTOR,
        listing_id=listing_id,
        buyer_customer_id=buyer,
        amount_cents=amount,
        offered_on="2027-01-10",
    )
    return int(str(made["id"]))


def test_create_listing_and_one_open_per_vessel(conn: sqlite3.Connection) -> None:
    listing_id = listed(conn)
    listing = get_listing(conn, listing_id)
    assert listing["status"] == "listed"
    assert listing["asking_cents"] == 5_000_000
    assert listing["commission_bp"] == 500
    assert listing["seller_customer_id"] == SELLER
    assert listing["seller_name"] == "Ada"
    assert listing["vessel_name"] == "Analytical"
    with pytest.raises(ConflictError) as caught:
        listed(conn)
    assert caught.value.code == "vessel_already_listed"
    assert [row["id"] for row in list_listings(conn, status="listed")] == [listing_id]
    assert list_listings(conn, status="sold") == []


def test_listing_validation(conn: sqlite3.Connection) -> None:
    for asking, bp, code in [
        (0, 500, "not_positive"),
        (1000, -1, "negative_value"),
        (1000, 2001, "commission_bp_out_of_range"),
        (1000, True, "negative_value"),
    ]:
        with pytest.raises(ValidationError) as caught:
            create_listing(
                conn,
                ACTOR,
                vessel_id=VESSEL,
                asking_cents=asking,
                commission_bp=bp,  # type: ignore[arg-type]
            )
        assert caught.value.code == code
    # Boundary commission rates are accepted.
    listing_id = listed(conn, commission_bp=2000)
    assert get_listing(conn, listing_id)["commission_bp"] == 2000


def test_offer_rules(conn: sqlite3.Connection) -> None:
    listing_id = listed(conn)
    with pytest.raises(ValidationError) as caught:
        offer(conn, listing_id, SELLER, 4_900_000)
    assert caught.value.code == "buyer_is_seller"
    with pytest.raises(ValidationError):
        offer(conn, listing_id, BUYER, 0)
    first = offer(conn, listing_id, BUYER, 4_800_000)
    with pytest.raises(ConflictError) as caught:
        offer(conn, listing_id, BUYER, 4_850_000)
    assert caught.value.code == "duplicate_pending_offer"
    second = offer(conn, listing_id, OTHER_BUYER, 4_900_000)
    # Highest offer first.
    assert [row["id"] for row in list_offers(conn, listing_id=listing_id)] == [
        second,
        first,
    ]
    withdraw_offer(conn, ACTOR, first)
    assert get_offer(conn, first)["status"] == "withdrawn"
    # A withdrawn offer frees the buyer to offer again.
    third = offer(conn, listing_id, BUYER, 4_950_000)
    assert get_offer(conn, third)["status"] == "pending"


def test_accept_rejects_others_and_blocks_second_accept(
    conn: sqlite3.Connection,
) -> None:
    listing_id = listed(conn)
    first = offer(conn, listing_id, BUYER, 4_800_000)
    second = offer(conn, listing_id, OTHER_BUYER, 4_900_000)
    accept_offer(conn, ACTOR, second)
    assert get_offer(conn, second)["status"] == "accepted"
    assert get_offer(conn, first)["status"] == "rejected"
    assert get_listing(conn, listing_id)["status"] == "under_offer"
    with pytest.raises(StateError) as caught:
        accept_offer(conn, ACTOR, first)
    assert caught.value.code == "offer_not_pending"
    # Backup offers may arrive under offer but cannot be accepted yet.
    backup = offer(conn, listing_id, BUYER, 4_950_000)
    with pytest.raises(StateError) as caught:
        accept_offer(conn, ACTOR, backup)
    assert caught.value.code == "offer_already_accepted"
    # Withdrawing the accepted offer reopens the listing.
    withdraw_offer(conn, ACTOR, second)
    assert get_listing(conn, listing_id)["status"] == "listed"
    accept_offer(conn, ACTOR, backup)
    assert get_listing(conn, listing_id)["status"] == "under_offer"


def test_reject_offer(conn: sqlite3.Connection) -> None:
    listing_id = listed(conn)
    first = offer(conn, listing_id, BUYER, 4_800_000)
    reject_offer(conn, ACTOR, first)
    assert get_offer(conn, first)["status"] == "rejected"
    assert get_listing(conn, listing_id)["status"] == "listed"
    with pytest.raises(StateError):
        reject_offer(conn, ACTOR, first)


def test_complete_sale_invoices_floored_commission(conn: sqlite3.Connection) -> None:
    listing_id = listed(conn, commission_bp=500)
    accepted = offer(conn, listing_id, BUYER, 4_800_001)
    accept_offer(conn, ACTOR, accepted)
    result = complete_sale(
        conn,
        ACTOR,
        listing_id=listing_id,
        sale_cents=4_800_001,
        due_date="2027-02-01",
        sold_on="2027-01-20",
    )
    # 4_800_001 * 500 // 10000 = 240_000 (floored, not 240_001).
    assert result["commission_cents"] == 240_000
    assert result["sale_cents"] == 4_800_001
    invoice = result["invoice"]
    assert isinstance(invoice, dict)
    assert invoice["customer_id"] == SELLER
    assert invoice["total_cents"] == 240_000
    assert invoice["status"] == "draft"
    listing = get_listing(conn, listing_id)
    assert listing["status"] == "sold"
    assert listing["sale_cents"] == 4_800_001
    assert listing["commission_cents"] == 240_000
    assert listing["commission_invoice_id"] == invoice["id"]
    assert listing["sold_on"] == "2027-01-20"
    # Seller snapshot survives the ownership transfer to the buyer.
    assert listing["seller_customer_id"] == SELLER
    assert get_vessel(conn, VESSEL)["customer_id"] == BUYER
    with pytest.raises(StateError) as caught:
        complete_sale(conn, ACTOR, listing_id=listing_id, sale_cents=1, due_date="2027-02-01")
    assert caught.value.code == "listing_not_under_offer"
    with pytest.raises(StateError) as caught:
        withdraw_listing(conn, ACTOR, listing_id)
    assert caught.value.code == "listing_sold"
    with pytest.raises(StateError) as caught:
        offer(conn, listing_id, OTHER_BUYER, 5_000_000)
    assert caught.value.code == "listing_not_open"
    # The new owner may list the vessel again.
    relisted = create_listing(
        conn, ACTOR, vessel_id=VESSEL, asking_cents=5_200_000, commission_bp=400
    )
    assert relisted["seller_customer_id"] == BUYER


def test_complete_sale_needs_accepted_offer(conn: sqlite3.Connection) -> None:
    listing_id = listed(conn)
    offer(conn, listing_id, BUYER, 4_800_000)
    with pytest.raises(StateError) as caught:
        complete_sale(
            conn,
            ACTOR,
            listing_id=listing_id,
            sale_cents=4_800_000,
            due_date="2027-02-01",
        )
    assert caught.value.code == "listing_not_under_offer"
    assert get_listing(conn, listing_id)["status"] == "listed"


def test_zero_commission_sale_still_invoices(conn: sqlite3.Connection) -> None:
    listing_id = listed(conn, commission_bp=0)
    accepted = offer(conn, listing_id, BUYER, 4_800_000)
    accept_offer(conn, ACTOR, accepted)
    result = complete_sale(
        conn,
        ACTOR,
        listing_id=listing_id,
        sale_cents=4_800_000,
        due_date="2027-02-01",
    )
    assert result["commission_cents"] == 0
    invoice = result["invoice"]
    assert isinstance(invoice, dict)
    assert invoice["customer_id"] == SELLER
    assert invoice["total_cents"] == 0


def test_withdraw_listing_withdraws_offers_and_frees_vessel(
    conn: sqlite3.Connection,
) -> None:
    listing_id = listed(conn)
    pending = offer(conn, listing_id, BUYER, 4_800_000)
    accepted = offer(conn, listing_id, OTHER_BUYER, 4_900_000)
    accept_offer(conn, ACTOR, accepted)
    backup = offer(conn, listing_id, BUYER, 4_950_000)
    withdraw_listing(conn, ACTOR, listing_id)
    assert get_listing(conn, listing_id)["status"] == "withdrawn"
    assert get_offer(conn, pending)["status"] == "rejected"
    assert get_offer(conn, accepted)["status"] == "withdrawn"
    assert get_offer(conn, backup)["status"] == "withdrawn"
    with pytest.raises(StateError) as caught:
        withdraw_listing(conn, ACTOR, listing_id)
    assert caught.value.code == "listing_withdrawn"
    with pytest.raises(StateError) as caught:
        offer(conn, listing_id, BUYER, 5_000_000)
    assert caught.value.code == "listing_not_open"
    # The vessel can be listed again after withdrawal.
    assert listed(conn) != listing_id


def test_brokerage_report(conn: sqlite3.Connection) -> None:
    assert brokerage_report(conn) == {
        "by_status": {"listed": 0, "under_offer": 0, "sold": 0, "withdrawn": 0},
        "total_listings": 0,
        "sold_count": 0,
        "total_sale_cents": 0,
        "commission_invoiced_cents": 0,
    }
    listing_id = listed(conn, commission_bp=500)
    accepted = offer(conn, listing_id, BUYER, 4_800_001)
    accept_offer(conn, ACTOR, accepted)
    complete_sale(
        conn,
        ACTOR,
        listing_id=listing_id,
        sale_cents=4_800_001,
        due_date="2027-02-01",
    )
    relisted = create_listing(
        conn, ACTOR, vessel_id=VESSEL, asking_cents=5_200_000, commission_bp=400
    )
    withdraw_listing(conn, ACTOR, int(str(relisted["id"])))
    report = brokerage_report(conn)
    assert report["by_status"] == {
        "listed": 0,
        "under_offer": 0,
        "sold": 1,
        "withdrawn": 1,
    }
    assert report["total_listings"] == 2
    assert report["sold_count"] == 1
    assert report["total_sale_cents"] == 4_800_001
    assert report["commission_invoiced_cents"] == 240_000


def test_audit_trail(conn: sqlite3.Connection) -> None:
    listing_id = listed(conn)
    accepted = offer(conn, listing_id, BUYER, 4_800_000)
    accept_offer(conn, ACTOR, accepted)
    complete_sale(
        conn,
        ACTOR,
        listing_id=listing_id,
        sale_cents=4_800_000,
        due_date="2027-02-01",
    )
    rows = conn.execute(
        "SELECT action, entity FROM audit_log WHERE entity IN ('listing', 'offer') " "ORDER BY id"
    ).fetchall()
    assert [(row[0], row[1]) for row in rows] == [
        ("create", "listing"),
        ("offer", "offer"),
        ("accept", "offer"),
        ("sale", "listing"),
    ]
