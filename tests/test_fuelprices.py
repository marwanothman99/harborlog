import sqlite3
from collections.abc import Iterator
from datetime import date, datetime

import pytest

from moorwise.errors import ConflictError, NotFoundError, ValidationError
from moorwise.fuelprices import (
    SCHEMA_SQL,
    get_price,
    list_prices,
    price_change_report,
    price_on,
    set_price,
)
from moorwise.store import connect

ACTOR = "test-operator"


@pytest.fixture()
def conn() -> Iterator[sqlite3.Connection]:
    connection = connect(":memory:")
    connection.executescript(SCHEMA_SQL)
    yield connection
    connection.close()


def seed(conn: sqlite3.Connection) -> None:
    set_price(
        conn,
        ACTOR,
        fuel_type="diesel",
        price_cents_per_litre=180,
        effective_on="2027-01-01",
    )
    set_price(
        conn,
        ACTOR,
        fuel_type="diesel",
        price_cents_per_litre=198,
        effective_on="2027-02-01",
    )
    set_price(
        conn,
        ACTOR,
        fuel_type="diesel",
        price_cents_per_litre=190,
        effective_on="2027-03-01",
    )
    set_price(
        conn,
        ACTOR,
        fuel_type="petrol",
        price_cents_per_litre=200,
        effective_on="2027-01-15",
    )


def test_set_and_get_price(conn: sqlite3.Connection) -> None:
    row = set_price(
        conn,
        ACTOR,
        fuel_type="diesel",
        price_cents_per_litre=185,
        effective_on="2027-01-01",
    )
    assert row["id"] == 1
    assert row["fuel_type"] == "diesel"
    assert row["price_cents_per_litre"] == 185
    assert row["effective_on"] == "2027-01-01"
    assert get_price(conn, 1) == row
    with pytest.raises(NotFoundError) as exc:
        get_price(conn, 99)
    assert exc.value.code == "fuel_price_not_found"


def test_set_price_validation(conn: sqlite3.Connection) -> None:
    with pytest.raises(ValidationError) as exc:
        set_price(
            conn,
            ACTOR,
            fuel_type="kerosene",
            price_cents_per_litre=180,
            effective_on="2027-01-01",
        )
    assert exc.value.code == "invalid_choice"
    for bad_price in (0, -5):
        with pytest.raises(ValidationError) as exc:
            set_price(
                conn,
                ACTOR,
                fuel_type="diesel",
                price_cents_per_litre=bad_price,
                effective_on="2027-01-01",
            )
        assert exc.value.code == "not_positive"
    with pytest.raises(ValidationError) as exc:
        set_price(
            conn,
            ACTOR,
            fuel_type="diesel",
            price_cents_per_litre=True,  # type: ignore[arg-type]
            effective_on="2027-01-01",
        )
    assert exc.value.code == "invalid_integer"
    with pytest.raises(ValidationError) as exc:
        set_price(
            conn,
            ACTOR,
            fuel_type="diesel",
            price_cents_per_litre=180,
            effective_on="2027-1-1",
        )
    assert exc.value.code == "invalid_date"
    assert list_prices(conn) == []


def test_duplicate_same_day_refused(conn: sqlite3.Connection) -> None:
    seed(conn)
    with pytest.raises(ConflictError) as exc:
        set_price(
            conn,
            ACTOR,
            fuel_type="diesel",
            price_cents_per_litre=175,
            effective_on="2027-02-01",
        )
    assert exc.value.code == "duplicate_fuel_price"
    # The other fuel type may still price that day, and the original stands.
    set_price(
        conn,
        ACTOR,
        fuel_type="petrol",
        price_cents_per_litre=210,
        effective_on="2027-02-01",
    )
    assert price_on(conn, "diesel", date(2027, 2, 1))["price_cents_per_litre"] == 198  # type: ignore[index]


def test_price_on_boundaries(conn: sqlite3.Connection) -> None:
    seed(conn)
    assert price_on(conn, "diesel", date(2026, 12, 31)) is None
    assert price_on(conn, "petrol", date(2027, 1, 14)) is None
    first = price_on(conn, "diesel", date(2027, 1, 1))
    assert first is not None and first["price_cents_per_litre"] == 180
    # The day before a change still carries the old price; the day itself
    # and every day after carry the new one until superseded.
    before = price_on(conn, "diesel", date(2027, 1, 31))
    assert before is not None and before["price_cents_per_litre"] == 180
    changed = price_on(conn, "diesel", date(2027, 2, 1))
    assert changed is not None and changed["price_cents_per_litre"] == 198
    later = price_on(conn, "diesel", date(2028, 6, 1))
    assert later is not None and later["price_cents_per_litre"] == 190
    with pytest.raises(ValidationError) as exc:
        price_on(conn, "kerosene", date(2027, 1, 1))
    assert exc.value.code == "invalid_choice"
    with pytest.raises(ValidationError) as exc:
        price_on(conn, "diesel", datetime(2027, 1, 1, 9, 0))  # type: ignore[arg-type]
    assert exc.value.code == "invalid_date"


