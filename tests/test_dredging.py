import sqlite3
from collections.abc import Iterator

import pytest

from moorwise.dredging import (
    SCHEMA_SQL,
    cancel_project,
    complete_project,
    create_project,
    dredging_report,
    get_log,
    get_project,
    list_logs,
    list_projects,
    log_dredging,
    start_project,
)
from moorwise.errors import NotFoundError, StateError, ValidationError
from moorwise.store import connect

ACTOR = "test-operator"


@pytest.fixture()
def conn() -> Iterator[sqlite3.Connection]:
    connection = connect(":memory:")
    connection.executescript(SCHEMA_SQL)
    yield connection
    connection.close()


def make_project(conn: sqlite3.Connection, **overrides: object) -> dict[str, object]:
    fields: dict[str, object] = {
        "name": "North channel",
        "area": "Entrance channel",
        "planned_volume_m3": 1000,
        "budget_cents": 500000,
        "starts_on": "2027-03-01",
        "ends_on": "2027-04-01",
    }
    fields.update(overrides)
    return create_project(conn, ACTOR, **fields)  # type: ignore[arg-type]


def test_create_and_get(conn: sqlite3.Connection) -> None:
    project = make_project(conn)
    assert project["id"] == 1
    assert project["status"] == "planned"
    assert project["removed_volume_m3"] == 0
    assert project["spent_cents"] == 0
    assert project["progress_basis_points"] == 0
    assert project["remaining_volume_m3"] == 1000
    assert project["budget_variance_cents"] == 500000
    assert project["budget_used_basis_points"] == 0
    assert get_project(conn, 1) == project
    with pytest.raises(NotFoundError) as exc:
        get_project(conn, 99)
    assert exc.value.code == "dredging_project_not_found"


def test_create_validation(conn: sqlite3.Connection) -> None:
    cases = [
        ({"name": "  "}, "blank_field"),
        ({"area": ""}, "blank_field"),
        ({"planned_volume_m3": 0}, "not_positive"),
        ({"planned_volume_m3": True}, "invalid_integer"),
        ({"planned_volume_m3": 10.5}, "invalid_integer"),
        ({"budget_cents": -1}, "negative_value"),
        ({"starts_on": "01/03/2027"}, "invalid_date"),
        ({"ends_on": "2027-02-28"}, "invalid_interval"),
    ]
    for overrides, code in cases:
        with pytest.raises(ValidationError) as exc:
            make_project(conn, **overrides)
        assert exc.value.code == code
    assert list_projects(conn) == []
    # A zero budget and a same-day finish are both legitimate plans.
    project = make_project(conn, budget_cents=0, ends_on="2027-03-01")
    assert project["budget_used_basis_points"] is None


def test_log_requires_in_progress(conn: sqlite3.Connection) -> None:
    make_project(conn)
    with pytest.raises(StateError) as exc:
        log_dredging(conn, ACTOR, project_id=1, logged_on="2027-03-02", volume_m3=100)
    assert exc.value.code == "dredging_project_not_in_progress"
    assert list_logs(conn) == []
    start_project(conn, ACTOR, 1)
    log = log_dredging(
        conn, ACTOR, project_id=1, logged_on="2027-03-02", volume_m3=100, cost_cents=40000
    )
    assert log["id"] == 1
    assert get_log(conn, 1) == log
    cancel_project(conn, ACTOR, 1)
    with pytest.raises(StateError) as exc:
        log_dredging(conn, ACTOR, project_id=1, logged_on="2027-03-03", volume_m3=10)
    assert exc.value.code == "dredging_project_not_in_progress"
    assert len(list_logs(conn)) == 1


def test_log_validation(conn: sqlite3.Connection) -> None:
    make_project(conn)
    start_project(conn, ACTOR, 1)
    cases = [
        ({"logged_on": "2027-02-28", "volume_m3": 10}, "log_before_start"),
        ({"logged_on": "2027-03-02", "volume_m3": 0}, "not_positive"),
        ({"logged_on": "2027-03-02", "volume_m3": 10, "cost_cents": -5}, "negative_value"),
        ({"logged_on": "not-a-date", "volume_m3": 10}, "invalid_date"),
    ]
    for fields, code in cases:
        with pytest.raises(ValidationError) as exc:
            log_dredging(conn, ACTOR, project_id=1, **fields)  # type: ignore[arg-type]
        assert exc.value.code == code
    with pytest.raises(NotFoundError) as exc:
        log_dredging(conn, ACTOR, project_id=99, logged_on="2027-03-02", volume_m3=10)
    assert exc.value.code == "dredging_project_not_found"
    project = get_project(conn, 1)
    assert project["removed_volume_m3"] == 0
    assert project["spent_cents"] == 0


def test_totals_progress_and_variance(conn: sqlite3.Connection) -> None:
    make_project(conn)
    start_project(conn, ACTOR, 1)
    log_dredging(
        conn, ACTOR, project_id=1, logged_on="2027-03-02", volume_m3=333, cost_cents=200000
    )
    project = get_project(conn, 1)
    # 333 of 1000 m3 floors to 3330 basis points; variance is unspent budget.
    assert project["progress_basis_points"] == 3330
    assert project["remaining_volume_m3"] == 667
    assert project["budget_variance_cents"] == 300000
    assert project["budget_used_basis_points"] == 4000
    log_dredging(
        conn, ACTOR, project_id=1, logged_on="2027-03-03", volume_m3=777, cost_cents=350000
    )
    project = get_project(conn, 1)
    # Over-dredging and over-spending are reported, never clamped.
    assert project["removed_volume_m3"] == 1110
    assert project["progress_basis_points"] == 11100
    assert project["remaining_volume_m3"] == 0
    assert project["spent_cents"] == 550000
    assert project["budget_variance_cents"] == -50000
    assert project["budget_used_basis_points"] == 11000
    logs = list_logs(conn, project_id=1)
    assert [log["volume_m3"] for log in logs] == [333, 777]


