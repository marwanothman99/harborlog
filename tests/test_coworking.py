import sqlite3
from datetime import datetime

import pytest

from harborlog import coworking
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def make_zone(
    conn: sqlite3.Connection,
    code: str = "COW1",
    kind: str = "open",
    capacity: int = 10,
    desks: int = 8,
    monitors: int = 6,
    phone_booths: int = 2,
    lockers: int = 4,
) -> dict[str, object]:
    return coworking.create_zone(
        conn,
        ACTOR,
        code=code,
        name="Harbour coworking zone",
        kind=kind,
        capacity=capacity,
        desks=desks,
        monitors=monitors,
        phone_booths=phone_booths,
        lockers=lockers,
        hourly_cents=1500,
        deposit_cents=3000,
        monitor_cents=400,
        locker_cents=250,
    )


def book(
    conn: sqlite3.Connection,
    starts: str,
    ends: str,
    workers: int = 4,
    zone_id: int = 1,
    desks_used: int = 4,
    purpose: str = "solo",
    monitors_used: int = 3,
    booths_used: int = 1,
    lockers_used: int = 2,
) -> dict[str, object]:
    return coworking.book_zone(
        conn,
        ACTOR,
        zone_id=zone_id,
        customer_id=1,
        starts_at=starts,
        ends_at=ends,
        workers=workers,
        desks_used=desks_used,
        purpose=purpose,
        monitors_used=monitors_used,
        booths_used=booths_used,
        lockers_used=lockers_used,
    )


def test_zone_crud_kinds_and_duplicate_code(seeded: sqlite3.Connection) -> None:
    zone = make_zone(seeded)
    assert zone["kind"] == "open" and zone["desks"] == 8 and zone["monitors"] == 6
    assert zone["phone_booths"] == 2 and zone["lockers"] == 4
    assert zone["status"] == "available"
    make_zone(seeded, code="COW2", kind="team", capacity=12, desks=10, monitors=10)
    assert [row["code"] for row in coworking.list_zones(seeded)] == ["COW1", "COW2"]
    assert [row["code"] for row in coworking.list_zones(seeded, kind="team")] == ["COW2"]
    assert coworking.get_zone(seeded, 2)["capacity"] == 12
    with pytest.raises(MoorwiseError) as exc:
        make_zone(seeded)
    assert exc.value.code == "duplicate_coworking_code"
    with pytest.raises(MoorwiseError) as exc:
        coworking.list_zones(seeded, kind="vault")
    assert exc.value.code == "invalid_choice"


def test_zone_shape_gates(seeded: sqlite3.Connection) -> None:
    cases = [
        ({"desks": 11}, "invalid_coworking_desks"),
        ({"desks": 0}, "invalid_coworking_desks"),
        ({"monitors": 9}, "invalid_coworking_monitors"),
        ({"phone_booths": 11}, "invalid_coworking_phone_booths"),
        ({"lockers": 11}, "invalid_coworking_lockers"),
        ({"desks": True}, "invalid_coworking_desks"),
    ]
    for index, (overrides, code) in enumerate(cases):
        with pytest.raises(MoorwiseError) as exc:
            make_zone(seeded, code=f"BAD{index}", **overrides)  # type: ignore[arg-type]
        assert exc.value.code == code, overrides
    assert coworking.list_zones(seeded) == []


def test_booking_gates_overlap_and_adjacency(seeded: sqlite3.Connection) -> None:
    make_zone(seeded)
    made = book(seeded, "2027-03-01T09:00", "2027-03-01T11:30")
    assert made["guests"] == 4 and made["purpose"] == "solo"
    assert made["hourly_cents"] == 1500 and made["monitor_cents"] == 400
    adjacent = book(
        seeded,
        "2027-03-01T11:30",
        "2027-03-01T12:30",
        workers=1,
        desks_used=1,
        monitors_used=1,
        booths_used=0,
        lockers_used=0,
    )
    assert adjacent["status"] == "booked"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T11:00", "2027-03-01T12:00")
    assert exc.value.code == "coworking_zone_occupied"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-02T09:00", "2027-03-02T10:00", workers=11, desks_used=8)
    assert exc.value.code == "guests_exceed_capacity"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-02T09:00", "2027-03-02T21:30")
    assert exc.value.code == "coworking_booking_too_long"
    exact = book(
        seeded,
        "2027-03-03T08:00",
        "2027-03-03T20:00",
        workers=2,
        desks_used=2,
        monitors_used=2,
        booths_used=1,
        lockers_used=1,
    )
    assert exact["status"] == "booked"


