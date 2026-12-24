"""Navigation buoy servicing: inspections, defects and work."""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from harborlog import buoy_work, buoys
from harborlog.errors import ConflictError, StateError, ValidationError
from tests.conftest import ACTOR

TODAY = date(2027, 3, 1)


def _buoy(conn: sqlite3.Connection, code: str = "CH1") -> dict[str, object]:
    return buoys.create_buoy(
        conn,
        ACTOR,
        code=code,
        name="Channel entrance",
        kind="channel",
        latitude_e6=31_200_000,
        longitude_e6=29_900_000,
        light_characteristic="Fl G 3s",
        inspection_interval_days=90,
        installed_on="2027-01-01",
        today=TODAY,
    )


def test_create_buoy_normalises_code_and_derives_first_due(conn: sqlite3.Connection) -> None:
    buoy = _buoy(conn, "ch1")
    assert buoy["code"] == "CH1"
    assert buoy["status"] == "active"
    assert buoy["last_inspected_on"] is None
    # 2027-01-01 + 90 days.
    assert buoy["next_inspection_due_on"] == "2027-04-01"
    assert buoy["open_defects"] == 0
    with pytest.raises(ConflictError) as caught:
        _buoy(conn, "CH1")
    assert caught.value.code == "buoy_code_exists"


def test_create_buoy_validates_position_and_dates(conn: sqlite3.Connection) -> None:
    with pytest.raises(ValidationError) as caught:
        buoys.create_buoy(
            conn,
            ACTOR,
            code="X1",
            name="Nowhere",
            kind="special",
            latitude_e6=91_000_000,
            longitude_e6=0,
            installed_on="2027-01-01",
            today=TODAY,
        )
    assert caught.value.code == "invalid_latitude"
    with pytest.raises(ValidationError) as caught:
        buoys.create_buoy(
            conn,
            ACTOR,
            code="X1",
            name="Future",
            kind="special",
            latitude_e6=0,
            longitude_e6=0,
            installed_on="2027-03-02",
            today=TODAY,
        )
    assert caught.value.code == "date_in_future"
    assert buoys.list_buoys(conn) == []


def test_inspection_sets_next_due_and_raises_defect(conn: sqlite3.Connection) -> None:
    _buoy(conn)
    inspection = buoys.record_inspection(
        conn,
        ACTOR,
        buoy_id=1,
        inspected_on="2027-02-15",
        inspector="Harbour team",
        condition="poor",
        light_out=True,
        defect_severity="high",
        defect_description="Lamp dark",
        today=TODAY,
    )
    assert inspection["next_due_on"] == "2027-05-16"
    assert inspection["light_working"] == 0
    assert inspection["position_ok"] == 1
    assert inspection["defect_id"] == 1
    buoy = buoys.get_buoy(conn, 1)
    assert buoy["last_condition"] == "poor"
    assert buoy["next_inspection_due_on"] == "2027-05-16"
    assert buoy["open_defects"] == 1
    defect = buoys.get_defect(conn, 1)
    assert defect["inspection_id"] == 1
    assert defect["status"] == "open"


def test_inspection_refuses_half_a_defect_and_early_dates(conn: sqlite3.Connection) -> None:
    _buoy(conn)
    with pytest.raises(ValidationError) as caught:
        buoys.record_inspection(
            conn,
            ACTOR,
            buoy_id=1,
            inspected_on="2027-02-15",
            inspector="Team",
            condition="fair",
            defect_severity="low",
            today=TODAY,
        )
    assert caught.value.code == "incomplete_defect"
    with pytest.raises(ValidationError) as caught:
        buoys.record_inspection(
            conn,
            ACTOR,
            buoy_id=1,
            inspected_on="2026-12-31",
            inspector="Team",
            condition="good",
            today=TODAY,
        )
    assert caught.value.code == "inspection_before_installation"
    assert buoys.list_inspections(conn) == []


def test_work_lifecycle_resolves_linked_defect(conn: sqlite3.Connection) -> None:
    _buoy(conn)
    buoys.report_defect(
        conn,
        ACTOR,
        buoy_id=1,
        reported_on="2027-02-20",
        severity="medium",
        description="Chain worn",
        today=TODAY,
    )
    work = buoy_work.schedule_work(
        conn,
        ACTOR,
        buoy_id=1,
        kind="repair",
        scheduled_on="2027-03-05",
        defect_id=1,
        estimated_cents=40000,
    )
    assert work["status"] == "scheduled"
    assert buoys.get_defect(conn, 1)["status"] == "in_progress"
    with pytest.raises(ConflictError) as caught:
        buoy_work.schedule_work(
            conn, ACTOR, buoy_id=1, kind="repair", scheduled_on="2027-03-05", defect_id=1
        )
    assert caught.value.code == "buoy_work_exists"
    buoy_work.start_work(conn, ACTOR, 1)
    done = buoy_work.complete_work(
        conn, ACTOR, 1, completed_on="2027-03-01", actual_cents=37500, today=TODAY
    )
    assert done["status"] == "completed"
    assert done["actual_cents"] == 37500
    defect = buoys.get_defect(conn, 1)
    assert defect["status"] == "resolved"
    assert defect["resolved_on"] == "2027-03-01"
    with pytest.raises(StateError) as caught:
        buoy_work.complete_work(conn, ACTOR, 1, today=TODAY)
    assert caught.value.code == "work_not_open"


