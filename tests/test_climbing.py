import sqlite3

import pytest

from harborlog import climbing
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def make_wall(
    conn: sqlite3.Connection,
    code: str = "WALL1",
    kind: str = "mixed",
    capacity: int = 12,
    height_cm: int = 1200,
    routes: int = 24,
    auto_belays: int = 6,
    harness_sets: int = 10,
    shoe_pairs: int = 10,
) -> dict[str, object]:
    return climbing.create_wall(
        conn,
        ACTOR,
        code=code,
        name="Harbour climbing wall",
        kind=kind,
        capacity=capacity,
        height_cm=height_cm,
        routes=routes,
        auto_belays=auto_belays,
        harness_sets=harness_sets,
        shoe_pairs=shoe_pairs,
        hourly_cents=4000,
        deposit_cents=6000,
        harness_cents=500,
        shoe_cents=700,
    )


def book(
    conn: sqlite3.Connection,
    starts: str,
    ends: str,
    climbers: int = 6,
    wall_id: int = 1,
    discipline: str = "top-rope",
    level: str = "all-levels",
    instructor: str = "",
    youngest_age: int = 21,
    routes_used: int = 6,
    auto_belays_used: int = 4,
    harnesses_used: int = 6,
    shoes_used: int = 0,
) -> dict[str, object]:
    return climbing.book_wall(
        conn,
        ACTOR,
        wall_id=wall_id,
        customer_id=1,
        starts_at=starts,
        ends_at=ends,
        climbers=climbers,
        discipline=discipline,
        level=level,
        instructor=instructor,
        youngest_age=youngest_age,
        routes_used=routes_used,
        auto_belays_used=auto_belays_used,
        harnesses_used=harnesses_used,
        shoes_used=shoes_used,
    )


def test_wall_crud_and_duplicate_code(seeded: sqlite3.Connection) -> None:
    wall = make_wall(seeded)
    assert wall["kind"] == "mixed"
    assert wall["height_cm"] == 1200
    assert wall["auto_belays"] == 6
    assert climbing.get_wall(seeded, 1)["code"] == "WALL1"
    make_wall(seeded, code="WALL2", kind="boulder", height_cm=450, auto_belays=0)
    assert [w["code"] for w in climbing.list_walls(seeded, kind="boulder")] == ["WALL2"]
    with pytest.raises(MoorwiseError) as exc:
        make_wall(seeded)
    assert exc.value.code == "duplicate_climbing_code"


