"""Direct tests for the shared hire-fleet mechanics in ``hire_common``."""

import sqlite3
from datetime import date, datetime, timedelta

import pytest

from harborlog import hire_common
from harborlog.errors import (
    ConflictError,
    EnvironmentProblem,
    NotFoundError,
    StateError,
    ValidationError,
)
from harborlog.hire_common import FleetSpec
from tests.conftest import ACTOR

BIKES = FleetSpec(
    table="bikes",
    entity="bike",
    hire_table="bike_hires",
    hire_entity="bike_hire",
    hire_fk="bike_id",
)
DINGHIES = FleetSpec(
    table="dinghies",
    entity="dinghy",
    hire_table="dinghy_hires",
    hire_entity="dinghy_hire",
    hire_fk="dinghy_id",
    start_column="starts_on",
)
HIRE_SELECT = "SELECT h.*, b.code AS bike_code FROM bike_hires h JOIN bikes b ON b.id = h.bike_id "


def add_bike(conn: sqlite3.Connection, code: str = "B1") -> int:
    return hire_common.create_item(
        conn,
        ACTOR,
        BIKES,
        code=code,
        columns=("kind", "hourly_cents"),
        values=("city", 500),
        audit_detail=f"bike {code}",
    )


def audit_rows(conn: sqlite3.Connection) -> list[tuple[object, ...]]:
    return [
        tuple(row)
        for row in conn.execute(
            "SELECT actor, action, entity, entity_id, detail FROM audit_log ORDER BY id"
        ).fetchall()
    ]


def test_stamp_now_minute_and_moment() -> None:
    assert hire_common.stamp(datetime(2027, 3, 1, 9, 5)) == "2027-03-01T09:05"
    truncated = hire_common.now_minute(datetime(2027, 3, 1, 9, 5, 59, 999))
    assert truncated == datetime(2027, 3, 1, 9, 5)
    assert hire_common.moment("2027-03-01T09:05", "hired_at") == datetime(2027, 3, 1, 9, 5)
    assert hire_common.moment("", "hired_at").second == 0
    with pytest.raises(ValidationError) as caught:
        hire_common.moment("2027-03-01 09:05", "hired_at")
    assert caught.value.code == "invalid_datetime"


def test_billed_hours_boundaries() -> None:
    assert hire_common.billed_hours(0) == 1
    assert hire_common.billed_hours(60) == 1
    assert hire_common.billed_hours(61) == 2
    assert hire_common.billed_hours(150) == 3
    assert hire_common.billed_hours(0, minimum=0) == 0
    assert hire_common.billed_hours(30, minimum=0) == 1
    for bad in (-1, True):
        with pytest.raises(ValidationError) as caught:
            hire_common.billed_hours(bad, validate_minutes=True)
        assert caught.value.code == "invalid_minutes"


def test_create_item_duplicate_and_audit(conn: sqlite3.Connection) -> None:
    bike_id = add_bike(conn)
    item = hire_common.get_item(conn, BIKES, bike_id, "bike_id")
    assert item["code"] == "B1"
    assert item["status"] == "available"
    assert item["hourly_cents"] == 500
    assert audit_rows(conn)[-1] == (ACTOR, "create", "bike", bike_id, "bike B1")
    with pytest.raises(ConflictError) as caught:
        add_bike(conn)
    assert caught.value.code == "duplicate_bike_code"
    assert conn.execute("SELECT COUNT(*) FROM bikes").fetchone()[0] == 1
    with pytest.raises(NotFoundError) as caught:
        hire_common.get_item(conn, BIKES, 99, "bike_id")
    assert caught.value.code == "bike_not_found"


def test_allowlist_refusals(conn: sqlite3.Connection) -> None:
    bad_fleet = FleetSpec(table="customers", entity="customer")
    with pytest.raises(EnvironmentProblem) as caught:
        hire_common.create_item(conn, ACTOR, bad_fleet, code="X", audit_detail="x")
    assert caught.value.code == "unknown_table"
    assert caught.value.exit_status == 2
    with pytest.raises(EnvironmentProblem) as caught:
        hire_common.create_item(
            conn,
            ACTOR,
            BIKES,
            code="B9",
            columns=("email",),
            values=("a@example.com",),
            audit_detail="x",
        )
    assert caught.value.code == "unknown_column"
    with pytest.raises(EnvironmentProblem) as caught:
        hire_common.status_counts(conn, "customers", ("active",))
    assert caught.value.code == "unknown_table"
    bad_hire = FleetSpec(table="bikes", entity="bike", hire_table="invoices", hire_fk="bike_id")
    with pytest.raises(EnvironmentProblem) as caught:
        hire_common.returned_revenue(conn, bad_hire)
    assert caught.value.code == "unknown_table"
    with pytest.raises(EnvironmentProblem) as caught:
        hire_common.set_record_status(conn, ACTOR, bad_hire, 1, "lost", "lost")
    assert caught.value.code == "unknown_table"


