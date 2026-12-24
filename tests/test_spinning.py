import sqlite3

import pytest

from harborlog import spinning
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def make_studio(
    conn: sqlite3.Connection,
    code: str = "SPN1",
    kind: str = "mixed",
    capacity: int = 16,
    bikes: int = 14,
    screens: int = 2,
    fans: int = 6,
    heart_monitors: int = 10,
    shoe_pairs: int = 12,
) -> dict[str, object]:
    return spinning.create_studio(
        conn,
        ACTOR,
        code=code,
        name="Harbour spinning studio",
        kind=kind,
        capacity=capacity,
        bikes=bikes,
        screens=screens,
        fans=fans,
        heart_monitors=heart_monitors,
        shoe_pairs=shoe_pairs,
        hourly_cents=2800,
        deposit_cents=4000,
        monitor_cents=300,
        shoe_cents=500,
    )


def book(
    conn: sqlite3.Connection,
    starts: str,
    ends: str,
    riders: int = 8,
    studio_id: int = 1,
    style: str = "rhythm",
    level: str = "intermediate",
    instructor: str = "Alex Rivers",
    bikes_used: int = 8,
    monitors_used: int = 6,
    shoes_used: int = 4,
) -> dict[str, object]:
    return spinning.book_studio(
        conn,
        ACTOR,
        studio_id=studio_id,
        customer_id=1,
        starts_at=starts,
        ends_at=ends,
        riders=riders,
        style=style,
        level=level,
        instructor=instructor,
        bikes_used=bikes_used,
        monitors_used=monitors_used,
        shoes_used=shoes_used,
    )


def test_studio_crud_and_duplicate_code(seeded: sqlite3.Connection) -> None:
    studio = make_studio(seeded)
    assert studio["kind"] == "mixed"
    assert studio["bikes"] == 14
    assert spinning.get_studio(seeded, 1)["code"] == "SPN1"
    make_studio(seeded, code="SPN2", kind="rhythm", fans=0)
    assert [s["code"] for s in spinning.list_studios(seeded, kind="rhythm")] == ["SPN2"]
    with pytest.raises(MoorwiseError) as exc:
        make_studio(seeded)
    assert exc.value.code == "duplicate_spinning_code"


def test_studio_validation(seeded: sqlite3.Connection) -> None:
    for kwargs, code in [
        ({"kind": "aerial"}, "invalid_choice"),
        ({"bikes": 0}, "invalid_spinning_bikes"),
        ({"bikes": 17}, "invalid_spinning_bikes"),
        ({"screens": 13}, "invalid_spinning_screens"),
        ({"fans": -1}, "invalid_spinning_fans"),
        ({"heart_monitors": True}, "invalid_spinning_heart_monitors"),
        ({"shoe_pairs": 17}, "invalid_spinning_shoe_pairs"),
        ({"capacity": 0}, "not_positive"),
        # A rhythm studio without screens is refused whole.
        ({"kind": "rhythm", "screens": 0}, "spinning_rhythm_studio_needs_screens"),
        (
            {"kind": "endurance", "fans": 0},
            "spinning_endurance_studio_needs_fans",
        ),
        # Mixed needs both screens and fans.
        ({"kind": "mixed", "screens": 0}, "spinning_rhythm_studio_needs_screens"),
        ({"kind": "mixed", "fans": 0}, "spinning_endurance_studio_needs_fans"),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            make_studio(seeded, **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code
    # Each kind at its boundary is allowed.
    make_studio(seeded, code="SPN1", kind="rhythm", screens=1, fans=0)
    make_studio(seeded, code="SPN2", kind="endurance", screens=0, fans=1)
    make_studio(seeded, code="SPN3", kind="mixed", screens=1, fans=1, bikes=16)


def test_booking_gates(seeded: sqlite3.Connection) -> None:
    make_studio(seeded)
    make_studio(seeded, code="SPN2", kind="endurance", screens=0)
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T07:00",
            "2027-03-01T08:00",
            riders=17,
            bikes_used=17,
            monitors_used=0,
            shoes_used=0,
        )
    assert exc.value.code == "guests_exceed_capacity"
    # A rhythm class in the endurance studio has no screens to ride to.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T07:00", "2027-03-01T08:00", studio_id=2)
    assert exc.value.code == "spinning_rhythm_needs_rhythm_studio"
    assert spinning.list_bookings(seeded) == []
    # Every rider rides a bike.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T07:00", "2027-03-01T08:00", bikes_used=7)
    assert exc.value.code == "spinning_each_rider_needs_a_bike"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T07:00", "2027-03-01T08:00", riders=8, bikes_used=9)
    assert exc.value.code == "invalid_spinning_bikes_used"
    # Inventory beyond the studio is refused whole.
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T07:00",
            "2027-03-01T08:00",
            riders=15,
            bikes_used=15,
            monitors_used=0,
            shoes_used=0,
        )
    assert exc.value.code == "spinning_bikes_exceed_studio"
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T07:00",
            "2027-03-01T08:00",
            riders=11,
            bikes_used=11,
            monitors_used=11,
            shoes_used=0,
        )
    assert exc.value.code == "spinning_monitors_exceed_studio"
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T07:00",
            "2027-03-01T08:00",
            riders=13,
            bikes_used=13,
            monitors_used=0,
            shoes_used=13,
        )
    assert exc.value.code == "spinning_shoes_exceed_studio"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T07:00", "2027-03-01T08:00", style="sprint")
    assert exc.value.code == "invalid_choice"
    # A HIIT class is never a beginner class.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T07:00", "2027-03-01T08:00", style="hiit", level="beginner")
    assert exc.value.code == "spinning_hiit_needs_experience"
    # An advanced class must name its instructor.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T07:00", "2027-03-01T08:00", level="advanced", instructor="  ")
    assert exc.value.code == "spinning_advanced_needs_instructor"
    # Exactly at the bike count is allowed.
    booking = book(
        seeded,
        "2027-03-01T07:00",
        "2027-03-01T08:00",
        riders=14,
        bikes_used=14,
        monitors_used=10,
        shoes_used=12,
    )
    assert booking["guests"] == 14
    assert booking["style"] == "rhythm"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T07:30", "2027-03-01T08:30")
    assert exc.value.code == "spinning_studio_occupied"
    # Adjacent window does not clash.
    book(seeded, "2027-03-01T08:00", "2027-03-01T09:00")
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-02T07:00", "2027-03-02T09:01")
    assert exc.value.code == "spinning_booking_too_long"
    # Exactly two hours is allowed.
    book(seeded, "2027-03-02T07:00", "2027-03-02T09:00")


