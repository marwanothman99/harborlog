import sqlite3
from collections.abc import Iterator
from datetime import date

import pytest

from moorwise.assets import (
    SCHEMA_SQL,
    accumulated_depreciation,
    assets_report,
    book_value,
    depreciation_schedule,
    dispose_asset,
    get_asset,
    list_assets,
    monthly_depreciation,
    register_asset,
)
from moorwise.errors import ConflictError, NotFoundError, StateError, ValidationError
from moorwise.store import connect

ACTOR = "test-operator"


@pytest.fixture()
def conn() -> Iterator[sqlite3.Connection]:
    connection = connect(":memory:")
    connection.executescript(SCHEMA_SQL)
    yield connection
    connection.close()


def register(conn: sqlite3.Connection, **overrides: object) -> dict[str, object]:
    fields: dict[str, object] = {
        "code": "CRANE-1",
        "name": "Travel lift",
        "category": "yard equipment",
        "purchased_on": "2027-01-15",
        "cost_cents": 120000,
        "useful_life_months": 60,
        "salvage_cents": 20000,
    }
    fields.update(overrides)
    return register_asset(conn, ACTOR, **fields)  # type: ignore[arg-type]


def test_register_and_get(conn: sqlite3.Connection) -> None:
    asset = register(conn, name="  Travel lift  ")
    assert asset["id"] == 1
    assert asset["name"] == "Travel lift"
    assert asset["status"] == "in_service"
    assert asset["disposed_on"] is None
    assert get_asset(conn, 1) == asset
    with pytest.raises(NotFoundError) as exc:
        get_asset(conn, 99)
    assert exc.value.code == "asset_not_found"
    with pytest.raises(ConflictError) as exc:
        register(conn, name="Second crane")
    assert exc.value.code == "duplicate_asset_code"


def test_register_validation(conn: sqlite3.Connection) -> None:
    cases = [
        ({"code": "bad code!"}, "invalid_code"),
        ({"name": "  "}, "blank_field"),
        ({"category": ""}, "blank_field"),
        ({"purchased_on": "15/01/2027"}, "invalid_date"),
        ({"cost_cents": -1}, "negative_value"),
        ({"cost_cents": True}, "invalid_integer"),
        ({"useful_life_months": 0}, "not_positive"),
        ({"useful_life_months": 12.5}, "invalid_integer"),
        ({"salvage_cents": -5}, "negative_value"),
        ({"salvage_cents": 120001}, "salvage_exceeds_cost"),
    ]
    for overrides, code in cases:
        with pytest.raises(ValidationError) as exc:
            register(conn, **overrides)
        assert exc.value.code == code, overrides
    assert list_assets(conn) == []
    # Salvage equal to cost is allowed: nothing to depreciate.
    register(conn, salvage_cents=120000)
    assert monthly_depreciation(conn, 1) == 0
    assert book_value(conn, 1, date(2030, 1, 15)) == 120000


def test_monthly_depreciation_and_book_value(conn: sqlite3.Connection) -> None:
    register(conn)
    # Depreciable 100000 over 60 months floors to 1666, remainder 40.
    assert monthly_depreciation(conn, 1) == 1666
    assert book_value(conn, 1, date(2027, 1, 15)) == 120000
    # No whole month has elapsed the day before the first anniversary.
    assert accumulated_depreciation(conn, 1, date(2027, 2, 14)) == 0
    assert book_value(conn, 1, date(2027, 2, 15)) == 120000 - 1666
    # Twelve months: 12 * 1666 = 19992 charged.
    assert accumulated_depreciation(conn, 1, "2028-01-15") == 19992
    assert book_value(conn, 1, date(2028, 1, 15)) == 100008
    # One month short of the end the remainder is still uncharged.
    assert book_value(conn, 1, date(2031, 12, 15)) == 20000 + 1666 + 40
    # At and beyond the end of life the value is exactly salvage.
    assert accumulated_depreciation(conn, 1, date(2032, 1, 15)) == 100000
    assert book_value(conn, 1, date(2032, 1, 15)) == 20000
    assert book_value(conn, 1, date(2040, 6, 1)) == 20000
    with pytest.raises(ValidationError) as exc:
        book_value(conn, 1, date(2027, 1, 14))
    assert exc.value.code == "date_before_purchase"


