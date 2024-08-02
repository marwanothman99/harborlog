import sqlite3
from collections.abc import Iterator
from datetime import date, datetime

import pytest

from moorwise.errors import ConflictError, NotFoundError, ValidationError
from moorwise.store import connect
from moorwise.tides import (
    SCHEMA_SQL,
    get_event,
    list_events,
    next_tide,
    record_event,
    tidal_range,
    tides_report,
)

ACTOR = "test-operator"


@pytest.fixture()
def conn() -> Iterator[sqlite3.Connection]:
    connection = connect(":memory:")
    connection.executescript(SCHEMA_SQL)
    yield connection
    connection.close()


def record(conn: sqlite3.Connection, event_at: str, kind: str, height_cm: int) -> dict[str, object]:
    return record_event(conn, ACTOR, event_at=event_at, kind=kind, height_cm=height_cm)


def seed_day(conn: sqlite3.Connection) -> None:
    """2027-03-01: highs 420/450, lows 80/60, so the range is 390."""
    record(conn, "2027-03-01T00:30", "high", 420)
    record(conn, "2027-03-01T06:45", "low", 80)
    record(conn, "2027-03-01T13:00", "high", 450)
    record(conn, "2027-03-01T19:15", "low", 60)


def test_record_and_get(conn: sqlite3.Connection) -> None:
    event = record(conn, "2027-03-01T00:30", "high", 420)
    assert event["id"] == 1
    assert event["event_at"] == "2027-03-01T00:30"
    assert event["kind"] == "high"
    assert event["height_cm"] == 420
    assert get_event(conn, 1) == event
    with pytest.raises(NotFoundError) as exc:
        get_event(conn, 99)
    assert exc.value.code == "tide_event_not_found"


def test_record_validation(conn: sqlite3.Connection) -> None:
    with pytest.raises(ValidationError) as exc:
        record(conn, "2027-03-01 00:30", "high", 420)
    assert exc.value.code == "invalid_datetime"
    with pytest.raises(ValidationError) as exc:
        record(conn, "2027-03-01T00:30", "mid", 420)
    assert exc.value.code == "invalid_choice"
    with pytest.raises(ValidationError) as exc:
        record(conn, "2027-03-01T00:30", "high", True)
    assert exc.value.code == "invalid_integer"
    with pytest.raises(ValidationError) as exc:
        record(conn, "2027-03-01T00:30", "high", 3001)
    assert exc.value.code == "invalid_height"
    with pytest.raises(ValidationError) as exc:
        record(conn, "2027-03-01T00:30", "low", -3001)
    assert exc.value.code == "invalid_height"
    # The bounds themselves are accepted, and a low below chart datum
    # is a real thing in some harbours.
    assert record(conn, "2027-03-01T00:30", "high", 3000)["height_cm"] == 3000
    assert record(conn, "2027-03-01T06:45", "low", -40)["height_cm"] == -40


def test_alternation_enforced(conn: sqlite3.Connection) -> None:
    record(conn, "2027-03-01T00:30", "high", 420)
    with pytest.raises(ConflictError) as exc:
        record(conn, "2027-03-01T06:45", "high", 430)
    assert exc.value.code == "tide_not_alternating"
    # The refusal left the table untouched.
    assert [event["event_at"] for event in list_events(conn)] == ["2027-03-01T00:30"]
    record(conn, "2027-03-01T06:45", "low", 80)
    # Backfilling a second low between the pair is refused from the
    # following side as well as the preceding side.
    with pytest.raises(ConflictError) as exc:
        record(conn, "2027-03-01T03:00", "low", 90)
    assert exc.value.code == "tide_not_alternating"
    with pytest.raises(ConflictError) as exc:
        record(conn, "2027-03-01T03:00", "high", 440)
    assert exc.value.code == "tide_not_alternating"


def test_backfill_out_of_order(conn: sqlite3.Connection) -> None:
    record(conn, "2027-03-01T06:45", "low", 80)
    record(conn, "2027-03-01T00:30", "high", 420)
    record(conn, "2027-03-01T13:00", "high", 450)
    record(conn, "2027-03-01T19:15", "low", 60)
    assert [event["kind"] for event in list_events(conn)] == [
        "high",
        "low",
        "high",
        "low",
    ]


def test_duplicate_minute_refused(conn: sqlite3.Connection) -> None:
    record(conn, "2027-03-01T00:30", "high", 420)
    with pytest.raises(ConflictError) as exc:
        record(conn, "2027-03-01T00:30", "low", 80)
    assert exc.value.code == "duplicate_tide_event"


def test_height_must_stand_in_order(conn: sqlite3.Connection) -> None:
    record(conn, "2027-03-01T00:30", "high", 420)
    # A low at or above the neighbouring high is a mistyped height.
    with pytest.raises(ConflictError) as exc:
        record(conn, "2027-03-01T06:45", "low", 420)
    assert exc.value.code == "height_out_of_order"
    with pytest.raises(ConflictError) as exc:
        record(conn, "2027-03-01T06:45", "low", 500)
    assert exc.value.code == "height_out_of_order"
    record(conn, "2027-03-01T06:45", "low", 80)
    with pytest.raises(ConflictError) as exc:
        record(conn, "2027-03-01T13:00", "high", 80)
    assert exc.value.code == "height_out_of_order"
    assert record(conn, "2027-03-01T13:00", "high", 81)["height_cm"] == 81


