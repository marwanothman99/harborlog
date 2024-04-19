import sqlite3
from collections.abc import Iterator
from datetime import date

import pytest

from moorwise.errors import ConflictError, NotFoundError, StateError, ValidationError
from moorwise.inspections import (
    SCHEMA_SQL,
    complete_inspection,
    due_inspections,
    get_inspection,
    inspections_report,
    list_inspections,
    list_items,
    overdue_corrective_actions,
    record_item,
    resolve_item,
    schedule_inspection,
)
from moorwise.store import connect

ACTOR = "test-operator"


@pytest.fixture()
def conn() -> Iterator[sqlite3.Connection]:
    connection = connect(":memory:")
    connection.executescript(SCHEMA_SQL)
    yield connection
    connection.close()


def schedule(conn: sqlite3.Connection, **overrides: object) -> dict[str, object]:
    fields: dict[str, object] = {
        "area": "dock",
        "inspector": "Sam Safety",
        "inspected_on": "2027-01-31",
        "interval_days": 30,
    }
    fields.update(overrides)
    return schedule_inspection(conn, ACTOR, **fields)  # type: ignore[arg-type]


def test_schedule_computes_next_due_and_validates(conn: sqlite3.Connection) -> None:
    inspection = schedule(conn, inspector="  Sam Safety  ")
    assert inspection["id"] == 1
    assert inspection["status"] == "scheduled"
    assert inspection["inspector"] == "Sam Safety"
    # 2027-01-31 + 30 days crosses the short February.
    assert inspection["next_due_on"] == "2027-03-02"
    assert inspection["items"] == []
    assert inspection["by_result"] == {"pass": 0, "fail": 0, "na": 0}

    leap = schedule(conn, area="fire", inspected_on="2028-02-28", interval_days=2)
    assert leap["next_due_on"] == "2028-03-01"

    with pytest.raises(ValidationError) as exc:
        schedule(conn, area="pool")
    assert exc.value.code == "invalid_choice"
    for interval in (0, -7, True):
        with pytest.raises(ValidationError):
            schedule(conn, interval_days=interval)
    with pytest.raises(ValidationError) as exc:
        schedule(conn, inspected_on="2027-1-31")
    assert exc.value.code == "invalid_date"
    with pytest.raises(ValidationError) as exc:
        schedule(conn, inspector="   ")
    assert exc.value.code == "blank_field"
    with pytest.raises(NotFoundError) as exc:
        get_inspection(conn, 99)
    assert exc.value.code == "inspection_not_found"


def test_record_items_and_complete_failed(conn: sqlite3.Connection) -> None:
    schedule(conn)
    cleat = record_item(conn, ACTOR, 1, item="Cleats secure", result="pass")
    assert cleat["id"] == 1
    assert cleat["resolved"] is False
    assert cleat["due_on"] is None
    record_item(conn, ACTOR, 1, item="Ladder present", result="na")
    light = record_item(
        conn,
        ACTOR,
        1,
        item="Dock lighting",
        result="fail",
        corrective_action="Replace two failed lamps",
        due_on="2027-02-14",
    )
    assert light["corrective_action"] == "Replace two failed lamps"

    completed = complete_inspection(conn, ACTOR, 1)
    assert completed["status"] == "failed"
    assert completed["item_count"] == 3
    assert completed["by_result"] == {"pass": 1, "fail": 1, "na": 1}
    assert completed["unresolved_failures"] == 1
    assert [item["item"] for item in list_items(conn, 1)] == [
        "Cleats secure",
        "Ladder present",
        "Dock lighting",
    ]

    with pytest.raises(StateError) as exc:
        record_item(conn, ACTOR, 1, item="Late item", result="pass")
    assert exc.value.code == "inspection_not_scheduled"
    with pytest.raises(StateError) as exc:
        complete_inspection(conn, ACTOR, 1)
    assert exc.value.code == "inspection_already_completed"


def test_complete_passed_and_empty_refused(conn: sqlite3.Connection) -> None:
    schedule(conn, area="water")
    with pytest.raises(StateError) as exc:
        complete_inspection(conn, ACTOR, 1)
    assert exc.value.code == "inspection_has_no_items"

    record_item(conn, ACTOR, 1, item="Potable hoses flushed", result="pass")
    record_item(conn, ACTOR, 1, item="Backflow preventer", result="na")
    completed = complete_inspection(conn, ACTOR, 1)
    # na neither passes nor fails the inspection.
    assert completed["status"] == "passed"
    assert completed["unresolved_failures"] == 0