def test_complete_requires_planned_volume(conn: sqlite3.Connection) -> None:
    make_project(conn)
    with pytest.raises(StateError) as exc:
        complete_project(conn, ACTOR, 1, force=True)
    assert exc.value.code == "invalid_dredging_project_transition"
    start_project(conn, ACTOR, 1)
    log_dredging(conn, ACTOR, project_id=1, logged_on="2027-03-02", volume_m3=999)
    with pytest.raises(StateError) as exc:
        complete_project(conn, ACTOR, 1)
    assert exc.value.code == "dredging_project_incomplete"
    assert get_project(conn, 1)["status"] == "in_progress"
    log_dredging(conn, ACTOR, project_id=1, logged_on="2027-03-03", volume_m3=1)
    done = complete_project(conn, ACTOR, 1, ends_on="2027-03-20")
    assert done["status"] == "completed"
    assert done["ends_on"] == "2027-03-20"
    assert done["progress_basis_points"] == 10000
    with pytest.raises(StateError):
        cancel_project(conn, ACTOR, 1)


def test_complete_forced_records_shortfall(conn: sqlite3.Connection) -> None:
    make_project(conn)
    start_project(conn, ACTOR, 1)
    log_dredging(conn, ACTOR, project_id=1, logged_on="2027-03-02", volume_m3=800)
    with pytest.raises(ValidationError) as exc:
        complete_project(conn, ACTOR, 1, force="yes")  # type: ignore[arg-type]
    assert exc.value.code == "invalid_force"
    done = complete_project(conn, ACTOR, 1, force=True)
    assert done["status"] == "completed"
    assert done["progress_basis_points"] == 8000
    detail = conn.execute(
        "SELECT detail FROM audit_log WHERE entity = 'dredging_project' " "AND action = 'complete'"
    ).fetchone()[0]
    assert detail == "forced at 800 of 1000 m3"


def test_transitions_and_listing(conn: sqlite3.Connection) -> None:
    make_project(conn)
    make_project(conn, name="South basin", starts_on="2027-02-01", ends_on="")
    assert [p["id"] for p in list_projects(conn)] == [2, 1]
    start_project(conn, ACTOR, 1)
    with pytest.raises(StateError) as exc:
        start_project(conn, ACTOR, 1)
    assert exc.value.code == "invalid_dredging_project_transition"
    assert [p["id"] for p in list_projects(conn, status="in_progress")] == [1]
    assert [p["id"] for p in list_projects(conn, status="planned")] == [2]
    with pytest.raises(ValidationError) as exc:
        list_projects(conn, status="done")
    assert exc.value.code == "invalid_choice"
    cancel_project(conn, ACTOR, 2)
    with pytest.raises(StateError):
        start_project(conn, ACTOR, 2)
    with pytest.raises(NotFoundError):
        list_logs(conn, project_id=99)


def test_report(conn: sqlite3.Connection) -> None:
    assert dredging_report(conn) == {
        "project_count": 0,
        "by_status": {"planned": 0, "in_progress": 0, "completed": 0, "cancelled": 0},
        "planned_volume_m3": 0,
        "removed_volume_m3": 0,
        "progress_basis_points": None,
        "budget_cents": 0,
        "spent_cents": 0,
        "budget_variance_cents": 0,
        "over_budget_count": 0,
        "log_count": 0,
    }
    make_project(conn)
    make_project(conn, name="South basin", planned_volume_m3=500, budget_cents=100000, ends_on="")
    start_project(conn, ACTOR, 1)
    log_dredging(
        conn, ACTOR, project_id=1, logged_on="2027-03-02", volume_m3=750, cost_cents=550000
    )
    report = dredging_report(conn)
    assert report["project_count"] == 2
    assert report["by_status"] == {
        "planned": 1,
        "in_progress": 1,
        "completed": 0,
        "cancelled": 0,
    }
    assert report["planned_volume_m3"] == 1500
    assert report["removed_volume_m3"] == 750
    assert report["progress_basis_points"] == 5000
    assert report["budget_cents"] == 600000
    assert report["spent_cents"] == 550000
    assert report["budget_variance_cents"] == 50000
    assert report["over_budget_count"] == 1
    assert report["log_count"] == 1


def test_audit_trail(conn: sqlite3.Connection) -> None:
    make_project(conn)
    start_project(conn, ACTOR, 1)
    log_dredging(
        conn, ACTOR, project_id=1, logged_on="2027-03-02", volume_m3=1000, cost_cents=450000
    )
    complete_project(conn, ACTOR, 1)
    rows = conn.execute(
        "SELECT actor, action, entity, entity_id FROM audit_log ORDER BY id"
    ).fetchall()
    assert [tuple(row) for row in rows] == [
        (ACTOR, "create", "dredging_project", 1),
        (ACTOR, "start", "dredging_project", 1),
        (ACTOR, "log", "dredging_log", 1),
        (ACTOR, "complete", "dredging_project", 1),
    ]
