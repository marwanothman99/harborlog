import sqlite3

import pytest

from harborlog import arcade
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def make_room(
    conn: sqlite3.Connection,
    code: str = "ARC1",
    kind: str = "vr",
    capacity: int = 8,
    machines: int = 6,
    minimum_age: int = 12,
) -> dict[str, object]:
    return arcade.create_room(
        conn,
        ACTOR,
        code=code,
        name="Harbour arcade",
        kind=kind,
        capacity=capacity,
        machines=machines,
        minimum_age=minimum_age,
        hourly_cents=3000,
        deposit_cents=5000,
        token_pack_cents=600,
    )


def book(
    conn: sqlite3.Connection,
    starts: str,
    ends: str,
    players: int = 4,
    youngest_age: int = 14,
    room_id: int = 1,
    token_packs: int = 0,
) -> dict[str, object]:
    return arcade.book_room(
        conn,
        ACTOR,
        room_id=room_id,
        customer_id=1,
        starts_at=starts,
        ends_at=ends,
        players=players,
        youngest_age=youngest_age,
        token_packs=token_packs,
    )


def test_room_crud_and_duplicate_code(seeded: sqlite3.Connection) -> None:
    room = make_room(seeded)
    assert room["kind"] == "vr"
    assert room["machines"] == 6
    assert arcade.get_room(seeded, 1)["code"] == "ARC1"
    make_room(seeded, code="ARC2", kind="games", minimum_age=0)
    assert [r["code"] for r in arcade.list_rooms(seeded, kind="games")] == ["ARC2"]
    with pytest.raises(MoorwiseError) as exc:
        make_room(seeded)
    assert exc.value.code == "duplicate_arcade_code"


def test_room_validation(seeded: sqlite3.Connection) -> None:
    for kwargs, code in [
        ({"kind": "pinball"}, "invalid_choice"),
        ({"machines": 0}, "invalid_arcade_machines"),
        ({"machines": 201}, "invalid_arcade_machines"),
        ({"machines": True}, "invalid_arcade_machines"),
        ({"minimum_age": 22}, "invalid_arcade_minimum_age"),
        ({"capacity": 0}, "not_positive"),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            make_room(seeded, **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code


def test_booking_gates(seeded: sqlite3.Connection) -> None:
    make_room(seeded)
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T19:00", "2027-03-01T20:00", players=9)
    assert exc.value.code == "arcade_room_too_small"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T19:00", "2027-03-01T20:00", youngest_age=11)
    assert exc.value.code == "arcade_player_too_young"
    # Exactly at the minimum age and capacity is allowed.
    booking = book(seeded, "2027-03-01T19:00", "2027-03-01T20:00", players=8, youngest_age=12)
    assert booking["guests"] == 8
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T19:30", "2027-03-01T20:30")
    assert exc.value.code == "arcade_room_occupied"
    # Adjacent window does not clash.
    book(seeded, "2027-03-01T20:00", "2027-03-01T21:00")
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-02T19:00", "2027-03-02T23:01")
    assert exc.value.code == "arcade_booking_too_long"
    # Exactly four hours is allowed.
    book(seeded, "2027-03-02T19:00", "2027-03-02T23:00")
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-03T19:00", "2027-03-03T20:00", token_packs=101)
    assert exc.value.code == "invalid_arcade_token_packs"


def test_invoice_deposit_and_report(seeded: sqlite3.Connection) -> None:
    make_room(seeded)
    booking = book(seeded, "2027-03-01T19:00", "2027-03-01T20:30", token_packs=3)
    assert booking["token_pack_cents"] == 600
    arcade.transition_booking(seeded, ACTOR, 1, "completed")
    invoice = arcade.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    # 1.5h bills 2 started hours at 3000 plus 3 token packs at 600.
    assert invoice["total_cents"] == 7800
    with pytest.raises(MoorwiseError) as exc:
        arcade.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    assert exc.value.code == "arcade_booking_already_invoiced"
    arcade.settle_deposit(seeded, ACTOR, 1, "forfeited")
    report = arcade.arcade_report(seeded)
    assert report["rooms"] == 1
    assert report["rooms_by_kind"] == {"arcade": 0, "games": 0, "vr": 1}
    assert report["machines"] == 6
    assert report["players"] == 4
    assert report["token_packs_sold"] == 3
    assert report["deposits_forfeited_cents"] == 5000


def test_cancelled_deposit_rules(seeded: sqlite3.Connection) -> None:
    make_room(seeded)
    book(seeded, "2027-03-01T19:00", "2027-03-01T20:00")
    arcade.transition_booking(seeded, ACTOR, 1, "cancelled")
    with pytest.raises(MoorwiseError) as exc:
        arcade.settle_deposit(seeded, ACTOR, 1, "forfeited")
    assert exc.value.code == "arcade_deposit_forfeit_needs_completed"
    arcade.settle_deposit(seeded, ACTOR, 1, "returned")
    with pytest.raises(MoorwiseError) as exc:
        arcade.settle_deposit(seeded, ACTOR, 1, "returned")
    assert exc.value.code == "arcade_deposit_already_settled"
    # The cancelled window is free again.
    book(seeded, "2027-03-01T19:00", "2027-03-01T20:00")


def test_room_status_guard(seeded: sqlite3.Connection) -> None:
    make_room(seeded)
    book(seeded, "2999-03-01T19:00", "2999-03-01T20:00")
    with pytest.raises(MoorwiseError) as exc:
        arcade.set_room_status(seeded, ACTOR, 1, "maintenance")
    assert exc.value.code == "arcade_room_has_future_bookings"
    arcade.transition_booking(seeded, ACTOR, 1, "cancelled")
    assert arcade.set_room_status(seeded, ACTOR, 1, "maintenance")["status"] == "maintenance"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2999-03-02T19:00", "2999-03-02T20:00")
    assert exc.value.code == "arcade_room_not_available"
