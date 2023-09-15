import sqlite3
from collections.abc import Iterator
from datetime import date, timedelta

import pytest

from moorwise.errors import ConflictError, NotFoundError, ValidationError
from moorwise.store import connect
from moorwise.tariffs import (
    SCHEMA_SQL,
    create_rate,
    delete_rate,
    list_rates,
    rate_for_night,
    seasonal_quote,
)
from tests.conftest import ACTOR


@pytest.fixture()
def conn() -> Iterator[sqlite3.Connection]:
    connection = connect(":memory:")
    connection.executescript(SCHEMA_SQL)
    yield connection
    connection.close()


def _peak(conn: sqlite3.Connection) -> dict[str, object]:
    return create_rate(
        conn,
        ACTOR,
        name="peak",
        starts_on="2027-07-01",
        ends_on="2027-09-01",
        multiplier_basis_points=15000,
    )


def test_create_and_list_rates_in_date_order(conn: sqlite3.Connection) -> None:
    _peak(conn)
    create_rate(
        conn,
        ACTOR,
        name="shoulder",
        starts_on="2027-09-01",
        ends_on="2027-10-01",
        multiplier_basis_points=12000,
    )
    rates = list_rates(conn)
    assert [rate["name"] for rate in rates] == ["peak", "shoulder"]
    assert rates[0]["multiplier_basis_points"] == 15000
    assert rates[0]["starts_on"] == "2027-07-01"
    assert rates[0]["ends_on"] == "2027-09-01"


@pytest.mark.parametrize(
    ("starts_on", "ends_on"),
    [
        ("2027-06-15", "2027-07-15"),  # overlaps the start
        ("2027-08-15", "2027-09-15"),  # overlaps the end
        ("2027-07-15", "2027-08-15"),  # contained
        ("2027-06-01", "2027-10-01"),  # enclosing
        ("2027-07-01", "2027-09-01"),  # identical
    ],
)
def test_overlapping_rates_refused(conn: sqlite3.Connection, starts_on: str, ends_on: str) -> None:
    _peak(conn)
    with pytest.raises(ConflictError) as exc:
        create_rate(
            conn,
            ACTOR,
            name="clash",
            starts_on=starts_on,
            ends_on=ends_on,
            multiplier_basis_points=11000,
        )
    assert exc.value.code == "seasonal_rate_overlap"
    assert "peak" in exc.value.message


def test_adjacent_rates_allowed(conn: sqlite3.Connection) -> None:
    _peak(conn)
    before = create_rate(
        conn,
        ACTOR,
        name="early",
        starts_on="2027-06-01",
        ends_on="2027-07-01",
        multiplier_basis_points=11000,
    )
    after = create_rate(
        conn,
        ACTOR,
        name="late",
        starts_on="2027-09-01",
        ends_on="2027-10-01",
        multiplier_basis_points=9000,
    )
    assert before["name"] == "early"
    assert after["name"] == "late"
    assert len(list_rates(conn)) == 3


def test_duplicate_name_and_bad_input_refused(conn: sqlite3.Connection) -> None:
    _peak(conn)
    with pytest.raises(ConflictError) as exc:
        create_rate(
            conn,
            ACTOR,
            name="peak",
            starts_on="2028-07-01",
            ends_on="2028-09-01",
            multiplier_basis_points=15000,
        )
    assert exc.value.code == "duplicate_seasonal_rate_name"
    for multiplier in (0, 50001, -100):
        with pytest.raises(ValidationError) as bad:
            create_rate(
                conn,
                ACTOR,
                name=f"bad{multiplier}",
                starts_on="2028-01-01",
                ends_on="2028-02-01",
                multiplier_basis_points=multiplier,
            )
        assert bad.value.code == "invalid_multiplier"
    with pytest.raises(ValidationError) as interval:
        create_rate(
            conn,
            ACTOR,
            name="backwards",
            starts_on="2028-02-01",
            ends_on="2028-02-01",
            multiplier_basis_points=10000,
        )
    assert interval.value.code == "invalid_interval"


