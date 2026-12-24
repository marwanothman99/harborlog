import sqlite3

import pytest

from harborlog import rowing
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def make_studio(
    conn: sqlite3.Connection,
    code: str = "ROW1",
    kind: str = "mixed",
    capacity: int = 16,
    air_ergs: int = 8,
    water_ergs: int = 6,
    sliders: int = 8,
    screens: int = 2,
    heart_monitors: int = 10,
    seat_pads: int = 12,
) -> dict[str, object]:
    return rowing.create_studio(
        conn,
        ACTOR,
        code=code,
        name="Harbour rowing erg studio",
        kind=kind,
        capacity=capacity,
        air_ergs=air_ergs,
        water_ergs=water_ergs,
        sliders=sliders,
        screens=screens,
        heart_monitors=heart_monitors,
        seat_pads=seat_pads,
        hourly_cents=3000,
        deposit_cents=4000,
        monitor_cents=300,
        seat_pad_cents=200,
    )


def book(
    conn: sqlite3.Connection,
    starts: str,
    ends: str,
    rowers: int = 8,
    studio_id: int = 1,
    format: str = "race",
    level: str = "intermediate",
    coach: str = "Alex Rivers",
    youngest_age: int = 0,
    target_rate_spm: int = 32,
    target_split_seconds: int = 105,
    ergs_used: int = 8,
    sliders_used: int = 4,
    monitors_used: int = 6,
    seat_pads_used: int = 4,
) -> dict[str, object]:
    return rowing.book_studio(
        conn,
        ACTOR,
        studio_id=studio_id,
        customer_id=1,
        starts_at=starts,
        ends_at=ends,
        rowers=rowers,
        format=format,
        level=level,
        coach=coach,
        youngest_age=youngest_age,
        target_rate_spm=target_rate_spm,
        target_split_seconds=target_split_seconds,
        ergs_used=ergs_used,
        sliders_used=sliders_used,
        monitors_used=monitors_used,
        seat_pads_used=seat_pads_used,
    )


def test_studio_crud_and_duplicate_code(seeded: sqlite3.Connection) -> None:
    studio = make_studio(seeded)
    assert studio["kind"] == "mixed"
    assert studio["air_ergs"] == 8
    assert rowing.get_studio(seeded, 1)["code"] == "ROW1"
    make_studio(seeded, code="ROW2", kind="air", water_ergs=0, sliders=4)
    assert [s["code"] for s in rowing.list_studios(seeded, kind="air")] == ["ROW2"]
    with pytest.raises(MoorwiseError) as exc:
        make_studio(seeded)
    assert exc.value.code == "duplicate_rowing_code"


