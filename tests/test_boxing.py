import sqlite3

import pytest

from harborlog import boxing
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def make_ring(
    conn: sqlite3.Connection,
    code: str = "RING1",
    kind: str = "competition",
    capacity: int = 12,
    size_cm: int = 550,
    ropes: int = 4,
    glove_pairs: int = 10,
    headgear_sets: int = 10,
) -> dict[str, object]:
    return boxing.create_ring(
        conn,
        ACTOR,
        code=code,
        name="Harbour boxing ring",
        kind=kind,
        capacity=capacity,
        size_cm=size_cm,
        ropes=ropes,
        glove_pairs=glove_pairs,
        headgear_sets=headgear_sets,
        hourly_cents=3500,
        deposit_cents=5000,
        glove_cents=400,
        headgear_cents=300,
    )


def book(
    conn: sqlite3.Connection,
    starts: str,
    ends: str,
    boxers: int = 6,
    ring_id: int = 1,
    format: str = "sparring",
    level: str = "all-levels",
    coach: str = "Sam",
    youngest_age: int = 21,
    rounds: int = 6,
    gloves_used: int = 6,
    headgear_used: int = 6,
) -> dict[str, object]:
    return boxing.book_ring(
        conn,
        ACTOR,
        ring_id=ring_id,
        customer_id=1,
        starts_at=starts,
        ends_at=ends,
        boxers=boxers,
        format=format,
        level=level,
        coach=coach,
        youngest_age=youngest_age,
        rounds=rounds,
        gloves_used=gloves_used,
        headgear_used=headgear_used,
    )


def test_ring_crud_and_duplicate_code(seeded: sqlite3.Connection) -> None:
    ring = make_ring(seeded)
    assert ring["kind"] == "competition"
    assert ring["size_cm"] == 550
    assert ring["ropes"] == 4
    assert boxing.get_ring(seeded, 1)["code"] == "RING1"
    make_ring(seeded, code="RING2", kind="fitness", size_cm=350, ropes=3)
    assert [r["code"] for r in boxing.list_rings(seeded, kind="fitness")] == ["RING2"]
    with pytest.raises(MoorwiseError) as exc:
        make_ring(seeded)
    assert exc.value.code == "duplicate_boxing_code"


