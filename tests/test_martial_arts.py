import sqlite3

import pytest

from harborlog import martial_arts
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def make_studio(
    conn: sqlite3.Connection,
    code: str = "DOJO1",
    kind: str = "mixed",
    capacity: int = 16,
    mat_area_sqm: int = 120,
    heavy_bags: int = 6,
    glove_pairs: int = 12,
    shin_guard_sets: int = 12,
    allows_sparring: bool = True,
) -> dict[str, object]:
    return martial_arts.create_studio(
        conn,
        ACTOR,
        code=code,
        name="Harbour martial arts studio",
        kind=kind,
        capacity=capacity,
        mat_area_sqm=mat_area_sqm,
        heavy_bags=heavy_bags,
        glove_pairs=glove_pairs,
        shin_guard_sets=shin_guard_sets,
        allows_sparring=allows_sparring,
        hourly_cents=3500,
        deposit_cents=5000,
        glove_cents=400,
        shin_guard_cents=300,
    )


def book(
    conn: sqlite3.Connection,
    starts: str,
    ends: str,
    students: int = 8,
    studio_id: int = 1,
    discipline: str = "karate",
    level: str = "all-levels",
    instructor: str = "",
    youngest_age: int = 16,
    sparring: bool = False,
    bags_used: int = 0,
    gloves_used: int = 0,
    shin_guards_used: int = 0,
) -> dict[str, object]:
    return martial_arts.book_studio(
        conn,
        ACTOR,
        studio_id=studio_id,
        customer_id=1,
        starts_at=starts,
        ends_at=ends,
        students=students,
        discipline=discipline,
        level=level,
        instructor=instructor,
        youngest_age=youngest_age,
        sparring=sparring,
        bags_used=bags_used,
        gloves_used=gloves_used,
        shin_guards_used=shin_guards_used,
    )


def test_studio_crud_and_duplicate_code(seeded: sqlite3.Connection) -> None:
    studio = make_studio(seeded)
    assert studio["kind"] == "mixed"
    assert studio["mat_area_sqm"] == 120
    assert studio["allows_sparring"] == 1
    assert martial_arts.get_studio(seeded, 1)["code"] == "DOJO1"
    make_studio(
        seeded,
        code="DOJO2",
        kind="tatami",
        heavy_bags=0,
        allows_sparring=False,
    )
    assert [s["code"] for s in martial_arts.list_studios(seeded, kind="tatami")] == ["DOJO2"]
    with pytest.raises(MoorwiseError) as exc:
        make_studio(seeded)
    assert exc.value.code == "duplicate_martial_arts_code"