def test_failed_item_requires_corrective_action_and_due(conn: sqlite3.Connection) -> None:
    schedule(conn)
    with pytest.raises(ValidationError) as exc:
        record_item(conn, ACTOR, 1, item="Fuel shutoff", result="fail", due_on="2027-02-10")
    assert exc.value.code == "blank_field"
    with pytest.raises(ValidationError) as exc:
        record_item(
            conn, ACTOR, 1, item="Fuel shutoff", result="fail", corrective_action="Repair valve"
        )
    assert exc.value.code == "corrective_due_required"
    with pytest.raises(ValidationError) as exc:
        record_item(
            conn,
            ACTOR,
            1,
            item="Fuel shutoff",
            result="fail",
            corrective_action="Repair valve",
            due_on="2027-01-30",
        )
    assert exc.value.code == "corrective_due_before_inspection"
    with pytest.raises(ValidationError) as exc:
        record_item(
            conn,
            ACTOR,
            1,
            item="Fuel shutoff",
            result="pass",
            corrective_action="Repair valve",
            due_on="2027-02-10",
        )
    assert exc.value.code == "corrective_action_not_applicable"
    with pytest.raises(ValidationError) as exc:
        record_item(conn, ACTOR, 1, item="Fuel shutoff", result="maybe")
    assert exc.value.code == "invalid_choice"

    # Due on the inspection day itself is allowed.
    record_item(
        conn,
        ACTOR,
        1,
        item="Fuel shutoff",
        result="fail",
        corrective_action="Repair valve",
        due_on="2027-01-31",
    )
    with pytest.raises(ConflictError) as exc:
        record_item(conn, ACTOR, 1, item="fuel SHUTOFF", result="pass")
    assert exc.value.code == "duplicate_inspection_item"
    with pytest.raises(NotFoundError) as exc:
        record_item(conn, ACTOR, 99, item="Anything", result="pass")
    assert exc.value.code == "inspection_not_found"


def test_resolve_item_rules(conn: sqlite3.Connection) -> None:
    schedule(conn)
    record_item(conn, ACTOR, 1, item="Cleats secure", result="pass")
    record_item(
        conn,
        ACTOR,
        1,
        item="Dock lighting",
        result="fail",
        corrective_action="Replace lamps",
        due_on="2027-02-14",
    )
    complete_inspection(conn, ACTOR, 1)

    with pytest.raises(StateError) as exc:
        resolve_item(conn, ACTOR, 1)
    assert exc.value.code == "item_not_corrective"
    resolved = resolve_item(conn, ACTOR, 2)
    assert resolved["resolved"] is True
    with pytest.raises(StateError) as exc:
        resolve_item(conn, ACTOR, 2)
    assert exc.value.code == "item_already_resolved"
    with pytest.raises(NotFoundError) as exc:
        resolve_item(conn, ACTOR, 99)
    assert exc.value.code == "inspection_item_not_found"

    # Resolving the failure does not rewrite the verdict.
    inspection = get_inspection(conn, 1)
    assert inspection["status"] == "failed"
    assert inspection["unresolved_failures"] == 0


def test_overdue_corrective_actions_boundary(conn: sqlite3.Connection) -> None:
    schedule(conn)
    record_item(
        conn,
        ACTOR,
        1,
        item="Dock lighting",
        result="fail",
        corrective_action="Replace lamps",
        due_on="2027-02-14",
    )
    record_item(
        conn,
        ACTOR,
        1,
        item="Fire extinguisher",
        result="fail",
        corrective_action="Recharge extinguisher",
        due_on="2027-02-20",
    )
    complete_inspection(conn, ACTOR, 1)

    # Due today is not yet overdue; the day after, it is by one day.
    assert overdue_corrective_actions(conn, date(2027, 2, 14)) == []
    overdue = overdue_corrective_actions(conn, date(2027, 2, 15))
    assert [(item["item"], item["days_overdue"], item["area"]) for item in overdue] == [
        ("Dock lighting", 1, "dock")
    ]
    both = overdue_corrective_actions(conn, date(2027, 3, 1))
    assert [item["days_overdue"] for item in both] == [15, 9]

    resolve_item(conn, ACTOR, 1)
    remaining = overdue_corrective_actions(conn, date(2027, 3, 1))
    assert [item["item"] for item in remaining] == ["Fire extinguisher"]


def test_due_inspections_horizon_and_overdue(conn: sqlite3.Connection) -> None:
    schedule(conn, area="dock", inspected_on="2027-02-01")
    schedule(conn, area="fuel", inspected_on="2027-02-10")
    schedule(conn, area="fire", inspected_on="2027-03-15")
    done = schedule(conn, area="yard", inspected_on="2027-02-05")
    record_item(conn, ACTOR, int(done["id"]), item="Crane slings", result="pass")
    complete_inspection(conn, ACTOR, int(done["id"]))

    due = due_inspections(conn, date(2027, 2, 5), horizon_days=5)
    assert [(entry["area"], entry["days_until_due"], entry["is_overdue"]) for entry in due] == [
        ("dock", -4, True),
        ("fuel", 5, False),
    ]
    # Completed inspections never appear, however near their date.
    assert due_inspections(conn, date(2027, 2, 5), horizon_days=0)[0]["area"] == "dock"
    with pytest.raises(ValidationError) as exc:
        due_inspections(conn, date(2027, 2, 5), horizon_days=-1)
    assert exc.value.code == "invalid_horizon"