def test_ring_validation(seeded: sqlite3.Connection) -> None:
    for kwargs, code in [
        ({"kind": "olympic"}, "invalid_choice"),
        ({"capacity": 0}, "not_positive"),
        # A competition canvas is 500..610 cm; 499 is training size.
        ({"size_cm": 499}, "invalid_boxing_size_cm"),
        ({"size_cm": 611}, "invalid_boxing_size_cm"),
        ({"size_cm": True}, "invalid_boxing_size_cm"),
        ({"ropes": 2}, "invalid_boxing_ropes"),
        ({"ropes": 5}, "invalid_boxing_ropes"),
        ({"ropes": 3}, "boxing_competition_ring_needs_four_ropes"),
        ({"glove_pairs": 13}, "invalid_boxing_glove_pairs"),
        ({"headgear_sets": True}, "invalid_boxing_headgear_sets"),
        # A fitness canvas is small; 400 cm is training size.
        ({"kind": "fitness", "size_cm": 400, "ropes": 3}, "invalid_boxing_size_cm"),
        ({"kind": "training", "size_cm": 500}, "invalid_boxing_size_cm"),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            make_ring(seeded, **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code
    # Boundaries are allowed: smallest competition canvas.
    ring = make_ring(seeded, size_cm=500)
    assert ring["size_cm"] == 500
    # A training ring may carry three ropes.
    ring = make_ring(seeded, code="RING2", kind="training", size_cm=450, ropes=3)
    assert ring["ropes"] == 3


def test_booking_gates(seeded: sqlite3.Connection) -> None:
    make_ring(seeded)
    make_ring(seeded, code="RING2", kind="training", size_cm=450, ropes=3)
    make_ring(seeded, code="RING3", kind="fitness", size_cm=350, ropes=3)
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T17:00",
            "2027-03-01T18:00",
            boxers=13,
            gloves_used=13,
            headgear_used=13,
        )
    assert exc.value.code == "guests_exceed_capacity"
    # Under-eights are refused whole, nothing written.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:00", youngest_age=7)
    assert exc.value.code == "boxing_youngest_too_young"
    assert boxing.list_bookings(seeded) == []
    # Under-twelves do not spar, even though they may box technically.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:00", youngest_age=11)
    assert exc.value.code == "boxing_contact_youngest_too_young"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:00", youngest_age=121)
    assert exc.value.code == "invalid_boxing_youngest_age"
    # Contact work names its coach and kits every boxer.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:00", coach="")
    assert exc.value.code == "boxing_contact_needs_coach"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:00", headgear_used=5)
    assert exc.value.code == "boxing_contact_needs_gloves_and_headgear"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:00", coach="x" * 121)
    assert exc.value.code == "invalid_boxing_coach"
    # A bout is two boxers, not beginners, in a competition ring.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:00", format="bout")
    assert exc.value.code == "boxing_bout_needs_two_boxers"
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T17:00",
            "2027-03-01T18:00",
            format="bout",
            level="beginner",
            boxers=2,
            gloves_used=2,
            headgear_used=2,
        )
    assert exc.value.code == "boxing_beginner_bout"
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T17:00",
            "2027-03-01T18:00",
            ring_id=2,
            format="bout",
            boxers=2,
            gloves_used=2,
            headgear_used=2,
        )
    assert exc.value.code == "boxing_bout_needs_competition_ring"
    # Sparring does not happen in a fitness ring.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:00", ring_id=3)
    assert exc.value.code == "boxing_sparring_not_in_fitness_ring"
    # Fitness work is non-contact: no headgear.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:00", format="fitness", coach="")
    assert exc.value.code == "boxing_fitness_uses_no_headgear"
    # Rounds must fit the window: 12 rounds need 47 minutes.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T17:46", rounds=12)
    assert exc.value.code == "boxing_rounds_exceed_window"
    for kwargs, code in [
        ({"rounds": 0}, "invalid_boxing_rounds"),
        ({"rounds": 13}, "invalid_boxing_rounds"),
        ({"gloves_used": 7}, "invalid_boxing_gloves_used"),
        ({"headgear_used": 7}, "invalid_boxing_headgear_used"),
        (
            {"boxers": 11, "gloves_used": 11, "headgear_used": 11},
            "boxing_gloves_exceed_ring",
        ),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            book(seeded, "2027-03-01T17:00", "2027-03-01T18:00", **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code
    # Headgear inventory binds on its own when gloves are plentiful.
    make_ring(seeded, code="RING4", glove_pairs=12, headgear_sets=4)
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:00", ring_id=4)
    assert exc.value.code == "boxing_headgear_exceed_ring"
    # Exactly 47 minutes takes twelve rounds; youngest sparring age
    # is exactly twelve.
    booking = book(seeded, "2027-03-01T17:00", "2027-03-01T17:47", rounds=12, youngest_age=12)
    assert booking["rounds"] == 12
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:30", "2027-03-01T18:30")
    assert exc.value.code == "boxing_ring_occupied"
    # Adjacent window does not clash.
    book(seeded, "2027-03-01T17:47", "2027-03-01T18:47")
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-02T17:00", "2027-03-02T20:01")
    assert exc.value.code == "boxing_booking_too_long"
    # Exactly three hours is allowed.
    book(seeded, "2027-03-02T17:00", "2027-03-02T20:00")


def test_invoice_deposit_and_report(seeded: sqlite3.Connection) -> None:
    make_ring(seeded)
    booking = book(seeded, "2027-03-01T17:00", "2027-03-01T18:30")
    assert booking["glove_cents"] == 400
    assert booking["headgear_cents"] == 300
    boxing.transition_booking(seeded, ACTOR, 1, "completed")
    invoice = boxing.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    # 1.5h bills 2 started hours at 3500, 6 glove pairs at 400,
    # 6 headgear sets at 300.
    assert invoice["total_cents"] == 7000 + 2400 + 1800
    with pytest.raises(MoorwiseError) as exc:
        boxing.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    assert exc.value.code == "boxing_booking_already_invoiced"
    boxing.settle_deposit(seeded, ACTOR, 1, "forfeited")
    report = boxing.boxing_report(seeded)
    assert report["rings"] == 1
    assert report["rings_by_kind"] == {"competition": 1, "training": 0, "fitness": 0}
    assert report["glove_pairs"] == 10
    assert report["headgear_sets"] == 10
    assert report["boxers"] == 6
    assert report["rounds"] == 6
    assert report["gloves_used"] == 6
    assert report["headgear_used"] == 6
    assert report["bookings_by_format"] == {
        "sparring": 1,
        "bout": 0,
        "technical": 0,
        "fitness": 0,
    }
    assert report["deposits_forfeited_cents"] == 5000


def test_cancelled_deposit_rules(seeded: sqlite3.Connection) -> None:
    make_ring(seeded)
    book(seeded, "2027-03-01T17:00", "2027-03-01T18:00")
    boxing.transition_booking(seeded, ACTOR, 1, "cancelled")
    with pytest.raises(MoorwiseError) as exc:
        boxing.settle_deposit(seeded, ACTOR, 1, "forfeited")
    assert exc.value.code == "boxing_deposit_forfeit_needs_completed"
    boxing.settle_deposit(seeded, ACTOR, 1, "returned")
    with pytest.raises(MoorwiseError) as exc:
        boxing.settle_deposit(seeded, ACTOR, 1, "returned")
    assert exc.value.code == "boxing_deposit_already_settled"
    # The cancelled window is free again; technical work with no
    # hire invoices as a single hourly line, and an eight-year-old
    # may box technically.
    book(
        seeded,
        "2027-03-01T17:00",
        "2027-03-01T18:00",
        format="technical",
        coach="",
        youngest_age=8,
        gloves_used=0,
        headgear_used=0,
    )
    boxing.transition_booking(seeded, ACTOR, 2, "completed")
    invoice = boxing.invoice_booking(seeded, ACTOR, booking_id=2, due_date="2027-03-15")
    assert invoice["total_cents"] == 3500


def test_ring_status_guard(seeded: sqlite3.Connection) -> None:
    make_ring(seeded)
    book(seeded, "2999-03-01T17:00", "2999-03-01T18:00")
    with pytest.raises(MoorwiseError) as exc:
        boxing.set_ring_status(seeded, ACTOR, 1, "maintenance")
    assert exc.value.code == "boxing_ring_has_future_bookings"
    boxing.transition_booking(seeded, ACTOR, 1, "cancelled")
    assert boxing.set_ring_status(seeded, ACTOR, 1, "maintenance")["status"] == "maintenance"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2999-03-02T17:00", "2999-03-02T18:00")
    assert exc.value.code == "boxing_ring_not_available"