def test_wall_validation(seeded: sqlite3.Connection) -> None:
    for kwargs, code in [
        ({"kind": "speed"}, "invalid_choice"),
        ({"capacity": 0}, "not_positive"),
        # A mixed wall is a roped wall: 500 cm is boulder height.
        ({"height_cm": 500}, "invalid_climbing_height_cm"),
        ({"height_cm": 2001}, "invalid_climbing_height_cm"),
        ({"height_cm": True}, "invalid_climbing_height_cm"),
        ({"routes": 0}, "invalid_climbing_routes"),
        ({"routes": 101}, "invalid_climbing_routes"),
        # No more auto belays than routes to hang them on.
        ({"auto_belays": 25}, "invalid_climbing_auto_belays"),
        ({"auto_belays": 0}, "climbing_roped_wall_needs_auto_belays"),
        ({"harness_sets": 13}, "invalid_climbing_harness_sets"),
        ({"shoe_pairs": True}, "invalid_climbing_shoe_pairs"),
        # A boulder wall is low and carries no auto belays.
        (
            {"kind": "boulder", "height_cm": 600, "auto_belays": 0},
            "invalid_climbing_height_cm",
        ),
        (
            {"kind": "boulder", "height_cm": 450, "auto_belays": 1},
            "climbing_boulder_wall_has_auto_belays",
        ),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            make_wall(seeded, **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code
    # Boundaries are allowed: shortest roped wall, one route.
    wall = make_wall(seeded, height_cm=600, routes=1, auto_belays=1)
    assert wall["height_cm"] == 600


def test_booking_gates(seeded: sqlite3.Connection) -> None:
    make_wall(seeded)
    make_wall(seeded, code="WALL2", kind="boulder", height_cm=450, auto_belays=0)
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:00", climbers=13, harnesses_used=13)
    assert exc.value.code == "guests_exceed_capacity"
    # Under-fives are refused whole, nothing written.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:00", youngest_age=4)
    assert exc.value.code == "climbing_youngest_too_young"
    assert climbing.list_bookings(seeded) == []
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:00", youngest_age=121)
    assert exc.value.code == "invalid_climbing_youngest_age"
    # A boulder wall does not offer roped sessions.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:00", wall_id=2)
    assert exc.value.code == "climbing_discipline_not_on_wall"
    # Bouldering uses no ropes or harnesses.
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T17:00",
            "2027-03-01T18:00",
            discipline="boulder",
            auto_belays_used=1,
            harnesses_used=0,
        )
    assert exc.value.code == "climbing_boulder_uses_no_ropes"
    # A roped session harnesses every climber.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:00", harnesses_used=5)
    assert exc.value.code == "climbing_roped_needs_each_harness"
    # Beginner lead names its instructor.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:00", discipline="lead", level="beginner")
    assert exc.value.code == "climbing_beginner_lead_needs_instructor"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:00", instructor="x" * 121)
    assert exc.value.code == "invalid_climbing_instructor"
    # Inventory gates: routes, auto belays, harnesses, shoes.
    for kwargs, code in [
        ({"routes_used": 25}, "climbing_routes_exceed_wall"),
        ({"routes_used": 0}, "invalid_climbing_routes_used"),
        (
            {"auto_belays_used": 7, "climbers": 8, "harnesses_used": 8},
            "climbing_auto_belays_exceed_wall",
        ),
        ({"climbers": 11, "harnesses_used": 11}, "climbing_harnesses_exceed_wall"),
        ({"shoes_used": 7}, "invalid_climbing_shoes_used"),
        (
            {"climbers": 11, "harnesses_used": 10, "shoes_used": 11},
            "climbing_roped_needs_each_harness",
        ),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            book(seeded, "2027-03-01T17:00", "2027-03-01T18:00", **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code
    # Exactly at capacity is refused only by harness inventory, so
    # book the full wall bouldering with every shoe pair out.
    booking = book(
        seeded,
        "2027-03-01T17:00",
        "2027-03-01T18:00",
        climbers=12,
        discipline="boulder",
        youngest_age=5,
        routes_used=24,
        auto_belays_used=0,
        harnesses_used=0,
        shoes_used=10,
    )
    assert booking["guests"] == 12
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:30", "2027-03-01T18:30")
    assert exc.value.code == "climbing_wall_occupied"
    # Adjacent window does not clash.
    book(seeded, "2027-03-01T18:00", "2027-03-01T19:00")
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-02T17:00", "2027-03-02T20:01")
    assert exc.value.code == "climbing_booking_too_long"
    # Exactly three hours is allowed.
    book(seeded, "2027-03-02T17:00", "2027-03-02T20:00")


def test_invoice_deposit_and_report(seeded: sqlite3.Connection) -> None:
    make_wall(seeded)
    booking = book(seeded, "2027-03-01T17:00", "2027-03-01T18:30", shoes_used=4)
    assert booking["harness_cents"] == 500
    assert booking["shoe_cents"] == 700
    climbing.transition_booking(seeded, ACTOR, 1, "completed")
    invoice = climbing.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    # 1.5h bills 2 started hours at 4000, 6 harnesses at 500,
    # 4 shoe pairs at 700.
    assert invoice["total_cents"] == 8000 + 3000 + 2800
    with pytest.raises(MoorwiseError) as exc:
        climbing.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    assert exc.value.code == "climbing_booking_already_invoiced"
    climbing.settle_deposit(seeded, ACTOR, 1, "forfeited")
    report = climbing.climbing_report(seeded)
    assert report["walls"] == 1
    assert report["walls_by_kind"] == {
        "boulder": 0,
        "top-rope": 0,
        "lead": 0,
        "mixed": 1,
    }
    assert report["routes"] == 24
    assert report["auto_belays"] == 6
    assert report["harness_sets"] == 10
    assert report["shoe_pairs"] == 10
    assert report["climbers"] == 6
    assert report["routes_used"] == 6
    assert report["auto_belays_used"] == 4
    assert report["harnesses_used"] == 6
    assert report["shoes_used"] == 4
    assert report["bookings_by_discipline"] == {"boulder": 0, "top-rope": 1, "lead": 0}
    assert report["deposits_forfeited_cents"] == 6000


def test_cancelled_deposit_rules(seeded: sqlite3.Connection) -> None:
    make_wall(seeded)
    book(seeded, "2027-03-01T17:00", "2027-03-01T18:00")
    climbing.transition_booking(seeded, ACTOR, 1, "cancelled")
    with pytest.raises(MoorwiseError) as exc:
        climbing.settle_deposit(seeded, ACTOR, 1, "forfeited")
    assert exc.value.code == "climbing_deposit_forfeit_needs_completed"
    climbing.settle_deposit(seeded, ACTOR, 1, "returned")
    with pytest.raises(MoorwiseError) as exc:
        climbing.settle_deposit(seeded, ACTOR, 1, "returned")
    assert exc.value.code == "climbing_deposit_already_settled"
    # The cancelled window is free again; bouldering with no hire
    # invoices as a single hourly line.
    book(
        seeded,
        "2027-03-01T17:00",
        "2027-03-01T18:00",
        discipline="boulder",
        auto_belays_used=0,
        harnesses_used=0,
    )
    climbing.transition_booking(seeded, ACTOR, 2, "completed")
    invoice = climbing.invoice_booking(seeded, ACTOR, booking_id=2, due_date="2027-03-15")
    assert invoice["total_cents"] == 4000


def test_wall_status_guard(seeded: sqlite3.Connection) -> None:
    make_wall(seeded)
    book(seeded, "2999-03-01T17:00", "2999-03-01T18:00")
    with pytest.raises(MoorwiseError) as exc:
        climbing.set_wall_status(seeded, ACTOR, 1, "maintenance")
    assert exc.value.code == "climbing_wall_has_future_bookings"
    climbing.transition_booking(seeded, ACTOR, 1, "cancelled")
    assert climbing.set_wall_status(seeded, ACTOR, 1, "maintenance")["status"] == "maintenance"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2999-03-02T17:00", "2999-03-02T18:00")
    assert exc.value.code == "climbing_wall_not_available"
