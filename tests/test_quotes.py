import sqlite3
from collections.abc import Iterator
from datetime import date

import pytest

from moorwise.bookings import book_reservation, get_reservation
from moorwise.errors import ConflictError, NotFoundError, StateError, ValidationError
from moorwise.quotes import (
    SCHEMA_SQL,
    accept_quote,
    convert_quote,
    create_quote,
    expire_quotes,
    get_quote,
    list_quotes,
    quotes_report,
)
from moorwise.registry import create_berth, create_customer, create_vessel, set_berth_status
from moorwise.store import connect
from moorwise.tariffs import create_rate
from tests.conftest import ACTOR

TODAY = date(2027, 5, 1)


@pytest.fixture()
def seeded() -> Iterator[sqlite3.Connection]:
    connection = connect(":memory:")
    connection.executescript(SCHEMA_SQL)
    create_customer(connection, ACTOR, name="Ada", email="ada@example.com")
    create_customer(connection, ACTOR, name="Bob", email="bob@example.com")
    create_vessel(
        connection,
        ACTOR,
        customer_id=1,
        name="Analytical",
        registration="REG-1",
        length_cm=1000,
        beam_cm=350,
        draft_cm=180,
        insurance_expiry="2028-12-31",
    )
    create_berth(
        connection,
        ACTOR,
        code="A1",
        pontoon="A",
        length_cm=1200,
        beam_cm=450,
        draft_cm=250,
        nightly_cents=4500,
    )
    yield connection
    connection.close()


def _quote(conn: sqlite3.Connection, **overrides: object) -> dict[str, object]:
    kwargs: dict[str, object] = {
        "berth_id": 1,
        "vessel_length_cm": 1000,
        "starts_on": "2027-06-01",
        "ends_on": "2027-06-08",
        "customer_id": 1,
        "today": TODAY,
    }
    kwargs.update(overrides)
    return create_quote(conn, ACTOR, **kwargs)  # type: ignore[arg-type]


def test_quote_pricing_discount_and_deposit(seeded: sqlite3.Connection) -> None:
    quote = _quote(seeded)
    # 7 nights x 4500 = 31500, less 5% length-of-stay discount.
    assert quote["nights"] == 7
    assert quote["nightly_cents"] == 4500
    assert quote["discount_bp"] == 500
    assert quote["total_cents"] == 29925
    assert quote["deposit_cents"] == 5985  # 20% of 29925, exact
    assert quote["status"] == "open"
    assert quote["expires_on"] == "2027-05-15"  # 14 days after issue
    assert quote["berth_code"] == "A1"
    assert quote["customer_name"] == "Ada"
    assert quote["reservation_id"] is None


def test_quote_discount_tiers_and_anonymous(seeded: sqlite3.Connection) -> None:
    short = _quote(seeded, ends_on="2027-06-04", customer_id=None)
    assert short["discount_bp"] == 0
    assert short["total_cents"] == 13500
    assert short["deposit_cents"] == 2700
    assert short["customer_id"] is None
    assert short["customer_name"] is None
    long = _quote(seeded, ends_on="2027-07-01")
    assert long["nights"] == 30
    assert long["discount_bp"] == 2000
    assert long["total_cents"] == 108000  # 135000 less 20%
    assert long["deposit_cents"] == 21600


def test_quote_seasonal_tariff_per_night(seeded: sqlite3.Connection) -> None:
    create_rate(
        seeded,
        ACTOR,
        name="peak",
        starts_on="2027-06-03",
        ends_on="2027-06-05",
        multiplier_basis_points=15000,
    )
    quote = _quote(seeded)
    # 5 standard nights x 4500 + 2 peak nights x 6750 = 36000 gross,
    # less the 5% stay discount.
    assert quote["total_cents"] == 34200
    assert quote["deposit_cents"] == 6840
    # A tariff created after issue never rewrites the frozen quote.
    create_rate(
        seeded,
        ACTOR,
        name="later",
        starts_on="2027-06-05",
        ends_on="2027-06-08",
        multiplier_basis_points=20000,
    )
    assert get_quote(seeded, 1)["total_cents"] == 34200


def test_quote_validation(seeded: sqlite3.Connection) -> None:
    with pytest.raises(ValidationError) as exc:
        _quote(seeded, vessel_length_cm=1151)
    assert exc.value.code == "vessel_does_not_fit"
    # Exactly berth length minus the 50cm clearance still fits.
    assert _quote(seeded, vessel_length_cm=1150)["status"] == "open"
    for bad in (0, 366, True):
        with pytest.raises(ValidationError) as exc:
            _quote(seeded, valid_days=bad)
        assert exc.value.code == "invalid_valid_days"
    with pytest.raises(NotFoundError) as exc:
        _quote(seeded, berth_id=99)
    assert exc.value.code == "berth_not_found"
    with pytest.raises(NotFoundError) as exc:
        _quote(seeded, customer_id=99)
    assert exc.value.code == "customer_not_found"
    with pytest.raises(ValidationError):
        _quote(seeded, ends_on="2027-06-01")
    set_berth_status(seeded, ACTOR, 1, "maintenance")
    with pytest.raises(StateError) as exc:
        _quote(seeded)
    assert exc.value.code == "berth_not_available"