def test_list_prices(conn: sqlite3.Connection) -> None:
    seed(conn)
    everything = list_prices(conn)
    assert [(row["fuel_type"], row["effective_on"]) for row in everything] == [
        ("diesel", "2027-01-01"),
        ("diesel", "2027-02-01"),
        ("diesel", "2027-03-01"),
        ("petrol", "2027-01-15"),
    ]
    diesel = list_prices(conn, fuel_type="diesel", limit=2)
    assert [row["price_cents_per_litre"] for row in diesel] == [180, 198]
    with pytest.raises(ValidationError) as exc:
        list_prices(conn, fuel_type="kerosene")
    assert exc.value.code == "invalid_choice"
    with pytest.raises(ValidationError) as exc:
        list_prices(conn, limit=0)
    assert exc.value.code == "not_positive"


def test_price_change_report(conn: sqlite3.Connection) -> None:
    seed(conn)
    report = price_change_report(conn)
    assert report["from_on"] is None
    assert report["to_on"] is None
    by_type = report["by_fuel_type"]
    assert isinstance(by_type, dict)
    # Diesel 180 -> 198 -> 190: mean 568/3 = 189.33 -> 189 half-up,
    # change (190-180)/180 = 555.55bp floored to 555.
    assert by_type["diesel"] == {
        "fuel_type": "diesel",
        "entries": 3,
        "first_effective_on": "2027-01-01",
        "first_cents_per_litre": 180,
        "last_effective_on": "2027-03-01",
        "last_cents_per_litre": 190,
        "min_cents_per_litre": 180,
        "max_cents_per_litre": 198,
        "average_cents_per_litre": 189,
        "change_basis_points": 555,
    }
    # A single price is its own first and last: no change.
    assert by_type["petrol"] == {
        "fuel_type": "petrol",
        "entries": 1,
        "first_effective_on": "2027-01-15",
        "first_cents_per_litre": 200,
        "last_effective_on": "2027-01-15",
        "last_cents_per_litre": 200,
        "min_cents_per_litre": 200,
        "max_cents_per_litre": 200,
        "average_cents_per_litre": 200,
        "change_basis_points": 0,
    }


def test_price_change_report_range_and_fall(conn: sqlite3.Connection) -> None:
    seed(conn)
    report = price_change_report(
        conn,
        fuel_type="diesel",
        from_on=date(2027, 2, 1),
        to_on=date(2027, 3, 1),
    )
    assert report["from_on"] == "2027-02-01"
    assert report["to_on"] == "2027-03-01"
    by_type = report["by_fuel_type"]
    assert isinstance(by_type, dict)
    assert list(by_type) == ["diesel"]
    diesel = by_type["diesel"]
    assert diesel["entries"] == 2
    # Mean of 198 and 190 is exactly 194; the fall 198 -> 190 is
    # -80000/198 = -404.04bp, floored to -405, never rounded towards zero.
    assert diesel["average_cents_per_litre"] == 194
    assert diesel["change_basis_points"] == -405


def test_price_change_report_empty(conn: sqlite3.Connection) -> None:
    report = price_change_report(conn, from_on=date(2027, 1, 1), to_on=date(2027, 1, 31))
    by_type = report["by_fuel_type"]
    assert isinstance(by_type, dict)
    for fuel in ("diesel", "petrol"):
        assert by_type[fuel] == {
            "fuel_type": fuel,
            "entries": 0,
            "first_effective_on": None,
            "first_cents_per_litre": None,
            "last_effective_on": None,
            "last_cents_per_litre": None,
            "min_cents_per_litre": None,
            "max_cents_per_litre": None,
            "average_cents_per_litre": None,
            "change_basis_points": None,
        }
    with pytest.raises(ValidationError) as exc:
        price_change_report(conn, from_on=date(2027, 2, 1), to_on=date(2027, 1, 1))
    assert exc.value.code == "invalid_interval"
    with pytest.raises(ValidationError) as exc:
        price_change_report(conn, fuel_type="kerosene")
    assert exc.value.code == "invalid_choice"


def test_average_rounds_half_up(conn: sqlite3.Connection) -> None:
    set_price(
        conn,
        ACTOR,
        fuel_type="diesel",
        price_cents_per_litre=180,
        effective_on="2027-01-01",
    )
    set_price(
        conn,
        ACTOR,
        fuel_type="diesel",
        price_cents_per_litre=185,
        effective_on="2027-02-01",
    )
    by_type = price_change_report(conn, fuel_type="diesel")["by_fuel_type"]
    assert isinstance(by_type, dict)
    # Mean 182.5 rounds half-up to 183, not banker's 182.
    assert by_type["diesel"]["average_cents_per_litre"] == 183


def test_audit_trail(conn: sqlite3.Connection) -> None:
    seed(conn)
    rows = conn.execute(
        "SELECT actor, action, entity, entity_id, detail FROM audit_log ORDER BY id"
    ).fetchall()
    assert [tuple(row) for row in rows] == [
        (ACTOR, "set", "fuel_price", 1, "diesel 180 cents/litre from 2027-01-01"),
        (ACTOR, "set", "fuel_price", 2, "diesel 198 cents/litre from 2027-02-01"),
        (ACTOR, "set", "fuel_price", 3, "diesel 190 cents/litre from 2027-03-01"),
        (ACTOR, "set", "fuel_price", 4, "petrol 200 cents/litre from 2027-01-15"),
    ]
