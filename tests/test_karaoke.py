import sqlite3

import pytest

from harborlog import karaoke
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def make_room(
    conn: sqlite3.Connection,
    code: str = "KAR1",
    kind: str = "party",
    capacity: int = 10,
    microphones: int = 4,
    soundproof: bool = False,
) -> dict[str, object]:
    return karaoke.create_room(
        conn,
        ACTOR,
        code=code,
        name="Harbour karaoke",
        kind=kind,
        capacity=capacity,
        microphones=microphones,
        screens=2,
        songs=20000,
        soundproof=soundproof,
        hourly_cents=2500,
        deposit_cents=6000,
        refreshment_cents=900,
    )


def book(
    conn: sqlite3.Connection,
    starts: str,
    ends: str,
    singers: int = 6,
    room_id: int = 1,
    microphones_used: int = 2,
    song_requests: int = 0,
    refreshment_packs: int = 0,
) -> dict[str, object]:
    return karaoke.book_room(
        conn,
        ACTOR,
        room_id=room_id,
        customer_id=1,
        starts_at=starts,
        ends_at=ends,
        singers=singers,
        microphones_used=microphones_used,
        song_requests=song_requests,
        refreshment_packs=refreshment_packs,
    )


def test_room_crud_and_duplicate_code(seeded: sqlite3.Connection) -> None:
    room = make_room(seeded)
    assert room["kind"] == "party"
    assert room["microphones"] == 4
    assert karaoke.get_room(seeded, 1)["code"] == "KAR1"
    make_room(seeded, code="KAR2", kind="vip", soundproof=True)
    assert [r["code"] for r in karaoke.list_rooms(seeded, kind="vip")] == ["KAR2"]
    with pytest.raises(MoorwiseError) as exc:
        make_room(seeded)
    assert exc.value.code == "duplicate_karaoke_code"


