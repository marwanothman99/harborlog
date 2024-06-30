import sqlite3
from collections.abc import Iterator

import pytest

from moorwise.crew import create_staff, set_staff_status
from moorwise.errors import ConflictError, NotFoundError, StateError, ValidationError
from moorwise.patrols import (
    SCHEMA_SQL,
    abandon_patrol,
    check_checkpoint,
    complete_patrol,
    create_route,
    get_patrol,
    get_route,
    list_checks,
    list_patrols,
    list_routes,
    patrols_report,
    start_patrol,
)
from moorwise.store import connect

ACTOR = "test-operator"


@pytest.fixture()
def conn() -> Iterator[sqlite3.Connection]:
    connection = connect(":memory:")
    connection.executescript(SCHEMA_SQL)
    create_staff(
        connection,
        ACTOR,
        name="Pat One",
        email="pat@example.com",
        role="dockhand",
        hourly_cents=2000,
    )
    create_staff(
        connection,
        ACTOR,
        name="Sam Two",
        email="sam@example.com",
        role="dockhand",
        hourly_cents=2000,
    )
    yield connection
    connection.close()


def make_route(conn: sqlite3.Connection, **overrides: object) -> dict[str, object]:
    fields: dict[str, object] = {
        "code": "NORTH",
        "name": "North pontoon",
        "checkpoints_count": 3,
    }
    fields.update(overrides)
    return create_route(conn, ACTOR, **fields)  # type: ignore[arg-type]


def test_route_create_list_and_validation(conn: sqlite3.Connection) -> None:
    route = make_route(conn, code=" NORTH ", name="  North pontoon  ")
    assert route["id"] == 1
    assert route["code"] == "NORTH"
    assert route["name"] == "North pontoon"
    assert route["checkpoints_count"] == 3
    assert get_route(conn, 1) == route
    make_route(conn, code="SOUTH", name="South pontoon", checkpoints_count=2)
    assert [row["code"] for row in list_routes(conn)] == ["NORTH", "SOUTH"]

    with pytest.raises(ConflictError) as exc:
        make_route(conn)
    assert exc.value.code == "duplicate_patrol_route_code"
    with pytest.raises(ValidationError) as exc:
        make_route(conn, code="bad code")
    assert exc.value.code == "invalid_code"
    with pytest.raises(ValidationError) as exc:
        make_route(conn, code="EAST", checkpoints_count=0)
    assert exc.value.code == "not_positive"
    with pytest.raises(ValidationError) as exc:
        make_route(conn, code="EAST", checkpoints_count=True)
    assert exc.value.code == "invalid_integer"
    with pytest.raises(NotFoundError) as exc:
        get_route(conn, 99)
    assert exc.value.code == "patrol_route_not_found"
    assert len(list_routes(conn)) == 2


def test_start_requires_active_staff_and_one_in_progress(
    conn: sqlite3.Connection,
) -> None:
    make_route(conn)
    patrol = start_patrol(conn, ACTOR, route_id=1, staff_id=1, started_at="2027-03-01T22:00")
    assert patrol["status"] == "in_progress"
    assert patrol["route_code"] == "NORTH"
    assert patrol["staff_name"] == "Pat One"
    assert patrol["checkpoints_count"] == 3
    assert patrol["checks_completed"] == 0
    assert patrol["ended_at"] is None
    assert patrol["duration_minutes"] is None

    with pytest.raises(ConflictError) as exc:
        start_patrol(conn, ACTOR, route_id=1, staff_id=1, started_at="2027-03-01T22:05")
    assert exc.value.code == "patrol_already_in_progress"

    set_staff_status(conn, ACTOR, 2, "inactive")
    with pytest.raises(StateError) as exc:
        start_patrol(conn, ACTOR, route_id=1, staff_id=2, started_at="2027-03-01T22:05")
    assert exc.value.code == "staff_inactive"
    with pytest.raises(NotFoundError) as exc:
        start_patrol(conn, ACTOR, route_id=99, staff_id=2, started_at="2027-03-01T22:05")
    assert exc.value.code == "patrol_route_not_found"
    with pytest.raises(ValidationError) as exc:
        start_patrol(conn, ACTOR, route_id=1, staff_id=2, started_at="2027-03-01 22:05")
    assert exc.value.code == "invalid_datetime"
    assert len(list_patrols(conn)) == 1


