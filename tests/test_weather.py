import sqlite3
from collections.abc import Iterator
from datetime import date, datetime

import pytest

from moorwise.errors import ConflictError, NotFoundError, ValidationError
from moorwise.store import connect
from moorwise.weather import (
    SCHEMA_SQL,
    daily_summary,
    gale_days,
    get_reading,
    list_readings,
    record_reading,
    weather_report,
)

ACTOR = "test-operator"


@pytest.fixture()
def conn() -> Iterator[sqlite3.Connection]:
    connection = connect(":memory:")
    connection.executescript(SCHEMA_SQL)
    yield connection
    connection.close()


def record(conn: sqlite3.Connection, **overrides: object) -> dict[str, object]:
    fields: dict[str, object] = {
        "observed_at": "2027-03-01T09:00",
        "wind_knots": 12,
        "gust_knots": 18,
        "direction_deg": 270,
        "pressure_hpa_x10": 10132,
        "temperature_c_x10": 145,
        "visibility_m": 8000,
    }
    fields.update(overrides)
    return record_reading(conn, ACTOR, **fields)  # type: ignore[arg-type]


def test_record_and_get(conn: sqlite3.Connection) -> None:
    reading = record(conn, notes="  Squall passing  ")
    assert reading["id"] == 1
    assert reading["observed_at"] == "2027-03-01T09:00"
    assert reading["notes"] == "Squall passing"
    assert get_reading(conn, 1) == reading
    bare = record(conn, observed_at="2027-03-01T10:00")
    assert bare["notes"] == ""
    with pytest.raises(NotFoundError) as exc:
        get_reading(conn, 99)
    assert exc.value.code == "weather_reading_not_found"


def test_record_validation(conn: sqlite3.Connection) -> None:
    with pytest.raises(ValidationError) as exc:
        record(conn, observed_at="2027-03-01 09:00")
    assert exc.value.code == "invalid_datetime"
    with pytest.raises(ValidationError) as exc:
        record(conn, wind_knots=-1)
    assert exc.value.code == "negative_value"
    with pytest.raises(ValidationError) as exc:
        record(conn, wind_knots=True)
    assert exc.value.code == "invalid_integer"
    with pytest.raises(ValidationError) as exc:
        record(conn, gust_knots=11)
    assert exc.value.code == "gust_below_wind"
    # A gust exactly equal to the steady wind is a valid flat reading.
    assert record(conn, gust_knots=12)["gust_knots"] == 12
    with pytest.raises(ValidationError) as exc:
        record(conn, observed_at="2027-03-01T11:00", direction_deg=360)
    assert exc.value.code == "invalid_direction"
    assert record(conn, observed_at="2027-03-01T11:00", direction_deg=359)
    with pytest.raises(ValidationError) as exc:
        record(conn, observed_at="2027-03-01T12:00", pressure_hpa_x10=7999)
    assert exc.value.code == "invalid_pressure"
    with pytest.raises(ValidationError) as exc:
        record(conn, observed_at="2027-03-01T12:00", temperature_c_x10=601)
    assert exc.value.code == "invalid_temperature"
    with pytest.raises(ValidationError) as exc:
        record(conn, observed_at="2027-03-01T12:00", visibility_m=-5)
    assert exc.value.code == "negative_value"
    assert len(list_readings(conn)) == 2


def test_duplicate_minute_refused(conn: sqlite3.Connection) -> None:
    record(conn)
    with pytest.raises(ConflictError) as exc:
        record(conn, wind_knots=20, gust_knots=25)
    assert exc.value.code == "duplicate_weather_reading"
    assert len(list_readings(conn)) == 1


def test_list_bounds_inclusive(conn: sqlite3.Connection) -> None:
    record(conn, observed_at="2027-03-01T09:00")
    record(conn, observed_at="2027-03-01T10:00")
    record(conn, observed_at="2027-03-02T09:00")
    assert [r["observed_at"] for r in list_readings(conn)] == [
        "2027-03-01T09:00",
        "2027-03-01T10:00",
        "2027-03-02T09:00",
    ]
    bounded = list_readings(conn, from_at="2027-03-01T10:00", to_at="2027-03-02T09:00")
    assert [r["observed_at"] for r in bounded] == ["2027-03-01T10:00", "2027-03-02T09:00"]
    assert len(list_readings(conn, limit=2)) == 2
    with pytest.raises(ValidationError) as exc:
        list_readings(conn, from_at="2027-03-02T09:00", to_at="2027-03-01T09:00")
    assert exc.value.code == "invalid_interval"


def test_daily_summary_exact(conn: sqlite3.Connection) -> None:
    # Previous day averages 1010.0 hPa.
    record(conn, observed_at="2027-02-28T09:00", pressure_hpa_x10=10100)
    record(
        conn,
        observed_at="2027-03-01T06:00",
        wind_knots=10,
        gust_knots=15,
        pressure_hpa_x10=10120,
        temperature_c_x10=120,
        visibility_m=5000,
    )
    record(
        conn,
        observed_at="2027-03-01T12:00",
        wind_knots=15,
        gust_knots=34,
        pressure_hpa_x10=10140,
        temperature_c_x10=180,
        visibility_m=2000,
    )
    record(
        conn,
        observed_at="2027-03-01T18:00",
        wind_knots=11,
        gust_knots=20,
        pressure_hpa_x10=10160,
        temperature_c_x10=150,
        visibility_m=9000,
    )
    summary = daily_summary(conn, date(2027, 3, 1))
    assert summary["reading_count"] == 3
    assert summary["min_wind_knots"] == 10
    assert summary["max_wind_knots"] == 15
    # (10 + 15 + 11) / 3 = 12.0 knots exactly.
    assert summary["average_wind_knots_x10"] == 120
    assert summary["max_gust_knots"] == 34
    assert summary["min_pressure_hpa_x10"] == 10120
    assert summary["max_pressure_hpa_x10"] == 10160
    assert summary["average_pressure_hpa_x10"] == 10140
    # +4.0 hPa against yesterday is rising.
    assert summary["pressure_trend"] == "rising"
    assert summary["pressure_delta_hpa_x10"] == 40
    assert summary["min_temperature_c_x10"] == 120
    assert summary["max_temperature_c_x10"] == 180
    assert summary["min_visibility_m"] == 2000


