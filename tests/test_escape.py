import sqlite3

import pytest

from harborlog import escape
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def make_room(
    conn: sqlite3.Connection,
    code: str = "ESC1",
    kind: str = "mystery",
    capacity: int = 6,
    difficulty: int = 3,
    live_actor: bool = True,
) -> dict[str, object]:
    return escape.create_room(
        conn,
        ACTOR,
        code=code,
        name="Harbour escape",
        kind=kind,
        capacity=capacity,
        difficulty=difficulty,
        puzzles=24,
        duration_minutes=60,
        min_players=2,
        minimum_age=12,
        live_actor=live_actor,
        hourly_cents=6000,
        deposit_cents=8000,
        hint_cents=500,
        photo_cents=700,
        actor_cents=2500,
    )


def book(
    conn: sqlite3.Connection,
    starts: str,
    ends: str,
    players: int = 4,
    room_id: int = 1,
    youngest_age: int = 16,
    experience: str = "casual",
    hints_bought: int = 0,
    photo_packs: int = 0,
    actor_requested: bool = False,
) -> dict[str, object]:
    return escape.book_room(
        conn,
        ACTOR,
        room_id=room_id,
        customer_id=1,
        starts_at=starts,
        ends_at=ends,
        players=players,
        youngest_age=youngest_age,
        experience=experience,
        hints_bought=hints_bought,
        photo_packs=photo_packs,
        actor_requested=actor_requested,
    )


def test_room_crud_and_duplicate_code(seeded: sqlite3.Connection) -> None:
    room = make_room(seeded)
    assert room["kind"] == "mystery"
    assert room["difficulty"] == 3
    assert escape.get_room(seeded, 1)["code"] == "ESC1"
    make_room(seeded, code="ESC2", kind="horror", difficulty=5)
    assert [r["code"] for r in escape.list_rooms(seeded, kind="horror")] == ["ESC2"]
    with pytest.raises(MoorwiseError) as exc:
        make_room(seeded)
    assert exc.value.code == "duplicate_escape_code"