def test_accept_and_expire_boundaries(seeded: sqlite3.Connection) -> None:
    _quote(seeded)
    _quote(seeded, starts_on="2027-07-01", ends_on="2027-07-04")
    # Expiry day itself is still acceptable, and not yet swept.
    assert expire_quotes(seeded, ACTOR, today=date(2027, 5, 15)) == []
    accepted = accept_quote(seeded, ACTOR, 1, today=date(2027, 5, 15))
    assert accepted["status"] == "accepted"
    with pytest.raises(StateError) as exc:
        accept_quote(seeded, ACTOR, 1, today=TODAY)
    assert exc.value.code == "invalid_quote_transition"
    # The day after expiry the open quote is refused and then swept;
    # the accepted quote is never swept.
    with pytest.raises(StateError) as exc:
        accept_quote(seeded, ACTOR, 2, today=date(2027, 5, 16))
    assert exc.value.code == "quote_expired"
    expired = expire_quotes(seeded, ACTOR, today=date(2027, 5, 16))
    assert [row["id"] for row in expired] == [2]
    assert get_quote(seeded, 1)["status"] == "accepted"
    assert expire_quotes(seeded, ACTOR, today=date(2027, 5, 17)) == []


def test_convert_books_at_quoted_total(seeded: sqlite3.Connection) -> None:
    _quote(seeded)
    with pytest.raises(StateError) as exc:
        convert_quote(seeded, ACTOR, 1, vessel_id=1)
    assert exc.value.code == "quote_not_accepted"
    accept_quote(seeded, ACTOR, 1, today=TODAY)
    # Repricing inputs change after acceptance; conversion must not care.
    create_rate(
        seeded,
        ACTOR,
        name="peak",
        starts_on="2027-06-01",
        ends_on="2027-06-08",
        multiplier_basis_points=20000,
    )
    converted = convert_quote(seeded, ACTOR, 1, vessel_id=1)
    assert converted["status"] == "converted"
    reservation = get_reservation(seeded, int(converted["reservation_id"]))  # type: ignore[arg-type]
    assert reservation["status"] == "booked"
    assert reservation["quoted_cents"] == 29925
    assert reservation["deposit_cents"] == 5985
    with pytest.raises(StateError) as exc:
        convert_quote(seeded, ACTOR, 1, vessel_id=1)
    assert exc.value.code == "quote_not_accepted"


def test_convert_customer_mismatch_and_occupied(seeded: sqlite3.Connection) -> None:
    create_vessel(
        seeded,
        ACTOR,
        customer_id=2,
        name="Other",
        registration="REG-2",
        length_cm=900,
        beam_cm=300,
        draft_cm=150,
        insurance_expiry="2028-12-31",
    )
    _quote(seeded)
    accept_quote(seeded, ACTOR, 1, today=TODAY)
    with pytest.raises(ValidationError) as exc:
        convert_quote(seeded, ACTOR, 1, vessel_id=2)
    assert exc.value.code == "quote_customer_mismatch"
    # A firm booking takes the berth first; the quote holds nothing.
    book_reservation(seeded, ACTOR, vessel_id=1, berth_id=1, start="2027-06-03", end="2027-06-05")
    with pytest.raises(ConflictError) as exc:
        convert_quote(seeded, ACTOR, 1, vessel_id=1)
    assert exc.value.code == "berth_occupied"
    assert get_quote(seeded, 1)["status"] == "accepted"


def test_list_and_report(seeded: sqlite3.Connection) -> None:
    assert quotes_report(seeded)["conversion_basis_points"] == 0
    _quote(seeded)
    _quote(seeded, starts_on="2027-06-10", ends_on="2027-06-13")
    _quote(seeded, starts_on="2027-07-01", ends_on="2027-07-08", customer_id=None)
    accept_quote(seeded, ACTOR, 1, today=TODAY)
    convert_quote(seeded, ACTOR, 1, vessel_id=1)
    expire_quotes(seeded, ACTOR, today=date(2027, 5, 16))
    assert [row["id"] for row in list_quotes(seeded, status="expired")] == [2, 3]
    assert [row["id"] for row in list_quotes(seeded, customer_id=1)] == [1, 2]
    with pytest.raises(ValidationError):
        list_quotes(seeded, status="pending")
    report = quotes_report(seeded)
    assert report["total_quotes"] == 3
    assert report["by_status"] == {
        "open": 0,
        "accepted": 0,
        "expired": 2,
        "converted": 1,
    }
    assert report["converted"] == 1
    assert report["conversion_basis_points"] == 3333  # 1 of 3, floored
    assert report["converted_total_cents"] == 29925
    assert report["open_total_cents"] == 0
    assert report["by_month"] == [
        {"month": "2027-06", "quotes": 2, "total_cents": 43425, "converted": 1},
        {"month": "2027-07", "quotes": 1, "total_cents": 29925, "converted": 0},
    ]


def test_audit_sequence(seeded: sqlite3.Connection) -> None:
    _quote(seeded)
    accept_quote(seeded, ACTOR, 1, today=TODAY)
    convert_quote(seeded, ACTOR, 1, vessel_id=1)
    _quote(seeded, starts_on="2027-08-01", ends_on="2027-08-04")
    expire_quotes(seeded, ACTOR, today=date(2027, 5, 16))
    rows = seeded.execute(
        "SELECT action FROM audit_log WHERE entity = 'quote' ORDER BY id"
    ).fetchall()
    assert [row[0] for row in rows] == ["create", "accept", "convert", "create", "expire"]