def test_list_items_filters_and_validation(conn: sqlite3.Connection) -> None:
    add_bike(conn, "B2")
    add_bike(conn, "B1")
    rows = hire_common.list_items(
        conn, BIKES, limit=500, filters=(("status", "", hire_common.FLEET_STATUSES),)
    )
    assert [row["code"] for row in rows] == ["B1", "B2"]
    rows = hire_common.list_items(
        conn, BIKES, limit=1, filters=(("kind", "city", ("city", "mountain")),)
    )
    assert len(rows) == 1
    rows = hire_common.list_items(conn, BIKES, limit=500, filters=(("kind", "electric", None),))
    assert rows == []
    with pytest.raises(ValidationError) as caught:
        hire_common.list_items(
            conn, BIKES, limit=500, filters=(("status", "flying", hire_common.FLEET_STATUSES),)
        )
    assert caught.value.code == "invalid_choice"
    with pytest.raises(ValidationError):
        hire_common.list_items(conn, BIKES, limit=0, filters=())


def test_set_manual_status_guards(conn: sqlite3.Connection) -> None:
    bike_id = add_bike(conn)
    hire_common.set_manual_status(conn, ACTOR, BIKES, bike_id, "bike_id", "maintenance")
    assert hire_common.get_item(conn, BIKES, bike_id, "bike_id")["status"] == "maintenance"
    assert audit_rows(conn)[-1] == (ACTOR, "status", "bike", bike_id, "maintenance")
    # "hired" is never a manual target.
    with pytest.raises(ValidationError) as caught:
        hire_common.set_manual_status(conn, ACTOR, BIKES, bike_id, "bike_id", "hired")
    assert caught.value.code == "invalid_choice"
    conn.execute("UPDATE bikes SET status = 'hired' WHERE id = ?", (bike_id,))
    with pytest.raises(StateError) as caught:
        hire_common.set_manual_status(
            conn,
            ACTOR,
            BIKES,
            bike_id,
            "bike_id",
            "available",
            out_status="hired",
            out_code="bike_hired",
            out_message="bike {code} is out",
        )
    assert caught.value.code == "bike_hired"
    assert caught.value.message == "bike B1 is out"
    conn.execute("UPDATE bikes SET status = 'available' WHERE id = ?", (bike_id,))

    def refuse(_conn: sqlite3.Connection, _item: dict[str, object]) -> None:
        raise StateError("bike_has_active_hires", "still booked")

    with pytest.raises(StateError) as caught:
        hire_common.set_manual_status(
            conn, ACTOR, BIKES, bike_id, "bike_id", "retired", guard=refuse
        )
    assert caught.value.code == "bike_has_active_hires"
    assert hire_common.get_item(conn, BIKES, bike_id, "bike_id")["status"] == "available"


def test_require_no_active_and_active_customer(seeded: sqlite3.Connection) -> None:
    hire_common.require_no_active(
        seeded, "SELECT COUNT(*) FROM bikes", (), "bike_busy", "{active} active"
    )
    add_bike(seeded)
    with pytest.raises(StateError) as caught:
        hire_common.require_no_active(
            seeded, "SELECT COUNT(*) FROM bikes", (), "bike_busy", "{active} active"
        )
    assert caught.value.code == "bike_busy"
    assert caught.value.message == "1 active"
    assert hire_common.require_active_customer(seeded, 1)["name"] == "Ada Lovelace"
    seeded.execute("UPDATE customers SET status = 'closed' WHERE id = 1")
    with pytest.raises(StateError) as caught:
        hire_common.require_active_customer(seeded, 1)
    assert caught.value.code == "customer_not_active"