def test_room_validation(seeded: sqlite3.Connection) -> None:
    for kwargs, code in [
        ({"kind": "booth"}, "invalid_choice"),
        ({"microphones": 0}, "invalid_karaoke_microphones"),
        ({"microphones": 13}, "invalid_karaoke_microphones"),
        ({"microphones": True}, "invalid_karaoke_microphones"),
        ({"capacity": 3, "microphones": 4}, "karaoke_microphones_exceed_capacity"),
        ({"capacity": 0}, "not_positive"),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            make_room(seeded, **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code
    with pytest.raises(MoorwiseError) as exc:
        karaoke.create_room(
            seeded,
            ACTOR,
            code="KAR9",
            name="Screens",
            kind="standard",
            capacity=6,
            microphones=2,
            screens=5,
            hourly_cents=1000,
            deposit_cents=1000,
        )
    assert exc.value.code == "invalid_karaoke_screens"
    with pytest.raises(MoorwiseError) as exc:
        make_room(seeded, code="KAR8", soundproof=1)  # type: ignore[arg-type]
    assert exc.value.code == "invalid_karaoke_soundproof"


def test_booking_gates(seeded: sqlite3.Connection) -> None:
    make_room(seeded)
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T19:00", "2027-03-01T20:00", singers=11)
    assert exc.value.code == "karaoke_room_too_small"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T19:00", "2027-03-01T20:00", singers=6, microphones_used=5)
    assert exc.value.code == "karaoke_not_enough_microphones"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T19:00", "2027-03-01T20:00", singers=2, microphones_used=3)
    assert exc.value.code == "karaoke_microphones_exceed_singers"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T19:00", "2027-03-01T20:00", refreshment_packs=7)
    assert exc.value.code == "karaoke_refreshments_exceed_singers"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T19:00", "2027-03-01T20:00", song_requests=101)
    assert exc.value.code == "invalid_karaoke_song_requests"
    # Exactly at capacity and microphone count is allowed.
    booking = book(seeded, "2027-03-01T19:00", "2027-03-01T20:00", singers=10, microphones_used=4)
    assert booking["guests"] == 10
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T19:30", "2027-03-01T20:30")
    assert exc.value.code == "karaoke_room_occupied"
    # Adjacent window does not clash.
    book(seeded, "2027-03-01T20:00", "2027-03-01T21:00")
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-02T18:00", "2027-03-02T23:01")
    assert exc.value.code == "karaoke_booking_too_long"
    # Exactly five hours ending at the curfew is allowed.
    book(seeded, "2027-03-02T18:00", "2027-03-02T23:00")


def test_curfew_needs_soundproofing(seeded: sqlite3.Connection) -> None:
    make_room(seeded)
    make_room(seeded, code="KAR2", kind="vip", soundproof=True)
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T21:00", "2027-03-01T23:01")
    assert exc.value.code == "karaoke_room_not_soundproof"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T22:00", "2027-03-02T00:30")
    assert exc.value.code == "karaoke_room_not_soundproof"
    # Nothing was written for the refused late bookings.
    assert karaoke.list_bookings(seeded) == []
    # Ending exactly at the curfew is allowed anywhere.
    book(seeded, "2027-03-01T21:00", "2027-03-01T23:00")
    # A soundproofed room may run across midnight.
    late = book(seeded, "2027-03-01T22:00", "2027-03-02T00:30", room_id=2)
    assert late["room_id"] == 2


def test_invoice_deposit_and_report(seeded: sqlite3.Connection) -> None:
    make_room(seeded)
    booking = book(
        seeded,
        "2027-03-01T19:00",
        "2027-03-01T20:30",
        song_requests=12,
        refreshment_packs=3,
    )
    assert booking["refreshment_cents"] == 900
    karaoke.transition_booking(seeded, ACTOR, 1, "completed")
    invoice = karaoke.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    # 1.5h bills 2 started hours at 2500 plus 3 refreshment packs at 900.
    assert invoice["total_cents"] == 7700
    with pytest.raises(MoorwiseError) as exc:
        karaoke.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    assert exc.value.code == "karaoke_booking_already_invoiced"
    karaoke.settle_deposit(seeded, ACTOR, 1, "forfeited")
    report = karaoke.karaoke_report(seeded)
    assert report["rooms"] == 1
    assert report["rooms_by_kind"] == {"standard": 0, "party": 1, "vip": 0}
    assert report["soundproof_rooms"] == 0
    assert report["microphones"] == 4
    assert report["singers"] == 6
    assert report["song_requests"] == 12
    assert report["refreshment_packs_sold"] == 3
    assert report["deposits_forfeited_cents"] == 6000


def test_cancelled_deposit_rules(seeded: sqlite3.Connection) -> None:
    make_room(seeded)
    book(seeded, "2027-03-01T19:00", "2027-03-01T20:00")
    karaoke.transition_booking(seeded, ACTOR, 1, "cancelled")
    with pytest.raises(MoorwiseError) as exc:
        karaoke.settle_deposit(seeded, ACTOR, 1, "forfeited")
    assert exc.value.code == "karaoke_deposit_forfeit_needs_completed"
    karaoke.settle_deposit(seeded, ACTOR, 1, "returned")
    with pytest.raises(MoorwiseError) as exc:
        karaoke.settle_deposit(seeded, ACTOR, 1, "returned")
    assert exc.value.code == "karaoke_deposit_already_settled"
    # The cancelled window is free again.
    book(seeded, "2027-03-01T19:00", "2027-03-01T20:00")


def test_room_status_guard(seeded: sqlite3.Connection) -> None:
    make_room(seeded)
    book(seeded, "2999-03-01T19:00", "2999-03-01T20:00")
    with pytest.raises(MoorwiseError) as exc:
        karaoke.set_room_status(seeded, ACTOR, 1, "maintenance")
    assert exc.value.code == "karaoke_room_has_future_bookings"
    karaoke.transition_booking(seeded, ACTOR, 1, "cancelled")
    assert karaoke.set_room_status(seeded, ACTOR, 1, "maintenance")["status"] == "maintenance"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2999-03-02T19:00", "2999-03-02T20:00")
    assert exc.value.code == "karaoke_room_not_available"