def test_cancel_work_reopens_defect_and_mismatch_refused(conn: sqlite3.Connection) -> None:
    _buoy(conn)
    _buoy(conn, "CH2")
    buoys.report_defect(
        conn,
        ACTOR,
        buoy_id=1,
        reported_on="2027-02-20",
        severity="low",
        description="Paint faded",
        today=TODAY,
    )
    with pytest.raises(ValidationError) as caught:
        buoy_work.schedule_work(
            conn, ACTOR, buoy_id=2, kind="cleaning", scheduled_on="2027-03-05", defect_id=1
        )
    assert caught.value.code == "defect_buoy_mismatch"
    buoy_work.schedule_work(
        conn, ACTOR, buoy_id=1, kind="cleaning", scheduled_on="2027-03-05", defect_id=1
    )
    buoy_work.cancel_work(conn, ACTOR, 1)
    assert buoys.get_defect(conn, 1)["status"] == "open"


def test_removal_blocked_by_open_items_then_allowed(conn: sqlite3.Connection) -> None:
    _buoy(conn)
    buoys.report_defect(
        conn,
        ACTOR,
        buoy_id=1,
        reported_on="2027-02-20",
        severity="critical",
        description="Off station",
        today=TODAY,
    )
    with pytest.raises(StateError) as caught:
        buoys.set_buoy_status(conn, ACTOR, 1, "removed")
    assert caught.value.code == "buoy_has_open_items"
    buoys.resolve_defect(
        conn, ACTOR, 1, resolved_on="2027-02-25", resolution="Repositioned", today=TODAY
    )
    removed = buoys.set_buoy_status(conn, ACTOR, 1, "removed")
    assert removed["status"] == "removed"
    with pytest.raises(StateError) as caught:
        buoys.record_inspection(
            conn,
            ACTOR,
            buoy_id=1,
            inspected_on="2027-03-01",
            inspector="Team",
            condition="good",
            today=TODAY,
        )
    assert caught.value.code == "buoy_removed"


def test_overdue_buoys_and_work(conn: sqlite3.Connection) -> None:
    _buoy(conn)
    _buoy(conn, "CH2")
    buoys.record_inspection(
        conn,
        ACTOR,
        buoy_id=2,
        inspected_on="2027-02-01",
        inspector="Team",
        condition="good",
        today=TODAY,
    )
    buoy_work.schedule_work(conn, ACTOR, buoy_id=1, kind="battery", scheduled_on="2027-02-20")
    # Buoy 1 never inspected: due 2027-04-01, not yet overdue on 2027-03-01.
    result = buoy_work.overdue(conn, as_of="2027-03-01")
    assert result["buoys"] == []
    work = result["work"]
    assert isinstance(work, list) and len(work) == 1
    assert work[0]["days_overdue"] == 9
    later = buoy_work.overdue(conn, as_of="2027-04-02")
    late = later["buoys"]
    assert isinstance(late, list) and len(late) == 1
    assert late[0]["code"] == "CH1"
    assert late[0]["days_overdue"] == 1


def test_report_counts_and_costs(conn: sqlite3.Connection) -> None:
    _buoy(conn)
    buoys.report_defect(
        conn,
        ACTOR,
        buoy_id=1,
        reported_on="2027-02-20",
        severity="high",
        description="Lamp dark",
        today=TODAY,
    )
    buoy_work.schedule_work(
        conn,
        ACTOR,
        buoy_id=1,
        kind="repair",
        scheduled_on="2027-02-25",
        defect_id=1,
        estimated_cents=50000,
    )
    buoy_work.complete_work(
        conn, ACTOR, 1, completed_on="2027-03-01", actual_cents=45000, today=TODAY
    )
    buoy_work.schedule_work(
        conn, ACTOR, buoy_id=1, kind="cleaning", scheduled_on="2027-06-01", estimated_cents=10000
    )
    report = buoy_work.buoys_report(conn, as_of="2027-03-01")
    assert report["buoys"] == 1
    assert report["open_defects"] == 0
    assert report["completed_work"] == 1
    assert report["completed_cost_cents"] == 45000
    assert report["estimated_open_cost_cents"] == 10000
    by_kind = report["by_kind"]
    assert isinstance(by_kind, dict) and by_kind["channel"] == 1