def test_room_validation(seeded: sqlite3.Connection) -> None:
    for kwargs, code in [
        ({"kind": "haunted"}, "invalid_choice"),
        ({"difficulty": 0}, "invalid_escape_difficulty"),
        ({"difficulty": 6}, "invalid_escape_difficulty"),
        ({"difficulty": True}, "invalid_escape_difficulty"),
        ({"capacity": 0}, "not_positive"),
        ({"live_actor": 1}, "invalid_escape_live_actor"),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            make_room(seeded, **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code
    with pytest.raises(MoorwiseError) as exc:
        escape.create_room(
            seeded,
            ACTOR,
            code="ESC9",
            name="Short",
            kind="family",
            capacity=6,
            difficulty=1,
            puzzles=10,
            duration_minutes=20,
            hourly_cents=1000,
            deposit_cents=1000,
        )
    assert exc.value.code == "invalid_escape_duration_minutes"
    with pytest.raises(MoorwiseError) as exc:
        escape.create_room(
            seeded,
            ACTOR,
            code="ESC8",
            name="Crowded",
            kind="family",
            capacity=3,
            difficulty=1,
            puzzles=10,
            min_players=4,
            hourly_cents=1000,
            deposit_cents=1000,
        )
    assert exc.value.code == "escape_min_players_exceed_capacity"


def test_booking_gates(seeded: sqlite3.Connection) -> None:
    make_room(seeded)
    make_room(seeded, code="ESC2", kind="horror", difficulty=5, live_actor=False)
    cases = [
        ({"players": 7}, "escape_room_too_small"),
        ({"players": 1}, "escape_party_too_small"),
        ({"youngest_age": 11}, "escape_player_too_young"),
        ({"photo_packs": 5}, "escape_photo_packs_exceed_players"),
        ({"hints_bought": 11}, "invalid_escape_hints_bought"),
        ({"experience": "pro"}, "invalid_choice"),
    ]
    for kwargs, code in cases:
        with pytest.raises(MoorwiseError) as exc:
            book(seeded, "2027-03-01T19:00", "2027-03-01T20:00", **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code
    # A window that is not exactly the room's session length is refused.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T19:00", "2027-03-01T19:45")
    assert exc.value.code == "escape_session_length_mismatch"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T19:00", "2027-03-01T20:30")
    assert exc.value.code == "escape_session_length_mismatch"
    # Difficulty 5 needs an experienced party; no live actor on offer.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T19:00", "2027-03-01T20:00", room_id=2)
    assert exc.value.code == "escape_room_too_hard"
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T19:00",
            "2027-03-01T20:00",
            room_id=2,
            experience="experienced",
            actor_requested=True,
        )
    assert exc.value.code == "escape_no_live_actor"
    assert escape.list_bookings(seeded) == []


def test_difficulty_four_refuses_first_time(seeded: sqlite3.Connection) -> None:
    make_room(seeded, difficulty=4)
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T19:00", "2027-03-01T20:00", experience="first-time")
    assert exc.value.code == "escape_room_too_hard"
    booking = book(seeded, "2027-03-01T19:00", "2027-03-01T20:00", experience="casual")
    assert booking["experience"] == "casual"


def test_overlap_and_adjacency(seeded: sqlite3.Connection) -> None:
    make_room(seeded)
    book(seeded, "2027-03-01T19:00", "2027-03-01T20:00")
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T19:30", "2027-03-01T20:30")
    assert exc.value.code == "escape_room_occupied"
    adjacent = book(seeded, "2027-03-01T20:00", "2027-03-01T21:00")
    assert adjacent["starts_at"] == "2027-03-01T20:00"


def test_invoice_once_exact_total_and_report(seeded: sqlite3.Connection) -> None:
    make_room(seeded)
    booking = book(
        seeded,
        "2027-03-01T19:00",
        "2027-03-01T20:00",
        hints_bought=2,
        photo_packs=3,
        actor_requested=True,
    )
    with pytest.raises(MoorwiseError) as exc:
        escape.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    assert exc.value.code == "escape_booking_not_completed"
    escape.transition_booking(seeded, ACTOR, int(booking["id"]), "completed")  # type: ignore[arg-type]
    invoice = escape.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    # 1h x 6000 + 2 hints x 500 + 3 photos x 700 + actor 2500 = 11600.
    assert invoice["total_cents"] == 11600
    assert len(invoice["lines"]) == 4  # type: ignore[arg-type]
    with pytest.raises(MoorwiseError) as exc:
        escape.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    assert exc.value.code == "escape_booking_already_invoiced"
    settled = escape.settle_deposit(seeded, ACTOR, int(booking["id"]), "forfeited")  # type: ignore[arg-type]
    assert settled["deposit_status"] == "forfeited"
    with pytest.raises(MoorwiseError) as exc:
        escape.settle_deposit(seeded, ACTOR, int(booking["id"]), "returned")  # type: ignore[arg-type]
    assert exc.value.code == "escape_deposit_already_settled"
    report = escape.escape_report(seeded)
    assert report["rooms"] == 1
    assert report["players"] == 4
    assert report["hint_packs_sold"] == 2
    assert report["photo_packs_sold"] == 3
    assert report["actor_sessions"] == 1
    assert report["bookings_by_experience"] == {
        "first-time": 0,
        "casual": 1,
        "experienced": 0,
    }


def test_cancelled_deposit_rules(seeded: sqlite3.Connection) -> None:
    make_room(seeded)
    booking = book(seeded, "2027-03-01T19:00", "2027-03-01T20:00")
    escape.transition_booking(seeded, ACTOR, int(booking["id"]), "cancelled")  # type: ignore[arg-type]
    with pytest.raises(MoorwiseError) as exc:
        escape.settle_deposit(seeded, ACTOR, int(booking["id"]), "forfeited")  # type: ignore[arg-type]
    assert exc.value.code == "escape_deposit_forfeit_needs_completed"
    settled = escape.settle_deposit(seeded, ACTOR, int(booking["id"]), "returned")  # type: ignore[arg-type]
    assert settled["deposit_status"] == "returned"
    # A booking with no extras invoices as a single hourly line.
    plain = book(seeded, "2027-03-01T20:00", "2027-03-01T21:00")
    escape.transition_booking(seeded, ACTOR, int(plain["id"]), "completed")  # type: ignore[arg-type]
    invoice = escape.invoice_booking(seeded, ACTOR, booking_id=2, due_date="2027-03-15")
    assert invoice["total_cents"] == 6000
    assert len(invoice["lines"]) == 1  # type: ignore[arg-type]


def test_room_status_guard(seeded: sqlite3.Connection) -> None:
    make_room(seeded)
    book(seeded, "2027-03-01T19:00", "2027-03-01T20:00")
    with pytest.raises(MoorwiseError) as exc:
        escape.set_room_status(seeded, ACTOR, 1, "maintenance")
    assert exc.value.code == "escape_room_has_future_bookings"
    make_room(seeded, code="ESC2", kind="family", difficulty=1)
    room = escape.set_room_status(seeded, ACTOR, 2, "closed")
    assert room["status"] == "closed"
