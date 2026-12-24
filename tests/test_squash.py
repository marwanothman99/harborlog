import sqlite3

import pytest

from harborlog import squash
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def make_court(
    conn: sqlite3.Connection,
    code: str = "SQ1",
    kind: str = "doubles",
    width_cm: int = 762,
    back_wall: str = "glass",
    floor: str = "maple",
    spectator_seats: int = 40,
    air_conditioned: bool = True,
    racket_sets: int = 4,
    eyewear_sets: int = 4,
    balls_available: int = 6,
) -> dict[str, object]:
    return squash.create_court(
        conn,
        ACTOR,
        code=code,
        name="Harbour squash court",
        kind=kind,
        width_cm=width_cm,
        back_wall=back_wall,
        floor=floor,
        spectator_seats=spectator_seats,
        air_conditioned=air_conditioned,
        racket_sets=racket_sets,
        eyewear_sets=eyewear_sets,
        balls_available=balls_available,
        hourly_cents=3000,
        deposit_cents=5000,
        racket_cents=400,
        ball_cents=250,
        eyewear_cents=200,
    )


def book(
    conn: sqlite3.Connection,
    starts: str,
    ends: str,
    players: int = 4,
    court_id: int = 1,
    format: str = "doubles",
    purpose: str = "match",
    scoring: str = "par-11",
    best_of: int = 5,
    coach: str = "",
    youngest_age: int = 21,
    rackets_used: int = 2,
    balls_used: int = 2,
    eyewear_used: int = 0,
) -> dict[str, object]:
    return squash.book_court(
        conn,
        ACTOR,
        court_id=court_id,
        customer_id=1,
        starts_at=starts,
        ends_at=ends,
        players=players,
        format=format,
        purpose=purpose,
        scoring=scoring,
        best_of=best_of,
        coach=coach,
        youngest_age=youngest_age,
        rackets_used=rackets_used,
        balls_used=balls_used,
        eyewear_used=eyewear_used,
    )


def test_court_crud_and_duplicate_code(seeded: sqlite3.Connection) -> None:
    court = make_court(seeded)
    assert court["kind"] == "doubles"
    assert court["width_cm"] == 762
    assert court["air_conditioned"] == 1
    assert squash.get_court(seeded, 1)["code"] == "SQ1"
    make_court(
        seeded, code="SQ2", kind="singles", width_cm=640, back_wall="plaster", spectator_seats=0
    )
    assert [c["code"] for c in squash.list_courts(seeded, kind="singles")] == ["SQ2"]
    with pytest.raises(MoorwiseError) as exc:
        make_court(seeded)
    assert exc.value.code == "duplicate_squash_code"