def test_depreciation_schedule_exact(conn: sqlite3.Connection) -> None:
    register(
        conn,
        code="PUMP-1",
        purchased_on="2027-01-31",
        cost_cents=10000,
        useful_life_months=3,
        salvage_cents=1000,
    )
    schedule = depreciation_schedule(conn, 1)
    # Depreciable 9000 over 3 months divides exactly.
    assert [row["depreciation_cents"] for row in schedule] == [3000, 3000, 3000]
    assert [row["book_value_cents"] for row in schedule] == [7000, 4000, 1000]
    # Month ends clamp: Jan 31 -> Feb 28 -> Mar 31 -> Apr 30.
    assert [row["period_end"] for row in schedule] == [
        "2027-02-28",
        "2027-03-31",
        "2027-04-30",
    ]
    register(conn)
    schedule = depreciation_schedule(conn, 2)
    assert len(schedule) == 60
    charges = [row["depreciation_cents"] for row in schedule]
    assert charges[:59] == [1666] * 59
    # The final month takes the 40-cent flooring remainder.
    assert charges[59] == 1706
    assert sum(charges) == 100000  # type: ignore[arg-type]
    assert schedule[-1]["accumulated_cents"] == 100000
    assert schedule[-1]["book_value_cents"] == 20000


def test_dispose_stops_depreciation(conn: sqlite3.Connection) -> None:
    register(conn)
    with pytest.raises(ValidationError) as exc:
        dispose_asset(conn, ACTOR, 1, "2027-01-14")
    assert exc.value.code == "disposed_before_purchase"
    disposed = dispose_asset(conn, ACTOR, 1, "2028-01-15")
    assert disposed["status"] == "disposed"
    assert disposed["disposed_on"] == "2028-01-15"
    # Twelve months charged by disposal; later dates value it the same.
    assert book_value(conn, 1, date(2028, 1, 15)) == 100008
    assert book_value(conn, 1, date(2035, 1, 15)) == 100008
    with pytest.raises(StateError) as exc:
        dispose_asset(conn, ACTOR, 1, "2028-02-01")
    assert exc.value.code == "asset_already_disposed"


def test_list_filters(conn: sqlite3.Connection) -> None:
    register(conn)
    register(conn, code="DOCK-A", category="docks", purchased_on="2026-06-01")
    dispose_asset(conn, ACTOR, 2, "2027-03-01")
    assert [row["code"] for row in list_assets(conn)] == ["CRANE-1", "DOCK-A"]
    assert [row["code"] for row in list_assets(conn, status="in_service")] == ["CRANE-1"]
    assert [row["code"] for row in list_assets(conn, category="docks")] == ["DOCK-A"]
    with pytest.raises(ValidationError) as exc:
        list_assets(conn, status="retired")
    assert exc.value.code == "invalid_choice"


def test_assets_report_exact(conn: sqlite3.Connection) -> None:
    register(conn)
    register(
        conn,
        code="DOCK-A",
        category="docks",
        purchased_on="2026-01-15",
        cost_cents=60000,
        useful_life_months=12,
        salvage_cents=0,
    )
    register(
        conn,
        code="FUTURE-1",
        category="docks",
        purchased_on="2028-06-01",
        cost_cents=50000,
        useful_life_months=10,
        salvage_cents=0,
    )
    dispose_asset(conn, ACTOR, 2, "2027-07-15")
    # As of 2028-01-15: crane has 12 months charged (book 100008); the
    # dock was disposed in 2027, so it leaves the in-service totals; the
    # 2028 purchase is not counted yet.
    report = assets_report(conn, date(2028, 1, 15))
    assert report == {
        "as_of": "2028-01-15",
        "asset_count": 2,
        "by_status": {"in_service": 1, "disposed": 1},
        "total_cost_cents": 180000,
        "in_service_cost_cents": 120000,
        "disposed_cost_cents": 60000,
        "accumulated_depreciation_cents": 19992,
        "book_value_cents": 100008,
        "by_category": [
            {
                "category": "yard equipment",
                "asset_count": 1,
                "cost_cents": 120000,
                "book_value_cents": 100008,
            }
        ],
    }
    # Before the disposal the dock still counted as in service:
    # 12 months of 5000 charged on 60000, fully depreciated to zero.
    earlier = assets_report(conn, date(2027, 1, 15))
    assert earlier["by_status"] == {"in_service": 2, "disposed": 0}
    assert earlier["book_value_cents"] == 120000
    assert earlier["accumulated_depreciation_cents"] == 60000


def test_empty_report(conn: sqlite3.Connection) -> None:
    report = assets_report(conn, date(2027, 1, 1))
    assert report["asset_count"] == 0
    assert report["total_cost_cents"] == 0
    assert report["book_value_cents"] == 0
    assert report["by_category"] == []


def test_audit_trail(conn: sqlite3.Connection) -> None:
    register(conn)
    dispose_asset(conn, ACTOR, 1, "2028-01-15")
    rows = conn.execute(
        "SELECT actor, action, entity, entity_id, detail FROM audit_log ORDER BY id"
    ).fetchall()
    assert [tuple(row) for row in rows] == [
        (ACTOR, "register", "asset", 1, "CRANE-1"),
        (ACTOR, "dispose", "asset", 1, "2028-01-15 book 100008"),
    ]