def test_studio_validation(seeded: sqlite3.Connection) -> None:
    for kwargs, code in [
        ({"kind": "dynamic"}, "invalid_choice"),
        ({"air_ergs": -1}, "invalid_rowing_air_ergs"),
        ({"water_ergs": 17}, "invalid_rowing_water_ergs"),
        ({"air_ergs": 0, "water_ergs": 0}, "invalid_rowing_ergs"),
        ({"air_ergs": 10, "water_ergs": 7}, "invalid_rowing_ergs"),
        ({"kind": "air"}, "rowing_air_studio_has_water_ergs"),
        ({"kind": "water"}, "rowing_water_studio_has_air_ergs"),
        ({"kind": "mixed", "water_ergs": 0}, "rowing_mixed_studio_needs_both_ergs"),
        ({"kind": "mixed", "air_ergs": 0}, "rowing_mixed_studio_needs_both_ergs"),
        ({"sliders": 15}, "invalid_rowing_sliders"),
        ({"screens": 13}, "invalid_rowing_screens"),
        ({"heart_monitors": True}, "invalid_rowing_heart_monitors"),
        ({"seat_pads": 17}, "invalid_rowing_seat_pads"),
        ({"capacity": 0}, "not_positive"),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            make_studio(seeded, **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code
    # Each kind at its boundary is allowed.
    make_studio(seeded, code="ROW1", kind="air", air_ergs=1, water_ergs=0, sliders=1)
    make_studio(seeded, code="ROW2", kind="water", air_ergs=0, water_ergs=1, sliders=0)
    make_studio(seeded, code="ROW3", kind="mixed", air_ergs=8, water_ergs=8, sliders=16)


def test_booking_gates(seeded: sqlite3.Connection) -> None:
    make_studio(seeded)
    make_studio(seeded, code="ROW2", kind="air", water_ergs=0, screens=0, sliders=4)
    cases = [
        ({"rowers": 17, "ergs_used": 17}, "guests_exceed_capacity"),
        ({"format": "sprint"}, "invalid_choice"),
        ({"coach": 7}, "invalid_rowing_coach"),
        ({"level": "advanced", "coach": "  "}, "rowing_advanced_needs_instructor"),
        ({"youngest_age": 121}, "invalid_rowing_youngest_age"),
        ({"youngest_age": 9}, "rowing_youngest_too_young"),
        ({"target_rate_spm": 43}, "invalid_rowing_target_rate_spm"),
        ({"target_rate_spm": 13}, "invalid_rowing_target_rate_spm"),
        (
            {"format": "steady", "target_rate_spm": 25, "target_split_seconds": 0},
            "rowing_steady_rate_too_high",
        ),
        (
            {"format": "intervals", "target_rate_spm": 23, "target_split_seconds": 0},
            "rowing_intervals_rate_too_low",
        ),
        ({"target_rate_spm": 27}, "rowing_race_rate_too_low"),
        ({"target_split_seconds": 241}, "invalid_rowing_target_split_seconds"),
        ({"target_split_seconds": 69}, "rowing_test_or_race_needs_target_split"),
        (
            {"format": "steady", "target_rate_spm": 20},
            "rowing_split_needs_test_or_race",
        ),
        ({"level": "beginner"}, "rowing_race_needs_experience"),
        ({"coach": ""}, "rowing_race_needs_coach"),
        (
            {"format": "technique", "target_rate_spm": 0, "target_split_seconds": 0, "coach": ""},
            "rowing_technique_needs_coach",
        ),
        ({"rowers": 1, "ergs_used": 1}, "rowing_race_needs_crew"),
        ({"ergs_used": 7}, "rowing_each_rower_needs_an_erg"),
        ({"ergs_used": 9}, "invalid_rowing_ergs_used"),
        ({"sliders_used": 9}, "invalid_rowing_sliders_used"),
        # A race in the screenless studio has nothing to race against.
        ({"studio_id": 2}, "rowing_race_needs_screen"),
        (
            {
                "rowers": 15,
                "ergs_used": 15,
                "sliders_used": 0,
                "monitors_used": 0,
                "seat_pads_used": 0,
            },
            "rowing_ergs_exceed_studio",
        ),
        (
            {"rowers": 9, "ergs_used": 9, "sliders_used": 9},
            "rowing_sliders_exceed_studio",
        ),
        (
            {"rowers": 11, "ergs_used": 11, "monitors_used": 11},
            "rowing_monitors_exceed_studio",
        ),
        (
            {"rowers": 13, "ergs_used": 13, "seat_pads_used": 13},
            "rowing_seat_pads_exceed_studio",
        ),
    ]
    for kwargs, code in cases:
        with pytest.raises(MoorwiseError) as exc:
            book(seeded, "2027-03-01T07:00", "2027-03-01T08:00", **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code, kwargs
    assert rowing.list_bookings(seeded) == []
    # Exactly at the erg count is allowed, youngest ten included.
    booking = book(
        seeded,
        "2027-03-01T07:00",
        "2027-03-01T08:00",
        rowers=14,
        ergs_used=14,
        sliders_used=8,
        monitors_used=10,
        seat_pads_used=12,
        youngest_age=10,
    )
    assert booking["guests"] == 14
    assert booking["format"] == "race"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T07:30", "2027-03-01T08:30")
    assert exc.value.code == "rowing_studio_occupied"
    # Adjacent window does not clash; a test piece declares its split.
    book(
        seeded,
        "2027-03-01T08:00",
        "2027-03-01T09:00",
        format="test",
        target_rate_spm=30,
        target_split_seconds=110,
    )
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-02T07:00", "2027-03-02T09:01")
    assert exc.value.code == "rowing_booking_too_long"
    # Exactly two hours is allowed.
    book(seeded, "2027-03-02T07:00", "2027-03-02T09:00")


def test_invoice_deposit_and_report(seeded: sqlite3.Connection) -> None:
    make_studio(seeded)
    booking = book(seeded, "2027-03-01T07:00", "2027-03-01T08:30")
    assert booking["monitor_cents"] == 300
    assert booking["seat_pad_cents"] == 200
    rowing.transition_booking(seeded, ACTOR, 1, "completed")
    invoice = rowing.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    # 1.5h bills 2 started hours at 3000, plus 6 monitors at 300
    # and 4 seat pads at 200.
    assert invoice["total_cents"] == 8600
    with pytest.raises(MoorwiseError) as exc:
        rowing.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    assert exc.value.code == "rowing_booking_already_invoiced"
    rowing.settle_deposit(seeded, ACTOR, 1, "forfeited")
    report = rowing.rowing_report(seeded)
    assert report["studios"] == 1
    assert report["studios_by_kind"] == {"air": 0, "water": 0, "mixed": 1}
    assert report["air_ergs"] == 8
    assert report["water_ergs"] == 6
    assert report["sliders"] == 8
    assert report["screens"] == 2
    assert report["heart_monitors"] == 10
    assert report["seat_pads"] == 12
    assert report["rowers"] == 8
    assert report["ergs_used"] == 8
    assert report["sliders_used"] == 4
    assert report["monitors_used"] == 6
    assert report["seat_pads_used"] == 4
    assert report["bookings_by_format"]["race"] == 1  # type: ignore[index]
    assert report["bookings_by_level"]["intermediate"] == 1  # type: ignore[index]
    assert report["deposits_forfeited_cents"] == 4000


def test_cancelled_deposit_rules(seeded: sqlite3.Connection) -> None:
    make_studio(seeded)
    book(
        seeded,
        "2027-03-01T07:00",
        "2027-03-01T08:00",
        rowers=5,
        format="steady",
        target_rate_spm=20,
        target_split_seconds=0,
        ergs_used=5,
        sliders_used=0,
        monitors_used=0,
        seat_pads_used=0,
    )
    rowing.transition_booking(seeded, ACTOR, 1, "cancelled")
    with pytest.raises(MoorwiseError) as exc:
        rowing.settle_deposit(seeded, ACTOR, 1, "forfeited")
    assert exc.value.code == "rowing_deposit_forfeit_needs_completed"
    rowing.settle_deposit(seeded, ACTOR, 1, "returned")
    with pytest.raises(MoorwiseError) as exc:
        rowing.settle_deposit(seeded, ACTOR, 1, "returned")
    assert exc.value.code == "rowing_deposit_already_settled"
    # The cancelled window is free again, and a hire-free piece
    # invoices as a single hourly line.
    book(
        seeded,
        "2027-03-01T07:00",
        "2027-03-01T08:00",
        rowers=5,
        format="steady",
        target_rate_spm=20,
        target_split_seconds=0,
        ergs_used=5,
        sliders_used=0,
        monitors_used=0,
        seat_pads_used=0,
    )
    rowing.transition_booking(seeded, ACTOR, 2, "completed")
    invoice = rowing.invoice_booking(seeded, ACTOR, booking_id=2, due_date="2027-03-15")
    assert invoice["total_cents"] == 3000
    assert len(invoice["lines"]) == 1  # type: ignore[arg-type]


def test_studio_status_guard(seeded: sqlite3.Connection) -> None:
    make_studio(seeded)
    book(seeded, "2999-03-01T07:00", "2999-03-01T08:00")
    with pytest.raises(MoorwiseError) as exc:
        rowing.set_studio_status(seeded, ACTOR, 1, "maintenance")
    assert exc.value.code == "rowing_studio_has_future_bookings"
    rowing.transition_booking(seeded, ACTOR, 1, "cancelled")
    assert rowing.set_studio_status(seeded, ACTOR, 1, "maintenance")["status"] == "maintenance"