def test_court_validation(seeded: sqlite3.Connection) -> None:
    for kwargs, code in [
        ({"kind": "triples"}, "invalid_choice"),
        ({"back_wall": "brick"}, "invalid_choice"),
        ({"floor": "clay"}, "invalid_choice"),
        # A doubles court is wide: 640 cm is singles width.
        ({"width_cm": 640}, "invalid_squash_width_cm"),
        ({"width_cm": 851}, "invalid_squash_width_cm"),
        ({"width_cm": True}, "invalid_squash_width_cm"),
        ({"spectator_seats": 101}, "invalid_squash_spectator_seats"),
        # A glass back wall is built for spectators.
        ({"spectator_seats": 0}, "squash_glass_court_needs_seats"),
        ({"air_conditioned": 1}, "invalid_squash_air_conditioned"),
        ({"racket_sets": 5}, "invalid_squash_racket_sets"),
        ({"eyewear_sets": True}, "invalid_squash_eyewear_sets"),
        ({"balls_available": 13}, "invalid_squash_balls_available"),
        # A singles court is narrow, never doubles width.
        (
            {"kind": "singles", "width_cm": 762},
            "invalid_squash_width_cm",
        ),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            make_court(seeded, **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code
    # Boundaries are allowed: narrowest doubles court, one seat.
    court = make_court(seeded, width_cm=760, spectator_seats=1)
    assert court["width_cm"] == 760


def test_booking_gates(seeded: sqlite3.Connection) -> None:
    make_court(seeded)
    make_court(
        seeded, code="SQ2", kind="singles", width_cm=640, back_wall="plaster", spectator_seats=0
    )
    # Doubles is exactly four players, singles exactly two.
    for kwargs, code in [
        ({"players": 3}, "invalid_squash_players"),
        ({"players": 2}, "invalid_squash_players"),
        ({"players": True}, "invalid_squash_players"),
        ({"format": "singles", "players": 4}, "invalid_squash_players"),
        ({"format": "triples"}, "invalid_choice"),
        ({"purpose": "tournament"}, "invalid_choice"),
        ({"scoring": "par-15"}, "invalid_choice"),
        ({"best_of": 4}, "invalid_squash_best_of"),
        ({"best_of": 7}, "invalid_squash_best_of"),
        ({"purpose": "coaching"}, "squash_coaching_needs_coach"),
        ({"coach": "x" * 121}, "invalid_squash_coach"),
        ({"youngest_age": 121}, "invalid_squash_youngest_age"),
        ({"balls_used": 0}, "invalid_squash_balls_used"),
        ({"rackets_used": 5}, "invalid_squash_rackets_used"),
        ({"eyewear_used": 5}, "invalid_squash_eyewear_used"),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            book(seeded, "2027-03-01T17:00", "2027-03-01T18:00", **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code
    assert squash.list_bookings(seeded) == []
    # A junior on court puts every player in protective eyewear.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:00", youngest_age=16, eyewear_used=3)
    assert exc.value.code == "squash_junior_needs_eyewear"
    assert squash.list_bookings(seeded) == []
    # A best-of-five is not squeezed into under an hour.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T17:45")
    assert exc.value.code == "squash_best_of_five_too_short"
    # Doubles needs the wide court.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:00", court_id=2)
    assert exc.value.code == "squash_doubles_needs_doubles_court"
    # Inventory gates: rackets, eyewear, balls.
    make_court(seeded, code="SQ3", racket_sets=1, eyewear_sets=1, balls_available=1)
    for kwargs, code in [
        ({"rackets_used": 2}, "squash_rackets_exceed_court"),
        ({"rackets_used": 1, "eyewear_used": 2}, "squash_eyewear_exceed_court"),
        (
            {"rackets_used": 1, "eyewear_used": 1, "balls_used": 2},
            "squash_balls_exceed_court",
        ),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            book(
                seeded,
                "2027-03-01T17:00",
                "2027-03-01T18:00",
                court_id=3,
                **kwargs,  # type: ignore[arg-type]
            )
        assert exc.value.code == code
    # Singles on the doubles court, junior in eyewear, coaching
    # named: exactly an hour carries a best-of-five.
    booking = book(
        seeded,
        "2027-03-01T17:00",
        "2027-03-01T18:00",
        players=2,
        format="singles",
        purpose="coaching",
        coach="Sam Coach",
        youngest_age=16,
        eyewear_used=2,
    )
    assert booking["guests"] == 2
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:30", "2027-03-01T18:30")
    assert exc.value.code == "squash_court_occupied"
    # Adjacent window does not clash; best-of-three fits 45 minutes.
    book(seeded, "2027-03-01T18:00", "2027-03-01T18:45", best_of=3)
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-02T17:00", "2027-03-02T19:01")
    assert exc.value.code == "squash_booking_too_long"
    # Exactly two hours is allowed.
    book(seeded, "2027-03-02T17:00", "2027-03-02T19:00")


def test_invoice_deposit_and_report(seeded: sqlite3.Connection) -> None:
    make_court(seeded)
    booking = book(seeded, "2027-03-01T17:00", "2027-03-01T18:30", eyewear_used=4)
    assert booking["racket_cents"] == 400
    assert booking["ball_cents"] == 250
    assert booking["eyewear_cents"] == 200
    squash.transition_booking(seeded, ACTOR, 1, "completed")
    invoice = squash.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    # 1.5h bills 2 started hours at 3000, 2 rackets at 400,
    # 2 balls at 250, 4 eyewear at 200.
    assert invoice["total_cents"] == 6000 + 800 + 500 + 800
    with pytest.raises(MoorwiseError) as exc:
        squash.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    assert exc.value.code == "squash_booking_already_invoiced"
    squash.settle_deposit(seeded, ACTOR, 1, "forfeited")
    report = squash.squash_report(seeded)
    assert report["courts"] == 1
    assert report["courts_by_kind"] == {"singles": 0, "doubles": 1}
    assert report["courts_by_back_wall"] == {"glass": 1, "plaster": 0}
    assert report["air_conditioned_courts"] == 1
    assert report["spectator_seats"] == 40
    assert report["racket_sets"] == 4
    assert report["eyewear_sets"] == 4
    assert report["balls_available"] == 6
    assert report["players"] == 4
    assert report["rackets_used"] == 2
    assert report["balls_used"] == 2
    assert report["eyewear_used"] == 4
    assert report["bookings_by_format"] == {"singles": 0, "doubles": 1}
    assert report["bookings_by_purpose"] == {"match": 1, "practice": 0, "coaching": 0}
    assert report["bookings_by_scoring"] == {"par-11": 1, "english-9": 0}
    assert report["deposits_forfeited_cents"] == 5000


def test_cancelled_deposit_rules(seeded: sqlite3.Connection) -> None:
    make_court(seeded)
    book(seeded, "2027-03-01T17:00", "2027-03-01T18:00")
    squash.transition_booking(seeded, ACTOR, 1, "cancelled")
    with pytest.raises(MoorwiseError) as exc:
        squash.settle_deposit(seeded, ACTOR, 1, "forfeited")
    assert exc.value.code == "squash_deposit_forfeit_needs_completed"
    squash.settle_deposit(seeded, ACTOR, 1, "returned")
    with pytest.raises(MoorwiseError) as exc:
        squash.settle_deposit(seeded, ACTOR, 1, "returned")
    assert exc.value.code == "squash_deposit_already_settled"
    # The cancelled window is free again; no hire beyond one ball
    # at no charge invoices as a single hourly line. The ball is
    # still counted, so use a court that gives balls free via a
    # zero ball price snapshot from a second court instead.
    make_court(seeded, code="SQ2", kind="singles", width_cm=640)
    booking = squash.book_court(
        seeded,
        ACTOR,
        court_id=2,
        customer_id=1,
        starts_at="2027-03-01T17:00",
        ends_at="2027-03-01T18:00",
        players=2,
        format="singles",
        rackets_used=0,
        balls_used=1,
        eyewear_used=0,
    )
    assert booking["id"] == 2
    squash.transition_booking(seeded, ACTOR, 2, "completed")
    invoice = squash.invoice_booking(seeded, ACTOR, booking_id=2, due_date="2027-03-15")
    # One started hour plus the single ball.
    assert invoice["total_cents"] == 3000 + 250


def test_court_status_guard(seeded: sqlite3.Connection) -> None:
    make_court(seeded)
    book(seeded, "2999-03-01T17:00", "2999-03-01T18:00")
    with pytest.raises(MoorwiseError) as exc:
        squash.set_court_status(seeded, ACTOR, 1, "maintenance")
    assert exc.value.code == "squash_court_has_future_bookings"
    squash.transition_booking(seeded, ACTOR, 1, "cancelled")
    assert squash.set_court_status(seeded, ACTOR, 1, "maintenance")["status"] == "maintenance"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2999-03-02T17:00", "2999-03-02T18:00")
    assert exc.value.code == "squash_court_not_available"