def test_start_close_and_duration(seeded: sqlite3.Connection) -> None:
    bike_id = add_bike(seeded)
    hire_id = hire_common.start_hire(
        seeded,
        ACTOR,
        BIKES,
        item_id=bike_id,
        customer_id=1,
        start=datetime(2027, 3, 1, 9, 0),
        audit_detail="bike B1 to customer 1",
    )
    assert hire_common.get_item(seeded, BIKES, bike_id, "bike_id")["status"] == "hired"
    hire = hire_common.get_hire(seeded, BIKES, HIRE_SELECT, hire_id)
    assert hire["status"] == "out"
    assert hire["duration_minutes"] is None
    assert hire["billed_hours"] is None
    assert hire["charge_cents"] is None
    minutes = hire_common.return_minutes(hire, datetime(2027, 3, 1, 10, 30))
    assert minutes == 90
    with pytest.raises(ValidationError) as caught:
        hire_common.return_minutes(hire, datetime(2027, 3, 1, 8, 59))
    assert caught.value.code == "returned_before_hired"
    hire_common.close_hire(
        seeded,
        ACTOR,
        BIKES,
        hire,
        hire_id,
        target="returned",
        action="return",
        audit_detail="2h 1000",
        returned_stamp="2027-03-01T10:30",
        charge_cents=1000,
        fleet_status="available",
    )
    hire = hire_common.get_hire(seeded, BIKES, HIRE_SELECT, hire_id)
    assert hire["status"] == "returned"
    assert hire["duration_minutes"] == 90
    assert hire["billed_hours"] == 2
    assert hire["charge_cents"] == 1000
    assert hire_common.get_item(seeded, BIKES, bike_id, "bike_id")["status"] == "available"
    assert audit_rows(seeded)[-1] == (ACTOR, "return", "bike_hire", hire_id, "2h 1000")
    assert hire_common.returned_revenue(seeded, BIKES) == 1000


def test_with_duration_variants() -> None:
    out: dict[str, object] = {"hired_at": "2027-03-01T09:00", "returned_at": None}
    assert hire_common.with_duration(dict(out), minimum_hours=None) == {
        **out,
        "duration_minutes": None,
    }
    done: dict[str, object] = {
        "hired_at": "2027-03-01T09:00",
        "returned_at": "2027-03-01T09:00",
    }
    decorated = hire_common.with_duration(dict(done), minimum_hours=0)
    assert decorated["duration_minutes"] == 0
    assert decorated["billed_hours"] == 0


def test_list_hires_filters(seeded: sqlite3.Connection) -> None:
    bike_id = add_bike(seeded)
    hire_common.start_hire(
        seeded,
        ACTOR,
        BIKES,
        item_id=bike_id,
        customer_id=1,
        start=datetime(2027, 3, 1, 9, 0),
        audit_detail="out",
    )
    rows = hire_common.list_hires(seeded, BIKES, HIRE_SELECT, order_column="hired_at")
    assert [row["bike_code"] for row in rows] == ["B1"]
    assert (
        hire_common.list_hires(
            seeded, BIKES, HIRE_SELECT, order_column="hired_at", status="returned"
        )
        == []
    )
    assert (
        hire_common.list_hires(seeded, BIKES, HIRE_SELECT, order_column="hired_at", customer_id=2)
        == []
    )
    with pytest.raises(ValidationError) as caught:
        hire_common.list_hires(seeded, BIKES, HIRE_SELECT, order_column="hired_at", status="gone")
    assert caught.value.code == "invalid_choice"
    with pytest.raises(EnvironmentProblem) as caught:
        hire_common.list_hires(seeded, BIKES, HIRE_SELECT, order_column="email")
    assert caught.value.code == "unknown_column"


def test_mark_lost_and_wrong_state(seeded: sqlite3.Connection) -> None:
    bike_id = add_bike(seeded)
    hire_id = hire_common.start_hire(
        seeded,
        ACTOR,
        BIKES,
        item_id=bike_id,
        customer_id=1,
        start=datetime(2027, 3, 1, 9, 0),
        audit_detail="out",
    )
    hire_common.mark_lost(
        seeded, ACTOR, BIKES, HIRE_SELECT, hire_id, code_key="bike_code", audit_detail="lost {code}"
    )
    assert hire_common.get_item(seeded, BIKES, bike_id, "bike_id")["status"] == "retired"
    hire = hire_common.get_hire(seeded, BIKES, HIRE_SELECT, hire_id)
    assert hire["status"] == "lost"
    assert hire["charge_cents"] is None
    assert audit_rows(seeded)[-1] == (ACTOR, "lost", "bike_hire", hire_id, "lost B1")
    with pytest.raises(StateError) as caught:
        hire_common.mark_lost(
            seeded,
            ACTOR,
            BIKES,
            HIRE_SELECT,
            hire_id,
            code_key="bike_code",
            audit_detail="lost {code}",
        )
    assert caught.value.code == "invalid_hire_transition"
    with pytest.raises(StateError) as caught:
        hire_common.mark_lost(
            seeded,
            ACTOR,
            BIKES,
            HIRE_SELECT,
            hire_id,
            field="checkout_id",
            code_key="bike_code",
            audit_detail="lost {code}",
        )
    assert caught.value.code == "invalid_checkout_transition"