def test_desk_monitor_booth_locker_and_purpose_gates(seeded: sqlite3.Connection) -> None:
    make_zone(seeded)
    make_zone(seeded, code="COW2", kind="team", capacity=12, desks=10, monitors=10)
    cases = [
        ({"desks_used": 5}, "invalid_coworking_desks_used"),
        ({"monitors_used": 5}, "invalid_coworking_monitors_used"),
        ({"booths_used": 5}, "invalid_coworking_booths_used"),
        ({"lockers_used": 5}, "invalid_coworking_lockers_used"),
        ({"purpose": "team"}, "coworking_team_needs_team_zone"),
        (
            {
                "workers": 1,
                "desks_used": 1,
                "monitors_used": 1,
                "booths_used": 0,
                "lockers_used": 0,
                "purpose": "team",
            },
            "coworking_team_needs_two_workers",
        ),
        ({"purpose": "calls", "booths_used": 0}, "coworking_calls_need_booth"),
        ({"workers": 9, "desks_used": 9}, "coworking_desks_exceed_zone"),
        (
            {"workers": 8, "desks_used": 8, "monitors_used": 7},
            "coworking_monitors_exceed_zone",
        ),
        ({"booths_used": 3}, "coworking_booths_exceed_zone"),
        ({"lockers_used": 4, "workers": 4}, "coworking_lockers_exceed_zone"),
    ]
    # lockers are 4, so shrink the last case through a small zone instead
    make_zone(
        seeded,
        code="COW3",
        kind="focus",
        capacity=6,
        desks=4,
        monitors=2,
        phone_booths=1,
        lockers=1,
    )
    for overrides, code in cases[:-1]:
        with pytest.raises(MoorwiseError) as exc:
            book(seeded, "2027-03-01T09:00", "2027-03-01T10:00", **overrides)  # type: ignore[arg-type]
        assert exc.value.code == code, overrides
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T09:00",
            "2027-03-01T10:00",
            zone_id=3,
            workers=2,
            desks_used=2,
            monitors_used=1,
            booths_used=0,
            lockers_used=2,
        )
    assert exc.value.code == "coworking_lockers_exceed_zone"
    team = book(seeded, "2027-03-01T09:00", "2027-03-01T10:00", zone_id=2, purpose="team")
    assert team["purpose"] == "team"
    calls = book(seeded, "2027-03-01T10:00", "2027-03-01T11:00", purpose="calls")
    assert calls["purpose"] == "calls"
    assert len(coworking.list_bookings(seeded)) == 2


def test_invoice_once_hire_lines_deposit_and_report(seeded: sqlite3.Connection) -> None:
    make_zone(seeded)
    book(seeded, "2027-03-01T09:00", "2027-03-01T11:30")
    with pytest.raises(MoorwiseError) as exc:
        coworking.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    assert exc.value.code == "coworking_booking_not_completed"
    coworking.transition_booking(seeded, ACTOR, 1, "completed")
    invoice = coworking.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    # 2.5 hours -> 3 started hours x 1500 + 3 monitors x 400 + 2 lockers x 250
    assert invoice["total_cents"] == 6200
    lines = invoice["lines"]
    assert isinstance(lines, list) and len(lines) == 3
    assert lines[1]["description"] == "Monitor hire"
    assert lines[2]["description"] == "Locker hire"
    with pytest.raises(MoorwiseError) as exc:
        coworking.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    assert exc.value.code == "coworking_booking_already_invoiced"
    settled = coworking.settle_deposit(seeded, ACTOR, 1, "forfeited")
    assert settled["deposit_status"] == "forfeited"
    report = coworking.coworking_report(seeded)
    assert report["zones"] == 1
    assert report["zones_by_kind"] == {"open": 1, "focus": 0, "team": 0}
    assert report["desks"] == 8 and report["phone_booths"] == 2
    assert report["workers"] == 4 and report["monitors_used"] == 3
    assert report["bookings_by_purpose"]["solo"] == 1  # type: ignore[index]
    assert report["deposits_forfeited_cents"] == 3000
    assert report["revenue_by_month"] == [{"month": "2027-03", "revenue_cents": 6200}]


def test_cancelled_deposit_rules_and_no_hire_lines(seeded: sqlite3.Connection) -> None:
    make_zone(seeded)
    book(seeded, "2027-03-01T09:00", "2027-03-01T10:00", monitors_used=0, lockers_used=0)
    coworking.transition_booking(seeded, ACTOR, 1, "cancelled")
    with pytest.raises(MoorwiseError) as exc:
        coworking.settle_deposit(seeded, ACTOR, 1, "forfeited")
    assert exc.value.code == "coworking_deposit_forfeit_needs_completed"
    assert coworking.settle_deposit(seeded, ACTOR, 1, "returned")["deposit_status"] == "returned"
    with pytest.raises(MoorwiseError) as exc:
        coworking.settle_deposit(seeded, ACTOR, 1, "returned")
    assert exc.value.code == "coworking_deposit_already_settled"
    book(seeded, "2027-03-01T09:00", "2027-03-01T10:00", monitors_used=0, lockers_used=0)
    coworking.transition_booking(seeded, ACTOR, 2, "completed")
    invoice = coworking.invoice_booking(seeded, ACTOR, booking_id=2, due_date="2027-03-15")
    assert invoice["total_cents"] == 1500
    assert len(invoice["lines"]) == 1  # type: ignore[arg-type]


def test_zone_status_guard(seeded: sqlite3.Connection) -> None:
    make_zone(seeded)
    book(seeded, "2999-03-01T09:00", "2999-03-01T10:00")
    with pytest.raises(MoorwiseError) as exc:
        coworking.set_zone_status(seeded, ACTOR, 1, "maintenance", now=datetime(2999, 3, 1, 8, 0))
    assert exc.value.code == "coworking_zone_has_future_bookings"
    coworking.transition_booking(seeded, ACTOR, 1, "cancelled")
    zone = coworking.set_zone_status(
        seeded, ACTOR, 1, "maintenance", now=datetime(2999, 3, 1, 8, 0)
    )
    assert zone["status"] == "maintenance"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2999-03-02T09:00", "2999-03-02T10:00")
    assert exc.value.code == "coworking_zone_not_available"