def test_checks_distinct_bounded_and_timed(conn: sqlite3.Connection) -> None:
    make_route(conn)
    start_patrol(conn, ACTOR, route_id=1, staff_id=1, started_at="2027-03-01T22:00")

    with pytest.raises(ValidationError) as exc:
        check_checkpoint(conn, ACTOR, 1, checkpoint="Gate", checked_at="2027-03-01T21:59")
    assert exc.value.code == "check_before_patrol_start"

    first = check_checkpoint(
        conn,
        ACTOR,
        1,
        checkpoint="  Gate  ",
        checked_at="2027-03-01T22:00",
        note="  Locked  ",
    )
    assert first["checkpoint"] == "Gate"
    assert first["note"] == "Locked"
    with pytest.raises(ConflictError) as exc:
        check_checkpoint(conn, ACTOR, 1, checkpoint="Gate", checked_at="2027-03-01T22:10")
    assert exc.value.code == "duplicate_patrol_check"

    check_checkpoint(conn, ACTOR, 1, checkpoint="Fuel dock", checked_at="2027-03-01T22:15")
    check_checkpoint(conn, ACTOR, 1, checkpoint="Crane", checked_at="2027-03-01T22:30")
    assert get_patrol(conn, 1)["checks_completed"] == 3
    with pytest.raises(StateError) as exc:
        check_checkpoint(conn, ACTOR, 1, checkpoint="Office", checked_at="2027-03-01T22:35")
    assert exc.value.code == "patrol_checkpoints_complete"
    assert [row["checkpoint"] for row in list_checks(conn, 1)] == [
        "Gate",
        "Fuel dock",
        "Crane",
    ]


def test_complete_requires_all_checkpoints_and_sets_duration(
    conn: sqlite3.Connection,
) -> None:
    make_route(conn)
    start_patrol(conn, ACTOR, route_id=1, staff_id=1, started_at="2027-03-01T22:00")
    check_checkpoint(conn, ACTOR, 1, checkpoint="Gate", checked_at="2027-03-01T22:10")
    check_checkpoint(conn, ACTOR, 1, checkpoint="Fuel dock", checked_at="2027-03-01T22:25")

    with pytest.raises(StateError) as exc:
        complete_patrol(conn, ACTOR, 1, ended_at="2027-03-01T22:45")
    assert exc.value.code == "patrol_incomplete"
    assert get_patrol(conn, 1)["status"] == "in_progress"

    check_checkpoint(conn, ACTOR, 1, checkpoint="Crane", checked_at="2027-03-01T22:40")
    with pytest.raises(ValidationError) as exc:
        complete_patrol(conn, ACTOR, 1, ended_at="2027-03-01T22:39")
    assert exc.value.code == "patrol_end_before_last_check"

    completed = complete_patrol(conn, ACTOR, 1, ended_at="2027-03-01T22:45")
    assert completed["status"] == "completed"
    assert completed["ended_at"] == "2027-03-01T22:45"
    assert completed["duration_minutes"] == 45
    assert completed["checks_completed"] == 3

    with pytest.raises(StateError) as exc:
        check_checkpoint(conn, ACTOR, 1, checkpoint="Office", checked_at="2027-03-01T22:50")
    assert exc.value.code == "patrol_not_in_progress"
    with pytest.raises(StateError) as exc:
        abandon_patrol(conn, ACTOR, 1, ended_at="2027-03-01T22:50")
    assert exc.value.code == "patrol_not_in_progress"

    # Finishing frees the staff member for the next patrol.
    second = start_patrol(conn, ACTOR, route_id=1, staff_id=1, started_at="2027-03-02T22:00")
    assert second["id"] == 2


def test_abandon_frees_staff_and_records_reason(conn: sqlite3.Connection) -> None:
    make_route(conn)
    start_patrol(conn, ACTOR, route_id=1, staff_id=1, started_at="2027-03-01T22:00")
    check_checkpoint(conn, ACTOR, 1, checkpoint="Gate", checked_at="2027-03-01T22:10")

    with pytest.raises(ValidationError) as exc:
        abandon_patrol(conn, ACTOR, 1, ended_at="2027-03-01T21:59")
    assert exc.value.code == "patrol_end_before_start"

    abandoned = abandon_patrol(
        conn,
        ACTOR,
        1,
        ended_at="2027-03-01T22:20",
        reason="  Storm cell overhead  ",
    )
    assert abandoned["status"] == "abandoned"
    assert abandoned["duration_minutes"] == 20
    assert abandoned["checks_completed"] == 1

    replacement = start_patrol(conn, ACTOR, route_id=1, staff_id=1, started_at="2027-03-01T23:00")
    assert replacement["status"] == "in_progress"
    assert [row["id"] for row in list_patrols(conn, status="abandoned")] == [1]
    assert [row["id"] for row in list_patrols(conn, staff_id=1)] == [2, 1]
    with pytest.raises(ValidationError) as exc:
        list_patrols(conn, status="done")
    assert exc.value.code == "invalid_choice"


