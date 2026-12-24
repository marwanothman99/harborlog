import sqlite3

import pytest

from harborlog import archery
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def make_range(
    conn: sqlite3.Connection,
    code: str = "AR1",
    kind: str = "outdoor",
    capacity: int = 12,
    lanes: int = 6,
    max_distance_m: int = 70,
    target_faces: int = 12,
    bow_sets: int = 8,
    arm_guard_sets: int = 8,
    floodlit: bool = False,
) -> dict[str, object]:
    return archery.create_range(
        conn,
        ACTOR,
        code=code,
        name="Harbour archery range",
        kind=kind,
        capacity=capacity,
        lanes=lanes,
        max_distance_m=max_distance_m,
        target_faces=target_faces,
        bow_sets=bow_sets,
        arm_guard_sets=arm_guard_sets,
        floodlit=floodlit,
        hourly_cents=3000,
        deposit_cents=5000,
        bow_cents=600,
        arm_guard_cents=200,
        face_cents=300,
    )


def book(
    conn: sqlite3.Connection,
    starts: str,
    ends: str,
    archers: int = 4,
    range_id: int = 1,
    discipline: str = "recurve",
    purpose: str = "practice",
    level: str = "intermediate",
    instructor: str = "",
    distance_m: int = 50,
    lanes_used: int = 2,
    bows_used: int = 3,
    arm_guards_used: int = 4,
    faces_used: int = 2,
    youngest_age: int = 21,
) -> dict[str, object]:
    return archery.book_range(
        conn,
        ACTOR,
        range_id=range_id,
        customer_id=1,
        starts_at=starts,
        ends_at=ends,
        archers=archers,
        discipline=discipline,
        purpose=purpose,
        level=level,
        instructor=instructor,
        distance_m=distance_m,
        lanes_used=lanes_used,
        bows_used=bows_used,
        arm_guards_used=arm_guards_used,
        faces_used=faces_used,
        youngest_age=youngest_age,
    )


def test_range_crud_and_duplicate_code(seeded: sqlite3.Connection) -> None:
    range_row = make_range(seeded)
    assert range_row["kind"] == "outdoor"
    assert range_row["max_distance_m"] == 70
    assert range_row["floodlit"] == 0
    assert archery.get_range(seeded, 1)["code"] == "AR1"
    make_range(seeded, code="AR2", kind="indoor", lanes=4, max_distance_m=18)
    assert [r["code"] for r in archery.list_ranges(seeded, kind="indoor")] == ["AR2"]
    with pytest.raises(MoorwiseError) as exc:
        make_range(seeded)
    assert exc.value.code == "duplicate_archery_code"


