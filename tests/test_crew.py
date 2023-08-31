import sqlite3
from collections.abc import Iterator

import pytest

from moorwise.crew import (
    SCHEMA_SQL,
    create_staff,
    get_shift,
    get_staff,
    list_shifts,
    list_staff,
    parse_datetime,
    payroll_report,
    schedule_shift,
    set_staff_status,
    transition_shift,
    weekly_hours,
)
from moorwise.errors import ConflictError, StateError, ValidationError
from moorwise.store import connect

ACTOR = "test-operator"


@pytest.fixture()
def conn() -> Iterator[sqlite3.Connection]:
    connection = connect(":memory:")
    connection.executescript(SCHEMA_SQL)
    yield connection
    connection.close()


@pytest.fixture()
def staffed(conn: sqlite3.Connection) -> sqlite3.Connection:
    create_staff(
        conn,
        ACTOR,
        name="Sam Dockhand",
        email="Sam@Example.com",
        role="dockhand",
        hourly_cents=2000,
    )
    create_staff(
        conn,
        ACTOR,
        name="Mia Mechanic",
        email="mia@example.com",
        role="mechanic",
        hourly_cents=3333,
    )
    return conn


def test_staff_email_lowercased_and_unique(staffed: sqlite3.Connection) -> None:
    assert get_staff(staffed, 1)["email"] == "sam@example.com"
    with pytest.raises(ConflictError) as exc:
        create_staff(
            staffed,
            ACTOR,
            name="Sam Again",
            email="SAM@example.com",
            role="cleaner",
            hourly_cents=1500,
        )
    assert exc.value.code == "duplicate_email"
    assert [row["name"] for row in list_staff(staffed, role="mechanic")] == ["Mia Mechanic"]


def test_inactive_staff_cannot_be_rostered(staffed: sqlite3.Connection) -> None:
    set_staff_status(staffed, ACTOR, 1, "inactive")
    assert [row["id"] for row in list_staff(staffed, status="inactive")] == [1]
    with pytest.raises(StateError) as exc:
        schedule_shift(
            staffed,
            ACTOR,
            staff_id=1,
            starts_at="2027-01-04T08:00",
            ends_at="2027-01-04T16:00",
        )
    assert exc.value.code == "staff_inactive"


def test_datetime_parsing_is_strict() -> None:
    assert parse_datetime("2027-01-04T08:30", "starts_at").hour == 8
    for bad in ("2027-01-04 08:30", "2027-1-4T08:30", "2027-01-04T08:30:00", "soon"):
        with pytest.raises(ValidationError) as exc:
            parse_datetime(bad, "starts_at")
        assert exc.value.code == "invalid_datetime"


def test_shift_length_boundary(staffed: sqlite3.Connection) -> None:
    # Exactly sixteen hours is allowed.
    shift = schedule_shift(
        staffed,
        ACTOR,
        staff_id=1,
        starts_at="2027-01-04T06:00",
        ends_at="2027-01-04T22:00",
    )
    assert shift["status"] == "scheduled"
    with pytest.raises(ValidationError) as exc:
        schedule_shift(
            staffed,
            ACTOR,
            staff_id=2,
            starts_at="2027-01-04T06:00",
            ends_at="2027-01-04T22:01",
        )
    assert exc.value.code == "shift_too_long"
    with pytest.raises(ValidationError) as exc:
        schedule_shift(
            staffed,
            ACTOR,
            staff_id=2,
            starts_at="2027-01-05T08:00",
            ends_at="2027-01-05T08:00",
        )
    assert exc.value.code == "invalid_shift_interval"


def test_overlap_refused_but_cancelled_shift_frees_the_slot(
    staffed: sqlite3.Connection,
) -> None:
    schedule_shift(
        staffed,
        ACTOR,
        staff_id=1,
        starts_at="2027-01-04T08:00",
        ends_at="2027-01-04T16:00",
    )
    with pytest.raises(ConflictError) as exc:
        schedule_shift(
            staffed,
            ACTOR,
            staff_id=1,
            starts_at="2027-01-04T15:00",
            ends_at="2027-01-04T20:00",
        )
    assert exc.value.code == "shift_overlap"
    # A different person may work the same hours.
    schedule_shift(
        staffed,
        ACTOR,
        staff_id=2,
        starts_at="2027-01-04T08:00",
        ends_at="2027-01-04T16:00",
    )
    transition_shift(staffed, ACTOR, 1, "cancelled")
    freed = schedule_shift(
        staffed,
        ACTOR,
        staff_id=1,
        starts_at="2027-01-04T08:00",
        ends_at="2027-01-04T16:00",
    )
    assert freed["status"] == "scheduled"
    assert len(list_shifts(staffed, staff_id=1)) == 2


def test_rest_rule_boundary(staffed: sqlite3.Connection) -> None:
    schedule_shift(
        staffed,
        ACTOR,
        staff_id=1,
        starts_at="2027-01-04T08:00",
        ends_at="2027-01-04T16:00",
    )
    # 7h59m of rest is refused...
    with pytest.raises(ConflictError) as exc:
        schedule_shift(
            staffed,
            ACTOR,
            staff_id=1,
            starts_at="2027-01-04T23:59",
            ends_at="2027-01-05T04:00",
        )
    assert exc.value.code == "insufficient_rest"
    # ...exactly eight hours is allowed.
    night = schedule_shift(
        staffed,
        ACTOR,
        staff_id=1,
        starts_at="2027-01-05T00:00",
        ends_at="2027-01-05T04:00",
    )
    assert night["starts_at"] == "2027-01-05T00:00"
    # The rule also guards the shift before an existing one.
    with pytest.raises(ConflictError) as exc:
        schedule_shift(
            staffed,
            ACTOR,
            staff_id=1,
            starts_at="2027-01-03T20:00",
            ends_at="2027-01-04T00:01",
        )
    assert exc.value.code == "insufficient_rest"