def test_studio_validation(seeded: sqlite3.Connection) -> None:
    for kwargs, code in [
        ({"kind": "gym"}, "invalid_choice"),
        ({"capacity": 0}, "not_positive"),
        ({"mat_area_sqm": 9}, "invalid_martial_arts_mat_area_sqm"),
        ({"mat_area_sqm": 501}, "invalid_martial_arts_mat_area_sqm"),
        ({"mat_area_sqm": True}, "invalid_martial_arts_mat_area_sqm"),
        # A mixed studio carries a real mat area and heavy bags.
        ({"mat_area_sqm": 29}, "martial_arts_studio_needs_mat_area"),
        ({"heavy_bags": 0}, "martial_arts_studio_needs_heavy_bags"),
        ({"heavy_bags": 17}, "invalid_martial_arts_heavy_bags"),
        ({"glove_pairs": 17}, "invalid_martial_arts_glove_pairs"),
        ({"shin_guard_sets": True}, "invalid_martial_arts_shin_guard_sets"),
        ({"allows_sparring": 1}, "invalid_martial_arts_allows_sparring"),
        # Sparring studios lend protection.
        ({"glove_pairs": 0}, "martial_arts_sparring_needs_protection"),
        ({"shin_guard_sets": 0}, "martial_arts_sparring_needs_protection"),
        # A cage is a sparring room.
        ({"kind": "cage", "allows_sparring": False}, "martial_arts_cage_allows_sparring"),
        # A ring needs bags even though its mat may be small.
        (
            {"kind": "ring", "mat_area_sqm": 20, "heavy_bags": 0},
            "martial_arts_studio_needs_heavy_bags",
        ),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            make_studio(seeded, **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code
    # Boundaries are allowed: smallest tatami mat, no sparring kit.
    studio = make_studio(
        seeded,
        kind="tatami",
        mat_area_sqm=30,
        heavy_bags=0,
        glove_pairs=0,
        shin_guard_sets=0,
        allows_sparring=False,
    )
    assert studio["mat_area_sqm"] == 30


def test_booking_gates(seeded: sqlite3.Connection) -> None:
    make_studio(seeded)
    make_studio(
        seeded,
        code="DOJO2",
        kind="tatami",
        mat_area_sqm=40,
        heavy_bags=0,
        allows_sparring=False,
    )
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:00", students=17)
    assert exc.value.code == "guests_exceed_capacity"
    # Under-fives are refused whole, nothing written.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:00", youngest_age=4)
    assert exc.value.code == "martial_arts_youngest_too_young"
    assert martial_arts.list_bookings(seeded) == []
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:00", youngest_age=121)
    assert exc.value.code == "invalid_martial_arts_youngest_age"
    # Boxing belongs in a ring or mixed studio, not on tatami.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:00", studio_id=2, discipline="boxing")
    assert exc.value.code == "martial_arts_discipline_not_in_studio"
    # Grappling needs four square metres of mat per student:
    # 11 students need 44, the tatami studio carries 40.
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T17:00",
            "2027-03-01T18:00",
            studio_id=2,
            discipline="judo",
            students=11,
        )
    assert exc.value.code == "martial_arts_mat_area_too_small"
    # Exactly ten grappling students fit the 40 square metres.
    book(
        seeded, "2027-03-01T17:00", "2027-03-01T18:00", studio_id=2, discipline="judo", students=10
    )
    # Sparring gates: beginners, unnamed, unprotected, too young.
    for kwargs, code in [
        (
            {"sparring": True, "level": "beginner", "instructor": "Sam"},
            "martial_arts_beginners_do_not_spar",
        ),
        ({"sparring": True}, "martial_arts_sparring_needs_instructor"),
        (
            {"sparring": True, "instructor": "Sam", "gloves_used": 8},
            "martial_arts_sparring_needs_protection",
        ),
        (
            {
                "sparring": True,
                "instructor": "Sam",
                "youngest_age": 11,
                "gloves_used": 8,
                "shin_guards_used": 8,
            },
            "martial_arts_sparring_youngest_too_young",
        ),
        ({"sparring": 1}, "invalid_martial_arts_sparring"),
        ({"level": "advanced"}, "martial_arts_advanced_needs_instructor"),
        ({"instructor": "x" * 121}, "invalid_martial_arts_instructor"),
        ({"bags_used": 7}, "martial_arts_bags_exceed_studio"),
        ({"gloves_used": 9}, "invalid_martial_arts_gloves_used"),
        (
            {"students": 13, "gloves_used": 13},
            "martial_arts_gloves_exceed_studio",
        ),
        (
            {"students": 13, "shin_guards_used": 13},
            "martial_arts_shin_guards_exceed_studio",
        ),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            book(seeded, "2027-03-02T17:00", "2027-03-02T18:00", **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code
    # Sparring only where the studio allows it.
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-02T17:00",
            "2027-03-02T18:00",
            studio_id=2,
            sparring=True,
            instructor="Sam",
            gloves_used=8,
            shin_guards_used=8,
        )
    assert exc.value.code == "martial_arts_sparring_not_allowed"
    # A full sparring session at exactly the minimum age.
    booking = book(
        seeded,
        "2027-03-01T17:00",
        "2027-03-01T18:00",
        discipline="muay-thai",
        instructor="Sam",
        youngest_age=12,
        sparring=True,
        bags_used=6,
        gloves_used=8,
        shin_guards_used=8,
    )
    assert booking["sparring"] == 1
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:30", "2027-03-01T18:30")
    assert exc.value.code == "martial_arts_studio_occupied"
    # Adjacent window does not clash.
    book(seeded, "2027-03-01T18:00", "2027-03-01T19:00")
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-03T17:00", "2027-03-03T20:01")
    assert exc.value.code == "martial_arts_booking_too_long"
    # Exactly three hours is allowed.
    book(seeded, "2027-03-03T17:00", "2027-03-03T20:00")


def test_invoice_deposit_and_report(seeded: sqlite3.Connection) -> None:
    make_studio(seeded)
    booking = book(
        seeded,
        "2027-03-01T17:00",
        "2027-03-01T18:30",
        discipline="muay-thai",
        instructor="Sam",
        sparring=True,
        bags_used=4,
        gloves_used=8,
        shin_guards_used=8,
    )
    assert booking["glove_cents"] == 400
    assert booking["shin_guard_cents"] == 300
    martial_arts.transition_booking(seeded, ACTOR, 1, "completed")
    invoice = martial_arts.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    # 1.5h bills 2 started hours at 3500, 8 glove pairs at 400,
    # 8 shin guard sets at 300.
    assert invoice["total_cents"] == 7000 + 3200 + 2400
    with pytest.raises(MoorwiseError) as exc:
        martial_arts.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    assert exc.value.code == "martial_arts_booking_already_invoiced"
    martial_arts.settle_deposit(seeded, ACTOR, 1, "forfeited")
    report = martial_arts.martial_arts_report(seeded)
    assert report["studios"] == 1
    assert report["studios_by_kind"] == {"tatami": 0, "ring": 0, "cage": 0, "mixed": 1}
    assert report["sparring_studios"] == 1
    assert report["mat_area_sqm"] == 120
    assert report["heavy_bags"] == 6
    assert report["glove_pairs"] == 12
    assert report["shin_guard_sets"] == 12
    assert report["students"] == 8
    assert report["sparring_sessions"] == 1
    assert report["bags_used"] == 4
    assert report["gloves_used"] == 8
    assert report["shin_guards_used"] == 8
    assert report["bookings_by_discipline"]["muay-thai"] == 1
    assert report["deposits_forfeited_cents"] == 5000


def test_cancelled_deposit_rules(seeded: sqlite3.Connection) -> None:
    make_studio(seeded)
    book(seeded, "2027-03-01T17:00", "2027-03-01T18:00")
    martial_arts.transition_booking(seeded, ACTOR, 1, "cancelled")
    with pytest.raises(MoorwiseError) as exc:
        martial_arts.settle_deposit(seeded, ACTOR, 1, "forfeited")
    assert exc.value.code == "martial_arts_deposit_forfeit_needs_completed"
    martial_arts.settle_deposit(seeded, ACTOR, 1, "returned")
    with pytest.raises(MoorwiseError) as exc:
        martial_arts.settle_deposit(seeded, ACTOR, 1, "returned")
    assert exc.value.code == "martial_arts_deposit_already_settled"
    # The cancelled window is free again; a plain class with no
    # hire invoices as a single hourly line.
    book(seeded, "2027-03-01T17:00", "2027-03-01T18:00")
    martial_arts.transition_booking(seeded, ACTOR, 2, "completed")
    invoice = martial_arts.invoice_booking(seeded, ACTOR, booking_id=2, due_date="2027-03-15")
    assert invoice["total_cents"] == 3500


def test_studio_status_guard(seeded: sqlite3.Connection) -> None:
    make_studio(seeded)
    book(seeded, "2999-03-01T17:00", "2999-03-01T18:00")
    with pytest.raises(MoorwiseError) as exc:
        martial_arts.set_studio_status(seeded, ACTOR, 1, "maintenance")
    assert exc.value.code == "martial_arts_studio_has_future_bookings"
    martial_arts.transition_booking(seeded, ACTOR, 1, "cancelled")
    assert (
        martial_arts.set_studio_status(seeded, ACTOR, 1, "maintenance")["status"] == "maintenance"
    )
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2999-03-02T17:00", "2999-03-02T18:00")
    assert exc.value.code == "martial_arts_studio_not_available"