def test_list_events_filters(conn: sqlite3.Connection) -> None:
    seed_day(conn)
    record(conn, "2027-03-02T01:15", "high", 400)
    everything = list_events(conn)
    assert [event["event_at"] for event in everything] == [
        "2027-03-01T00:30",
        "2027-03-01T06:45",
        "2027-03-01T13:00",
        "2027-03-01T19:15",
        "2027-03-02T01:15",
    ]
    bounded = list_events(conn, from_at="2027-03-01T06:45", to_at="2027-03-01T13:00")
    assert [event["event_at"] for event in bounded] == [
        "2027-03-01T06:45",
        "2027-03-01T13:00",
    ]
    highs = list_events(conn, kind="high")
    assert [event["height_cm"] for event in highs] == [420, 450, 400]
    assert len(list_events(conn, limit=2)) == 2
    with pytest.raises(ValidationError) as exc:
        list_events(conn, from_at="2027-03-02T00:00", to_at="2027-03-01T00:00")
    assert exc.value.code == "invalid_interval"
    with pytest.raises(ValidationError) as exc:
        list_events(conn, kind="mid")
    assert exc.value.code == "invalid_choice"


def test_next_tide(conn: sqlite3.Connection) -> None:
    seed_day(conn)
    first = next_tide(conn, datetime(2027, 2, 28, 23, 0))
    assert first is not None
    assert first["event_at"] == "2027-03-01T00:30"
    assert first["kind"] == "high"
    assert first["minutes_until"] == 90
    # Exactly at a turning point, the next tide is the following one.
    following = next_tide(conn, datetime(2027, 3, 1, 0, 30))
    assert following is not None
    assert following["event_at"] == "2027-03-01T06:45"
    assert following["minutes_until"] == 375
    # Seconds are floored to the table's minute resolution.
    floored = next_tide(conn, datetime(2027, 3, 1, 0, 30, 45))
    assert floored is not None
    assert floored["minutes_until"] == 375
    assert next_tide(conn, datetime(2027, 3, 1, 19, 15)) is None
    assert next_tide(conn, datetime(2027, 3, 2, 0, 0)) is None
    with pytest.raises(ValidationError) as exc:
        next_tide(conn, date(2027, 3, 1))  # type: ignore[arg-type]
    assert exc.value.code == "invalid_datetime"


def test_tidal_range(conn: sqlite3.Connection) -> None:
    seed_day(conn)
    assert tidal_range(conn, date(2027, 3, 1)) == {
        "date": "2027-03-01",
        "event_count": 4,
        "high_count": 2,
        "low_count": 2,
        "min_height_cm": 60,
        "max_height_cm": 450,
        "range_cm": 390,
    }
    # A single turning point has extremes but no range.
    record(conn, "2027-03-02T01:15", "high", 400)
    single = tidal_range(conn, date(2027, 3, 2))
    assert single["event_count"] == 1
    assert single["min_height_cm"] == 400
    assert single["max_height_cm"] == 400
    assert single["range_cm"] is None
    assert tidal_range(conn, date(2027, 3, 3)) == {
        "date": "2027-03-03",
        "event_count": 0,
        "high_count": 0,
        "low_count": 0,
        "min_height_cm": None,
        "max_height_cm": None,
        "range_cm": None,
    }
    with pytest.raises(ValidationError) as exc:
        tidal_range(conn, datetime(2027, 3, 1, 12, 0))  # type: ignore[arg-type]
    assert exc.value.code == "invalid_date"


def test_tides_report(conn: sqlite3.Connection) -> None:
    assert tides_report(conn) == {
        "event_count": 0,
        "by_kind": {"high": 0, "low": 0},
        "first_event_at": None,
        "last_event_at": None,
        "days_counted": 0,
        "average_range_cm_x10": None,
        "min_range_cm": None,
        "max_range_cm": None,
    }
    seed_day(conn)
    # 2027-03-02 range is 400 - 100 = 300; the lone high on 03-03 is
    # excluded from the average. (390 + 300) / 2 = 345.0cm.
    record(conn, "2027-03-02T01:15", "high", 400)
    record(conn, "2027-03-02T07:30", "low", 100)
    record(conn, "2027-03-03T02:00", "high", 410)
    assert tides_report(conn) == {
        "event_count": 7,
        "by_kind": {"high": 4, "low": 3},
        "first_event_at": "2027-03-01T00:30",
        "last_event_at": "2027-03-03T02:00",
        "days_counted": 2,
        "average_range_cm_x10": 3450,
        "min_range_cm": 300,
        "max_range_cm": 390,
    }


def test_average_range_rounds_half_up(conn: sqlite3.Connection) -> None:
    # Ranges 100, 101, 101 average 100.666..., reported as 1007 tenths.
    record(conn, "2027-03-01T00:30", "high", 200)
    record(conn, "2027-03-01T06:45", "low", 100)
    record(conn, "2027-03-02T01:15", "high", 201)
    record(conn, "2027-03-02T07:30", "low", 100)
    record(conn, "2027-03-03T02:00", "high", 201)
    record(conn, "2027-03-03T08:15", "low", 100)
    report = tides_report(conn)
    assert report["days_counted"] == 3
    assert report["average_range_cm_x10"] == 1007


def test_audit_trail(conn: sqlite3.Connection) -> None:
    record(conn, "2027-03-01T00:30", "high", 420)
    record(conn, "2027-03-01T06:45", "low", 80)
    rows = conn.execute(
        "SELECT actor, action, entity, entity_id, detail FROM audit_log ORDER BY id"
    ).fetchall()
    assert [tuple(row) for row in rows] == [
        (ACTOR, "record", "tide_event", 1, "2027-03-01T00:30 high 420cm"),
        (ACTOR, "record", "tide_event", 2, "2027-03-01T06:45 low 80cm"),
    ]


def test_schema_constraints(conn: sqlite3.Connection) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO tide_events (event_at, kind, height_cm, created_at) "
            "VALUES ('2027-03-01T00:30', 'mid', 420, '2027-03-01T00:00:00Z')"
        )
    conn.rollback()