def test_list_filters(conn: sqlite3.Connection) -> None:
    schedule(conn, area="dock", inspected_on="2027-02-01")
    schedule(conn, area="fuel", inspected_on="2027-01-15")
    schedule(conn, area="dock", inspected_on="2027-03-01")
    assert [entry["id"] for entry in list_inspections(conn)] == [2, 1, 3]
    assert [entry["id"] for entry in list_inspections(conn, area="dock")] == [1, 3]
    assert list_inspections(conn, status="passed") == []
    with pytest.raises(ValidationError):
        list_inspections(conn, status="done")


def test_report_compliance_exact(conn: sqlite3.Connection) -> None:
    empty = inspections_report(conn, date(2027, 2, 1))
    assert empty["total"] == 0
    assert empty["compliance_basis_points"] is None
    assert empty["item_compliance_basis_points"] is None
    assert empty["by_status"] == {"scheduled": 0, "passed": 0, "failed": 0}

    # Two passed inspections: 3 pass, 1 na between them.
    schedule(conn, area="dock", inspected_on="2027-01-10")
    record_item(conn, ACTOR, 1, item="Cleats", result="pass")
    record_item(conn, ACTOR, 1, item="Ladders", result="pass")
    complete_inspection(conn, ACTOR, 1)
    schedule(conn, area="water", inspected_on="2027-01-12")
    record_item(conn, ACTOR, 2, item="Hoses", result="pass")
    record_item(conn, ACTOR, 2, item="Backflow", result="na")
    complete_inspection(conn, ACTOR, 2)
    # One failed inspection: 0 pass, 2 fail, one since resolved.
    schedule(conn, area="fuel", inspected_on="2027-01-20")
    record_item(
        conn,
        ACTOR,
        3,
        item="Shutoff valve",
        result="fail",
        corrective_action="Repair valve",
        due_on="2027-01-25",
    )
    record_item(
        conn,
        ACTOR,
        3,
        item="Spill kit",
        result="fail",
        corrective_action="Restock spill kit",
        due_on="2027-02-10",
    )
    complete_inspection(conn, ACTOR, 3)
    resolve_item(conn, ACTOR, 5)
    # One scheduled inspection inside the horizon, one outside.
    schedule(conn, area="fire", inspected_on="2027-02-20")
    schedule(conn, area="yard", inspected_on="2027-05-01")

    report = inspections_report(conn, date(2027, 2, 1), horizon_days=30)
    assert report["total"] == 5
    assert report["by_status"] == {"scheduled": 2, "passed": 2, "failed": 1}
    assert report["completed"] == 3
    # 2 of 3 inspections passed; 3 of 5 decisive items passed.
    assert report["compliance_basis_points"] == 6666
    assert report["item_compliance_basis_points"] == 6000
    assert report["items_pass"] == 3
    assert report["items_fail"] == 2
    assert report["items_na"] == 1
    assert report["unresolved_failures"] == 1
    by_area = report["by_area"]
    assert isinstance(by_area, dict)
    assert by_area["fuel"] == {"total": 1, "scheduled": 0, "passed": 0, "failed": 1}
    assert by_area["electrical"] == {"total": 0, "scheduled": 0, "passed": 0, "failed": 0}
    assert report["due_count"] == 1
    assert report["overdue_inspections"] == 0
    assert report["overdue_corrective_count"] == 0

    later = inspections_report(conn, date(2027, 2, 15), horizon_days=30)
    assert later["overdue_corrective_count"] == 1
    overdue = later["overdue_corrective_actions"]
    assert isinstance(overdue, list)
    assert overdue[0]["item"] == "Spill kit"
    assert overdue[0]["days_overdue"] == 5


def test_audit_trail(conn: sqlite3.Connection) -> None:
    schedule(conn)
    record_item(conn, ACTOR, 1, item="Cleats", result="pass")
    record_item(
        conn,
        ACTOR,
        1,
        item="Lighting",
        result="fail",
        corrective_action="Replace lamps",
        due_on="2027-02-14",
    )
    complete_inspection(conn, ACTOR, 1)
    resolve_item(conn, ACTOR, 2)
    rows = conn.execute(
        "SELECT actor, action, entity, entity_id FROM audit_log ORDER BY id"
    ).fetchall()
    assert [tuple(row) for row in rows] == [
        (ACTOR, "schedule", "inspection", 1),
        (ACTOR, "item", "inspection", 1),
        (ACTOR, "item", "inspection", 1),
        (ACTOR, "complete", "inspection", 1),
        (ACTOR, "resolve", "inspection_item", 2),
    ]