def test_shift_transitions_are_one_way(staffed: sqlite3.Connection) -> None:
    schedule_shift(
        staffed,
        ACTOR,
        staff_id=1,
        starts_at="2027-01-04T08:00",
        ends_at="2027-01-04T16:00",
    )
    done = transition_shift(staffed, ACTOR, 1, "completed")
    assert done["status"] == "completed"
    assert get_shift(staffed, 1)["staff_name"] == "Sam Dockhand"
    with pytest.raises(StateError) as exc:
        transition_shift(staffed, ACTOR, 1, "cancelled")
    assert exc.value.code == "invalid_shift_transition"


def test_weekly_hours_clip_at_week_bounds(staffed: sqlite3.Connection) -> None:
    # 2027-01-04 is a Monday. This shift starts Sunday night of the
    # previous week and runs two hours into Monday.
    schedule_shift(
        staffed,
        ACTOR,
        staff_id=1,
        starts_at="2027-01-03T22:00",
        ends_at="2027-01-04T02:00",
    )
    schedule_shift(
        staffed,
        ACTOR,
        staff_id=1,
        starts_at="2027-01-06T08:00",
        ends_at="2027-01-06T16:30",
    )
    cancelled = schedule_shift(
        staffed,
        ACTOR,
        staff_id=2,
        starts_at="2027-01-05T08:00",
        ends_at="2027-01-05T16:00",
    )
    transition_shift(staffed, ACTOR, int(str(cancelled["id"])), "cancelled")

    report = weekly_hours(staffed, "2027-01-07")  # a Thursday in the week
    assert report["week_start"] == "2027-01-04"
    assert report["week_end"] == "2027-01-11"
    by_id = {row["staff_id"]: row["minutes"] for row in report["staff"]}  # type: ignore[union-attr]
    # 120 clipped minutes from Sunday night plus 510 on Wednesday.
    assert by_id == {1: 630, 2: 0}
    previous = weekly_hours(staffed, "2026-12-28")
    previous_by_id = {
        row["staff_id"]: row["minutes"]
        for row in previous["staff"]  # type: ignore[union-attr]
    }
    assert previous_by_id == {1: 120, 2: 0}


def test_payroll_exact_cents_and_remainder(staffed: sqlite3.Connection) -> None:
    sam_shift = schedule_shift(
        staffed,
        ACTOR,
        staff_id=1,
        starts_at="2027-01-04T08:00",
        ends_at="2027-01-04T16:30",
    )
    mia_shift = schedule_shift(
        staffed,
        ACTOR,
        staff_id=2,
        starts_at="2027-01-04T08:00",
        ends_at="2027-01-04T15:20",
    )
    scheduled_only = schedule_shift(
        staffed,
        ACTOR,
        staff_id=1,
        starts_at="2027-01-06T08:00",
        ends_at="2027-01-06T16:00",
    )
    transition_shift(staffed, ACTOR, int(str(sam_shift["id"])), "completed")
    transition_shift(staffed, ACTOR, int(str(mia_shift["id"])), "completed")
    assert scheduled_only["status"] == "scheduled"

    report = payroll_report(staffed, "2027-01-01T00:00", "2027-02-01T00:00")
    entries = {row["staff_id"]: row for row in report["staff"]}  # type: ignore[union-attr]
    # Sam: 510 minutes at 2000 cents/hour = 17000 cents exactly.
    assert entries[1]["minutes"] == 510
    assert entries[1]["pay_cents"] == 17000
    assert entries[1]["remainder_sixtieths"] == 0
    # Mia: 440 minutes at 3333 cents/hour = 1466520/60 = 24442 rem 0...
    # 440 * 3333 = 1,466,520; //60 = 24,442 exactly? 24442*60 = 1,466,520.
    assert entries[2]["minutes"] == 440
    assert entries[2]["pay_cents"] == 24442
    assert entries[2]["remainder_sixtieths"] == 0
    assert report["total_minutes"] == 950
    assert report["total_pay_cents"] == 41442

    # A period clipping Mia's shift to 100 minutes leaves a remainder:
    # 100 * 3333 = 333,300; //60 = 5,555 exactly, so clip to 101 minutes:
    # 101 * 3333 = 336,633; //60 = 5,610, remainder 33 sixtieths.
    clipped = payroll_report(staffed, "2027-01-04T08:00", "2027-01-04T09:41")
    clipped_entries = {row["staff_id"]: row for row in clipped["staff"]}  # type: ignore[union-attr]
    assert clipped_entries[2]["minutes"] == 101
    assert clipped_entries[2]["pay_cents"] == 5610
    assert clipped_entries[2]["remainder_sixtieths"] == 33
    assert (
        clipped_entries[2]["pay_cents"] * 60  # type: ignore[operator]
        + clipped_entries[2]["remainder_sixtieths"]
        == 101 * 3333
    )


def test_mutations_are_audited(staffed: sqlite3.Connection) -> None:
    shift = schedule_shift(
        staffed,
        ACTOR,
        staff_id=1,
        starts_at="2027-01-04T08:00",
        ends_at="2027-01-04T16:00",
    )
    transition_shift(staffed, ACTOR, int(str(shift["id"])), "completed")
    actions = [
        row[0]
        for row in staffed.execute(
            "SELECT action FROM audit_log WHERE entity IN ('staff', 'shift') ORDER BY id"
        )
    ]
    assert actions == ["create", "create", "schedule", "completed"]