def test_invoice_deposit_and_report(seeded: sqlite3.Connection) -> None:
    make_studio(seeded)
    booking = book(seeded, "2027-03-01T07:00", "2027-03-01T08:30")
    assert booking["monitor_cents"] == 300
    assert booking["shoe_cents"] == 500
    spinning.transition_booking(seeded, ACTOR, 1, "completed")
    invoice = spinning.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    # 1.5h bills 2 started hours at 2800, plus 6 monitors at 300
    # and 4 shoe pairs at 500.
    assert invoice["total_cents"] == 9400
    with pytest.raises(MoorwiseError) as exc:
        spinning.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    assert exc.value.code == "spinning_booking_already_invoiced"
    spinning.settle_deposit(seeded, ACTOR, 1, "forfeited")
    report = spinning.spinning_report(seeded)
    assert report["studios"] == 1
    assert report["studios_by_kind"] == {"rhythm": 0, "endurance": 0, "mixed": 1}
    assert report["bikes"] == 14
    assert report["screens"] == 2
    assert report["fans"] == 6
    assert report["heart_monitors"] == 10
    assert report["shoe_pairs"] == 12
    assert report["riders"] == 8
    assert report["bikes_used"] == 8
    assert report["monitors_used"] == 6
    assert report["shoes_used"] == 4
    assert report["bookings_by_style"]["rhythm"] == 1  # type: ignore[index]
    assert report["bookings_by_level"]["intermediate"] == 1  # type: ignore[index]
    assert report["deposits_forfeited_cents"] == 4000


def test_cancelled_deposit_rules(seeded: sqlite3.Connection) -> None:
    make_studio(seeded)
    book(
        seeded,
        "2027-03-01T07:00",
        "2027-03-01T08:00",
        riders=5,
        style="recovery",
        bikes_used=5,
        monitors_used=0,
        shoes_used=0,
    )
    spinning.transition_booking(seeded, ACTOR, 1, "cancelled")
    with pytest.raises(MoorwiseError) as exc:
        spinning.settle_deposit(seeded, ACTOR, 1, "forfeited")
    assert exc.value.code == "spinning_deposit_forfeit_needs_completed"
    spinning.settle_deposit(seeded, ACTOR, 1, "returned")
    with pytest.raises(MoorwiseError) as exc:
        spinning.settle_deposit(seeded, ACTOR, 1, "returned")
    assert exc.value.code == "spinning_deposit_already_settled"
    # The cancelled window is free again, and a hire-free class
    # invoices as a single hourly line.
    book(
        seeded,
        "2027-03-01T07:00",
        "2027-03-01T08:00",
        riders=5,
        style="recovery",
        bikes_used=5,
        monitors_used=0,
        shoes_used=0,
    )
    spinning.transition_booking(seeded, ACTOR, 2, "completed")
    invoice = spinning.invoice_booking(seeded, ACTOR, booking_id=2, due_date="2027-03-15")
    assert invoice["total_cents"] == 2800


def test_studio_status_guard(seeded: sqlite3.Connection) -> None:
    make_studio(seeded)
    book(seeded, "2999-03-01T07:00", "2999-03-01T08:00")
    with pytest.raises(MoorwiseError) as exc:
        spinning.set_studio_status(seeded, ACTOR, 1, "maintenance")
    assert exc.value.code == "spinning_studio_has_future_bookings"
    spinning.transition_booking(seeded, ACTOR, 1, "cancelled")
    assert spinning.set_studio_status(seeded, ACTOR, 1, "maintenance")["status"] == "maintenance"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2999-03-02T07:00", "2999-03-02T08:00")
    assert exc.value.code == "spinning_studio_not_available"