def test_report_exact(conn: sqlite3.Connection) -> None:
    make_route(conn)
    make_route(conn, code="SOUTH", name="South pontoon", checkpoints_count=1)
    make_route(conn, code="EAST", name="East pontoon", checkpoints_count=2)

    start_patrol(conn, ACTOR, route_id=1, staff_id=1, started_at="2027-03-01T22:00")
    for checkpoint, minute in (("Gate", "22:10"), ("Fuel dock", "22:25"), ("Crane", "22:40")):
        check_checkpoint(conn, ACTOR, 1, checkpoint=checkpoint, checked_at=f"2027-03-01T{minute}")
    complete_patrol(conn, ACTOR, 1, ended_at="2027-03-01T22:45")

    start_patrol(conn, ACTOR, route_id=1, staff_id=1, started_at="2027-03-02T22:00")
    abandon_patrol(conn, ACTOR, 2, ended_at="2027-03-02T22:20", reason="Rain")

    start_patrol(conn, ACTOR, route_id=2, staff_id=2, started_at="2027-03-02T23:00")
    check_checkpoint(conn, ACTOR, 3, checkpoint="Gate", checked_at="2027-03-02T23:10")
    complete_patrol(conn, ACTOR, 3, ended_at="2027-03-02T23:30")

    start_patrol(conn, ACTOR, route_id=2, staff_id=1, started_at="2027-03-03T22:00")

    report = patrols_report(conn)
    assert report["total_patrols"] == 4
    assert report["by_status"] == {
        "in_progress": 1,
        "completed": 2,
        "abandoned": 1,
    }
    assert report["finished_patrols"] == 3
    # 2 completed of 3 finished, floored to basis points.
    assert report["completion_rate_basis_points"] == 6666
    assert report["checks_recorded"] == 4
    assert report["completed_duration_minutes"] == 75
    # (45 + 30) / 2 = 37.5 minutes, reported in tenths.
    assert report["average_completed_duration_minutes_x10"] == 375
    assert report["by_route"] == [
        {
            "route_id": 3,
            "route_code": "EAST",
            "route_name": "East pontoon",
            "checkpoints_count": 2,
            "patrols": 0,
            "in_progress": 0,
            "completed": 0,
            "abandoned": 0,
            "completion_rate_basis_points": None,
        },
        {
            "route_id": 1,
            "route_code": "NORTH",
            "route_name": "North pontoon",
            "checkpoints_count": 3,
            "patrols": 2,
            "in_progress": 0,
            "completed": 1,
            "abandoned": 1,
            "completion_rate_basis_points": 5000,
        },
        {
            "route_id": 2,
            "route_code": "SOUTH",
            "route_name": "South pontoon",
            "checkpoints_count": 1,
            "patrols": 2,
            "in_progress": 1,
            "completed": 1,
            "abandoned": 0,
            "completion_rate_basis_points": 10000,
        },
    ]


def test_report_empty(conn: sqlite3.Connection) -> None:
    assert patrols_report(conn) == {
        "total_patrols": 0,
        "by_status": {"in_progress": 0, "completed": 0, "abandoned": 0},
        "finished_patrols": 0,
        "completion_rate_basis_points": None,
        "checks_recorded": 0,
        "completed_duration_minutes": 0,
        "average_completed_duration_minutes_x10": None,
        "by_route": [],
    }


def test_audit_trail(conn: sqlite3.Connection) -> None:
    make_route(conn, checkpoints_count=1)
    start_patrol(conn, ACTOR, route_id=1, staff_id=1, started_at="2027-03-01T22:00")
    check_checkpoint(conn, ACTOR, 1, checkpoint="Gate", checked_at="2027-03-01T22:10")
    complete_patrol(conn, ACTOR, 1, ended_at="2027-03-01T22:15")
    start_patrol(conn, ACTOR, route_id=1, staff_id=1, started_at="2027-03-02T22:00")
    abandon_patrol(conn, ACTOR, 2, ended_at="2027-03-02T22:05", reason="Rain")

    rows = conn.execute(
        "SELECT actor, action, entity, entity_id, detail FROM audit_log "
        "WHERE entity IN ('patrol_route', 'patrol') ORDER BY id"
    ).fetchall()
    assert [tuple(row) for row in rows] == [
        (ACTOR, "create", "patrol_route", 1, "NORTH"),
        (ACTOR, "start", "patrol", 1, "route NORTH staff 1"),
        (ACTOR, "check", "patrol", 1, "Gate"),
        (ACTOR, "complete", "patrol", 1, ""),
        (ACTOR, "start", "patrol", 2, "route NORTH staff 1"),
        (ACTOR, "abandon", "patrol", 2, "Rain"),
    ]