def test_overdue_hires_strict_boundary(seeded: sqlite3.Connection) -> None:
    bike_id = add_bike(seeded)
    hire_common.start_hire(
        seeded,
        ACTOR,
        BIKES,
        item_id=bike_id,
        customer_id=1,
        start=datetime(2027, 3, 1, 9, 0),
        audit_detail="out",
    )
    exactly = hire_common.overdue_hires(
        seeded,
        BIKES,
        HIRE_SELECT,
        now=datetime(2027, 3, 1, 17, 0),
        after=timedelta(hours=8),
    )
    assert exactly == []
    overdue = hire_common.overdue_hires(
        seeded,
        BIKES,
        HIRE_SELECT,
        now=datetime(2027, 3, 1, 17, 1),
        after=timedelta(hours=8),
    )
    assert len(overdue) == 1
    assert overdue[0]["minutes_out"] == 481
    assert overdue[0]["overdue_by_minutes"] == 1


def test_book_window_clash_and_adjacent(seeded: sqlite3.Connection) -> None:
    dinghy_id = hire_common.create_item(
        seeded,
        ACTOR,
        DINGHIES,
        code="D1",
        columns=("seats", "daily_cents"),
        values=(4, 2500),
        audit_detail="dinghy D1",
    )
    seeded.execute(
        "INSERT INTO dinghy_hires (dinghy_id, customer_id, starts_on, ends_on, "
        "status, charge_cents, created_at) VALUES (?, 1, '2027-03-01', "
        "'2027-03-04', 'booked', 7500, '2027-01-01T00:00:00Z')",
        (dinghy_id,),
    )
    # Adjacent half-open windows do not clash.
    hire_common.book_window(
        seeded,
        DINGHIES,
        item_id=dinghy_id,
        start=date(2027, 3, 4),
        end=date(2027, 3, 6),
        code="dinghy_occupied",
        message="clash {clash}",
    )
    with pytest.raises(ConflictError) as caught:
        hire_common.book_window(
            seeded,
            DINGHIES,
            item_id=dinghy_id,
            start=date(2027, 3, 3),
            end=date(2027, 3, 5),
            code="dinghy_occupied",
            message="clash {clash}",
        )
    assert caught.value.code == "dinghy_occupied"
    assert caught.value.message == "clash 1"
    record: dict[str, object] = {"starts_on": "2027-03-01", "ends_on": "2027-03-04"}
    assert hire_common.window_days(record) == 3
    assert hire_common.in_use_today(seeded, DINGHIES, date(2027, 3, 3)) == 1
    assert hire_common.in_use_today(seeded, DINGHIES, date(2027, 3, 4)) == 0


def test_overdue_window_rows(seeded: sqlite3.Connection) -> None:
    dinghy_id = hire_common.create_item(
        seeded,
        ACTOR,
        DINGHIES,
        code="D1",
        columns=("seats", "daily_cents"),
        values=(4, 2500),
        audit_detail="dinghy D1",
    )
    seeded.execute(
        "INSERT INTO dinghy_hires (dinghy_id, customer_id, starts_on, ends_on, "
        "status, charge_cents, created_at) VALUES (?, 1, '2027-03-01', "
        "'2027-03-04', 'out', 7500, '2027-01-01T00:00:00Z')",
        (dinghy_id,),
    )
    select = "SELECT h.* FROM dinghy_hires h "
    assert hire_common.overdue_window_rows(seeded, select, alias="h", today=date(2027, 3, 4)) == []
    rows = hire_common.overdue_window_rows(seeded, select, alias="h", today=date(2027, 3, 6))
    assert [(row["id"], row["days_overdue"]) for row in rows] == [(1, 2)]


def test_report_pieces(conn: sqlite3.Connection) -> None:
    add_bike(conn, "B1")
    second = add_bike(conn, "B2")
    conn.execute("UPDATE bikes SET status = 'retired' WHERE id = ?", (second,))
    counts = hire_common.status_counts(conn, "bikes", hire_common.FLEET_STATUSES)
    assert counts == {"available": 1, "hired": 0, "maintenance": 0, "retired": 1}
    assert hire_common.working_fleet(counts) == 1
    assert hire_common.rentable_count(conn, BIKES) == 1
    assert hire_common.utilisation_basis_points(1, 3) == 3333
    assert hire_common.utilisation_basis_points(0, 0) is None
    assert hire_common.returned_revenue(conn, BIKES) == 0