def test_daily_summary_trends_and_empty(conn: sqlite3.Connection) -> None:
    record(conn, observed_at="2027-03-01T09:00", pressure_hpa_x10=10100)
    record(conn, observed_at="2027-03-02T09:00", pressure_hpa_x10=10105)
    record(conn, observed_at="2027-03-03T09:00", pressure_hpa_x10=10080)
    # +0.5 hPa is inside the steady band; -2.5 hPa is falling.
    assert daily_summary(conn, date(2027, 3, 2))["pressure_trend"] == "steady"
    falling = daily_summary(conn, date(2027, 3, 3))
    assert falling["pressure_trend"] == "falling"
    assert falling["pressure_delta_hpa_x10"] == -25
    # No previous day: no trend is invented.
    first = daily_summary(conn, date(2027, 3, 1))
    assert first["pressure_trend"] == "no_data"
    assert first["pressure_delta_hpa_x10"] is None
    empty = daily_summary(conn, date(2027, 3, 10))
    assert empty["reading_count"] == 0
    assert empty["min_wind_knots"] is None
    assert empty["average_wind_knots_x10"] is None
    assert empty["pressure_trend"] == "no_data"
    with pytest.raises(ValidationError):
        daily_summary(conn, datetime(2027, 3, 1, 9, 0))


def test_average_rounds_half_up(conn: sqlite3.Connection) -> None:
    record(conn, observed_at="2027-03-01T09:00", wind_knots=10)
    record(conn, observed_at="2027-03-01T10:00", wind_knots=11)
    record(conn, observed_at="2027-03-01T11:00", wind_knots=11)
    # 32 / 3 = 10.666..., reported as 10.7 in tenths.
    assert daily_summary(conn, date(2027, 3, 1))["average_wind_knots_x10"] == 107


def test_gale_days(conn: sqlite3.Connection) -> None:
    record(conn, observed_at="2027-03-01T09:00", wind_knots=20, gust_knots=34)
    record(conn, observed_at="2027-03-01T15:00", wind_knots=22, gust_knots=40)
    record(conn, observed_at="2027-03-02T09:00", wind_knots=18, gust_knots=33)
    record(conn, observed_at="2027-03-05T09:00", wind_knots=25, gust_knots=41)
    record(conn, observed_at="2027-04-01T09:00", wind_knots=25, gust_knots=50)
    assert gale_days(conn, "2027-03") == [
        {"date": "2027-03-01", "reading_count": 2, "max_gust_knots": 40},
        {"date": "2027-03-05", "reading_count": 1, "max_gust_knots": 41},
    ]
    assert gale_days(conn, "2027-02") == []
    with pytest.raises(ValidationError) as exc:
        gale_days(conn, "2027-13")
    assert exc.value.code == "invalid_date"


def test_weather_report_last_30_days(conn: sqlite3.Connection) -> None:
    # 31 days before the report date: outside the window, however extreme.
    record(
        conn,
        observed_at="2027-02-28T09:00",
        wind_knots=60,
        gust_knots=80,
        pressure_hpa_x10=9500,
        temperature_c_x10=-100,
        visibility_m=100,
    )
    record(
        conn,
        observed_at="2027-03-02T09:00",
        wind_knots=20,
        gust_knots=34,
        pressure_hpa_x10=10000,
        temperature_c_x10=100,
        visibility_m=3000,
    )
    record(
        conn,
        observed_at="2027-03-31T09:00",
        wind_knots=15,
        gust_knots=22,
        pressure_hpa_x10=10200,
        temperature_c_x10=200,
        visibility_m=12000,
    )
    report = weather_report(conn, date(2027, 3, 31))
    assert report == {
        "from_date": "2027-03-02",
        "to_date": "2027-03-31",
        "reading_count": 2,
        "max_wind_knots": 20,
        "max_gust_knots": 34,
        "gale_days": 1,
        "min_pressure_hpa_x10": 10000,
        "max_pressure_hpa_x10": 10200,
        "min_temperature_c_x10": 100,
        "max_temperature_c_x10": 200,
        "min_visibility_m": 3000,
    }
    empty = weather_report(conn, date(2027, 6, 30))
    assert empty["reading_count"] == 0
    assert empty["max_gust_knots"] is None
    assert empty["gale_days"] == 0


def test_audit_trail(conn: sqlite3.Connection) -> None:
    record(conn)
    record(conn, observed_at="2027-03-01T10:00", wind_knots=14, gust_knots=19)
    rows = conn.execute(
        "SELECT actor, action, entity, entity_id, detail FROM audit_log ORDER BY id"
    ).fetchall()
    assert [tuple(row) for row in rows] == [
        (ACTOR, "record", "weather_reading", 1, "2027-03-01T09:00 wind 12kn"),
        (ACTOR, "record", "weather_reading", 2, "2027-03-01T10:00 wind 14kn"),
    ]