def test_range_validation(seeded: sqlite3.Connection) -> None:
    for kwargs, code in [
        ({"kind": "rooftop"}, "invalid_choice"),
        # An outdoor range reaches at least 30 m.
        ({"max_distance_m": 25}, "invalid_archery_max_distance_m"),
        ({"max_distance_m": 91}, "invalid_archery_max_distance_m"),
        ({"max_distance_m": True}, "invalid_archery_max_distance_m"),
        # An indoor hall shoots at most 25 m and carries no floodlights.
        ({"kind": "indoor", "max_distance_m": 30}, "invalid_archery_max_distance_m"),
        (
            {"kind": "indoor", "max_distance_m": 18, "floodlit": True},
            "archery_indoor_not_floodlit",
        ),
        # A field course is walked between 20 m and 60 m.
        ({"kind": "field", "max_distance_m": 70}, "invalid_archery_max_distance_m"),
        ({"lanes": 0}, "invalid_archery_lanes"),
        ({"lanes": 25}, "invalid_archery_lanes"),
        ({"lanes": 13}, "invalid_archery_lanes"),
        ({"target_faces": 49}, "invalid_archery_target_faces"),
        ({"bow_sets": 13}, "invalid_archery_bow_sets"),
        ({"arm_guard_sets": True}, "invalid_archery_arm_guard_sets"),
        ({"floodlit": 1}, "invalid_archery_floodlit"),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            make_range(seeded, **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code
    # Boundaries are allowed: shortest outdoor range, floodlit.
    range_row = make_range(seeded, max_distance_m=30, floodlit=True)
    assert range_row["max_distance_m"] == 30
    assert range_row["floodlit"] == 1


def test_booking_gates(seeded: sqlite3.Connection) -> None:
    make_range(seeded)
    make_range(seeded, code="AR2", kind="indoor", lanes=4, max_distance_m=18)
    for kwargs, code in [
        ({"archers": 0}, "invalid_archery_archers"),
        ({"archers": 65}, "invalid_archery_archers"),
        ({"archers": True}, "invalid_archery_archers"),
        ({"discipline": "crossbow"}, "invalid_choice"),
        ({"purpose": "hunting"}, "invalid_choice"),
        ({"level": "expert"}, "invalid_choice"),
        ({"distance_m": 4}, "invalid_archery_distance_m"),
        ({"distance_m": 91}, "invalid_archery_distance_m"),
        ({"level": "beginner", "distance_m": 50}, "archery_beginner_distance_too_long"),
        ({"youngest_age": 121}, "invalid_archery_youngest_age"),
        ({"youngest_age": 7}, "archery_youngest_too_young"),
        ({"purpose": "coaching"}, "archery_coaching_needs_instructor"),
        ({"purpose": "competition"}, "archery_competition_needs_instructor"),
        (
            {"level": "beginner", "distance_m": 18, "arm_guards_used": 4},
            "archery_beginner_needs_instructor",
        ),
        ({"youngest_age": 10}, "archery_junior_needs_instructor"),
        ({"instructor": "x" * 121}, "invalid_archery_instructor"),
        ({"lanes_used": 0}, "invalid_archery_lanes_used"),
        ({"lanes_used": 5}, "invalid_archery_lanes_used"),
        ({"bows_used": 5}, "invalid_archery_bows_used"),
        ({"arm_guards_used": 5}, "invalid_archery_arm_guards_used"),
        ({"faces_used": 3}, "invalid_archery_faces_used"),
        (
            {
                "level": "beginner",
                "distance_m": 18,
                "instructor": "Sam Coach",
                "arm_guards_used": 3,
            },
            "archery_beginner_needs_arm_guards",
        ),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            book(seeded, "2027-03-01T17:00", "2027-03-01T18:00", **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code
    assert archery.list_bookings(seeded) == []
    # Past the range's own maximum distance is refused whole.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:00", range_id=2, distance_m=25)
    assert exc.value.code == "archery_distance_exceeds_range"
    # An unlit outdoor range closes at 19:00.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T18:00", "2027-03-01T19:30")
    assert exc.value.code == "archery_range_not_floodlit"
    assert archery.list_bookings(seeded) == []
    # Inventory gates: lanes, bows, arm guards, target faces.
    make_range(
        seeded, code="AR3", lanes=2, target_faces=1, bow_sets=1, arm_guard_sets=1, floodlit=True
    )
    for kwargs, code in [
        ({"lanes_used": 3, "faces_used": 1}, "archery_lanes_exceed_range"),
        ({"bows_used": 2}, "archery_bows_exceed_range"),
        ({"bows_used": 1, "arm_guards_used": 2}, "archery_arm_guards_exceed_range"),
        (
            {"bows_used": 1, "arm_guards_used": 1, "faces_used": 2},
            "archery_faces_exceed_range",
        ),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            book(
                seeded,
                "2027-03-01T17:00",
                "2027-03-01T18:00",
                range_id=3,
                **kwargs,  # type: ignore[arg-type]
            )
        assert exc.value.code == code
    # Over capacity is refused whole.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:00", archers=13, lanes_used=2)
    assert exc.value.code == "archery_range_too_small"
    # A junior under a named instructor, beginners in arm guards
    # at short distance: both shoot.
    booking = book(
        seeded,
        "2027-03-01T17:00",
        "2027-03-01T18:00",
        level="beginner",
        instructor="Sam Coach",
        distance_m=18,
        youngest_age=10,
    )
    assert booking["guests"] == 4
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:30", "2027-03-01T18:30")
    assert exc.value.code == "archery_range_occupied"
    # Adjacent window does not clash, ending at the 19:00 close.
    book(seeded, "2027-03-01T18:00", "2027-03-01T19:00")
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-02T15:00", "2027-03-02T18:01")
    assert exc.value.code == "archery_booking_too_long"
    # Exactly three hours is allowed.
    book(seeded, "2027-03-02T15:00", "2027-03-02T18:00")


def test_invoice_deposit_and_report(seeded: sqlite3.Connection) -> None:
    make_range(seeded)
    booking = book(seeded, "2027-03-01T16:30", "2027-03-01T18:00")
    assert booking["bow_cents"] == 600
    assert booking["arm_guard_cents"] == 200
    assert booking["face_cents"] == 300
    archery.transition_booking(seeded, ACTOR, 1, "completed")
    invoice = archery.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    # 1.5h bills 2 started hours at 3000, 3 bows at 600,
    # 4 arm guards at 200, 2 target faces at 300.
    assert invoice["total_cents"] == 6000 + 1800 + 800 + 600
    with pytest.raises(MoorwiseError) as exc:
        archery.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    assert exc.value.code == "archery_booking_already_invoiced"
    archery.settle_deposit(seeded, ACTOR, 1, "forfeited")
    report = archery.archery_report(seeded)
    assert report["ranges"] == 1
    assert report["ranges_by_kind"] == {"indoor": 0, "outdoor": 1, "field": 0}
    assert report["floodlit_ranges"] == 0
    assert report["lanes"] == 6
    assert report["target_faces"] == 12
    assert report["bow_sets"] == 8
    assert report["arm_guard_sets"] == 8
    assert report["archers"] == 4
    assert report["lanes_used"] == 2
    assert report["bows_used"] == 3
    assert report["arm_guards_used"] == 4
    assert report["faces_used"] == 2
    assert report["bookings_by_discipline"] == {
        "recurve": 1,
        "compound": 0,
        "barebow": 0,
        "longbow": 0,
    }
    assert report["bookings_by_purpose"] == {"practice": 1, "coaching": 0, "competition": 0}
    assert report["bookings_by_level"] == {
        "beginner": 0,
        "intermediate": 1,
        "advanced": 0,
        "all-levels": 0,
    }
    assert report["deposits_forfeited_cents"] == 5000


def test_cancelled_deposit_rules(seeded: sqlite3.Connection) -> None:
    make_range(seeded)
    book(seeded, "2027-03-01T17:00", "2027-03-01T18:00")
    archery.transition_booking(seeded, ACTOR, 1, "cancelled")
    with pytest.raises(MoorwiseError) as exc:
        archery.settle_deposit(seeded, ACTOR, 1, "forfeited")
    assert exc.value.code == "archery_deposit_forfeit_needs_completed"
    archery.settle_deposit(seeded, ACTOR, 1, "returned")
    with pytest.raises(MoorwiseError) as exc:
        archery.settle_deposit(seeded, ACTOR, 1, "returned")
    assert exc.value.code == "archery_deposit_already_settled"
    # The cancelled window is free again; a hire-free booking
    # invoices as a single hourly line.
    book(
        seeded,
        "2027-03-01T17:00",
        "2027-03-01T18:00",
        bows_used=0,
        arm_guards_used=0,
        faces_used=0,
    )
    archery.transition_booking(seeded, ACTOR, 2, "completed")
    invoice = archery.invoice_booking(seeded, ACTOR, booking_id=2, due_date="2027-03-15")
    assert invoice["total_cents"] == 3000
    assert len(invoice["lines"]) == 1  # type: ignore[arg-type]


def test_range_status_guard(seeded: sqlite3.Connection) -> None:
    make_range(seeded)
    book(seeded, "2999-03-01T17:00", "2999-03-01T18:00")
    with pytest.raises(MoorwiseError) as exc:
        archery.set_range_status(seeded, ACTOR, 1, "maintenance")
    assert exc.value.code == "archery_range_has_future_bookings"
    archery.transition_booking(seeded, ACTOR, 1, "cancelled")
    assert archery.set_range_status(seeded, ACTOR, 1, "maintenance")["status"] == "maintenance"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2999-03-02T17:00", "2999-03-02T18:00")
    assert exc.value.code == "archery_range_not_available"