def test_rate_for_night_boundaries(conn: sqlite3.Connection) -> None:
    _peak(conn)
    create_rate(
        conn,
        ACTOR,
        name="shoulder",
        starts_on="2027-09-01",
        ends_on="2027-10-01",
        multiplier_basis_points=12000,
    )
    assert rate_for_night(conn, date(2027, 6, 30)) == 10000
    assert rate_for_night(conn, date(2027, 7, 1)) == 15000
    assert rate_for_night(conn, date(2027, 8, 31)) == 15000
    # ends_on is half-open: the night of 2027-09-01 is already shoulder.
    assert rate_for_night(conn, date(2027, 9, 1)) == 12000
    assert rate_for_night(conn, date(2027, 10, 1)) == 10000


def test_mixed_season_and_standard_quote(conn: sqlite3.Connection) -> None:
    _peak(conn)
    # 2027-06-29..2027-07-03: two standard nights, then two peak nights.
    quote = seasonal_quote(conn, nightly_cents=4500, start=date(2027, 6, 29), end=date(2027, 7, 3))
    assert quote["nights"] == 4
    assert quote["base_cents"] == 18000
    # 2 * 4500 + 2 * (4500 * 15000 // 10000 = 6750) = 9000 + 13500.
    assert quote["gross_cents"] == 22500
    assert quote["discount_cents"] == 0
    assert quote["total_cents"] == 22500
    assert quote["breakdown"] == [
        {"name": "standard", "nights": 2, "cents": 9000},
        {"name": "peak", "nights": 2, "cents": 13500},
    ]


def test_each_night_floored_to_whole_cents(conn: sqlite3.Connection) -> None:
    _peak(conn)
    # 3333 * 15000 // 10000 = 4999 (floored per night, not 4999.5 rounded).
    quote = seasonal_quote(conn, nightly_cents=3333, start=date(2027, 7, 10), end=date(2027, 7, 11))
    assert quote["gross_cents"] == 4999
    assert quote["total_cents"] == 4999
    assert quote["breakdown"] == [{"name": "peak", "nights": 1, "cents": 4999}]


@pytest.mark.parametrize(
    ("nights", "discount", "total"),
    [
        (6, 0, 6000),
        (7, 350, 6650),  # 5% of 7000
        (13, 650, 12350),  # still 5%
        (14, 1400, 12600),  # 10% of 14000
        (29, 2900, 26100),  # still 10%
        (30, 6000, 24000),  # 20% of 30000
    ],
)
def test_length_of_stay_discount_tiers(
    conn: sqlite3.Connection, nights: int, discount: int, total: int
) -> None:
    quote = seasonal_quote(
        conn,
        nightly_cents=1000,
        start=date(2027, 1, 1),
        end=date(2027, 1, 1) + timedelta(days=nights),
    )
    assert quote["nights"] == nights
    assert quote["gross_cents"] == nights * 1000
    assert quote["discount_cents"] == discount
    assert quote["total_cents"] == total
    assert quote["breakdown"] == [{"name": "standard", "nights": nights, "cents": nights * 1000}]


def test_discount_applies_to_seasonal_gross(conn: sqlite3.Connection) -> None:
    _peak(conn)
    # Seven peak nights at 4000 * 1.5 = 6000: gross 42000, 5% off = 2100.
    quote = seasonal_quote(conn, nightly_cents=4000, start=date(2027, 7, 1), end=date(2027, 7, 8))
    assert quote["base_cents"] == 28000
    assert quote["gross_cents"] == 42000
    assert quote["discount_cents"] == 2100
    assert quote["total_cents"] == 39900


def test_delete_rate_is_audited(conn: sqlite3.Connection) -> None:
    rate = _peak(conn)
    deleted = delete_rate(conn, ACTOR, int(str(rate["id"])))
    assert deleted["name"] == "peak"
    assert list_rates(conn) == []
    assert rate_for_night(conn, date(2027, 7, 15)) == 10000
    actions = [
        row[0]
        for row in conn.execute(
            "SELECT action FROM audit_log WHERE entity = 'seasonal_rate' ORDER BY id"
        ).fetchall()
    ]
    assert actions == ["create", "delete"]
    with pytest.raises(NotFoundError) as exc:
        delete_rate(conn, ACTOR, int(str(rate["id"])))
    assert exc.value.code == "seasonal_rate_not_found"
