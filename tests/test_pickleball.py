import sqlite3

import pytest

from harborlog import pickleball
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def make_court(
    conn: sqlite3.Connection,
    code: str = "PB1",
    kind: str = "indoor",
    surface: str = "synthetic",
    ceiling_cm: int = 700,
    spectator_seats: int = 60,
    floodlit: bool = False,
    net_type: str = "permanent",
    paddle_sets: int = 4,
    shoe_pairs: int = 4,
    balls_available: int = 12,
) -> dict[str, object]:
    return pickleball.create_court(
        conn,
        ACTOR,
        code=code,
        name="Harbour pickleball court",
        kind=kind,
        surface=surface,
        ceiling_cm=ceiling_cm,
        spectator_seats=spectator_seats,
        floodlit=floodlit,
        net_type=net_type,
        paddle_sets=paddle_sets,
        shoe_pairs=shoe_pairs,
        balls_available=balls_available,
        hourly_cents=2000,
        deposit_cents=3000,
        paddle_cents=400,
        ball_cents=150,
        shoe_cents=300,
    )


def book(
    conn: sqlite3.Connection,
    starts: str,
    ends: str,
    players: int = 4,
    court_id: int = 1,
    format: str = "mixed-doubles",
    purpose: str = "match",
    scoring: str = "rally-11",
    best_of: int = 3,
    level: str = "all-levels",
    coach: str = "",
    referee: str = "",
    youngest_age: int = 0,
    ball_type: str = "indoor",
    wind_knots: int = 0,
    paddles_used: int = 2,
    balls_used: int = 3,
    shoes_used: int = 2,
) -> dict[str, object]:
    return pickleball.book_court(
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
        level=level,
        coach=coach,
        referee=referee,
        youngest_age=youngest_age,
        ball_type=ball_type,
        wind_knots=wind_knots,
        paddles_used=paddles_used,
        balls_used=balls_used,
        shoes_used=shoes_used,
    )


def test_court_crud_and_duplicate_code(seeded: sqlite3.Connection) -> None:
    court = make_court(seeded)
    assert court["kind"] == "indoor"
    assert court["ceiling_cm"] == 700
    assert court["net_type"] == "permanent"
    assert pickleball.get_court(seeded, 1)["code"] == "PB1"
    make_court(
        seeded,
        code="PB2",
        kind="outdoor",
        surface="concrete",
        ceiling_cm=0,
        spectator_seats=0,
        floodlit=True,
        net_type="portable",
    )
    assert [c["code"] for c in pickleball.list_courts(seeded, kind="outdoor")] == ["PB2"]
    with pytest.raises(MoorwiseError) as exc:
        make_court(seeded)
    assert exc.value.code == "duplicate_pickleball_code"


def test_court_validation(seeded: sqlite3.Connection) -> None:
    for kwargs, code in [
        ({"kind": "covered"}, "invalid_choice"),
        ({"surface": "grass"}, "invalid_choice"),
        ({"net_type": "string"}, "invalid_choice"),
        # Concrete is an outdoor slab, synthetic a hall mat.
        ({"surface": "concrete"}, "pickleball_concrete_needs_outdoor"),
        (
            {"kind": "outdoor", "ceiling_cm": 0},
            "pickleball_synthetic_needs_indoor",
        ),
        # A lob needs headroom indoors.
        ({"ceiling_cm": 499}, "invalid_pickleball_ceiling_cm"),
        ({"ceiling_cm": 1201}, "invalid_pickleball_ceiling_cm"),
        ({"ceiling_cm": True}, "invalid_pickleball_ceiling_cm"),
        # Outdoors there is no ceiling to record.
        (
            {"kind": "outdoor", "surface": "acrylic"},
            "invalid_pickleball_ceiling_cm",
        ),
        ({"spectator_seats": 201}, "invalid_pickleball_spectator_seats"),
        ({"floodlit": 1}, "invalid_pickleball_floodlit"),
        ({"floodlit": True}, "pickleball_floodlights_need_outdoor"),
        ({"paddle_sets": 5}, "invalid_pickleball_paddle_sets"),
        ({"shoe_pairs": True}, "invalid_pickleball_shoe_pairs"),
        ({"balls_available": 25}, "invalid_pickleball_balls_available"),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            make_court(seeded, **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code
    # Boundaries are allowed: lowest ceiling, no seats.
    court = make_court(seeded, ceiling_cm=500, spectator_seats=0)
    assert court["ceiling_cm"] == 500


def test_booking_gates(seeded: sqlite3.Connection) -> None:
    make_court(seeded)
    make_court(
        seeded,
        code="PB2",
        kind="outdoor",
        surface="concrete",
        ceiling_cm=0,
        spectator_seats=0,
        floodlit=False,
        net_type="portable",
    )
    # Singles is exactly two players, doubles exactly four.
    for kwargs, code in [
        ({"players": 3}, "invalid_pickleball_players"),
        ({"players": 2}, "invalid_pickleball_players"),
        ({"players": True}, "invalid_pickleball_players"),
        ({"format": "singles", "players": 4}, "invalid_pickleball_players"),
        ({"format": "triples"}, "invalid_choice"),
        ({"purpose": "league"}, "invalid_choice"),
        ({"scoring": "rally-7"}, "invalid_choice"),
        ({"level": "pro"}, "invalid_choice"),
        ({"ball_type": "foam"}, "invalid_choice"),
        ({"best_of": 2}, "invalid_pickleball_best_of"),
        ({"best_of": 7}, "invalid_pickleball_best_of"),
        ({"best_of": 1}, "pickleball_single_game_scoring"),
        ({"scoring": "rally-15"}, "pickleball_series_scoring"),
        ({"purpose": "coaching"}, "pickleball_coaching_needs_coach"),
        ({"level": "advanced"}, "pickleball_advanced_needs_instructor"),
        ({"purpose": "tournament"}, "pickleball_tournament_needs_referee"),
        (
            {"purpose": "tournament", "referee": "Rae Ref", "level": "beginner"},
            "pickleball_beginner_tournament",
        ),
        ({"coach": "x" * 121}, "invalid_pickleball_coach"),
        ({"referee": "x" * 121}, "invalid_pickleball_referee"),
        ({"youngest_age": 5}, "pickleball_too_young"),
        ({"youngest_age": 10}, "pickleball_junior_needs_coach"),
        ({"youngest_age": 121}, "invalid_pickleball_youngest_age"),
        ({"wind_knots": 61}, "invalid_pickleball_wind_knots"),
        ({"balls_used": 0}, "invalid_pickleball_balls_used"),
        ({"paddles_used": 5}, "invalid_pickleball_paddles_used"),
        ({"shoes_used": 5}, "invalid_pickleball_shoes_used"),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            book(seeded, "2027-03-01T17:00", "2027-03-01T18:00", **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code
    assert pickleball.list_bookings(seeded) == []
    # Indoor balls stay indoors, outdoor balls outdoors.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:00", ball_type="outdoor")
    assert exc.value.code == "pickleball_ball_type_mismatch"
    # Indoors there is no wind to declare.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:00", wind_knots=3)
    assert exc.value.code == "pickleball_indoor_wind"
    # Past the wind limit the light ball will not fly true.
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T17:00",
            "2027-03-01T18:00",
            court_id=2,
            ball_type="outdoor",
            wind_knots=16,
        )
    assert exc.value.code == "pickleball_wind_too_strong"
    # An unlit outdoor court closes at 19:00.
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T18:30",
            "2027-03-01T19:30",
            court_id=2,
            ball_type="outdoor",
        )
    assert exc.value.code == "pickleball_court_not_floodlit"
    assert pickleball.list_bookings(seeded) == []
    # A best-of-five is not squeezed into under ninety minutes.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:00", best_of=5)
    assert exc.value.code == "pickleball_best_of_five_too_short"
    # Inventory gates: paddles, shoes, balls.
    make_court(seeded, code="PB3", paddle_sets=1, shoe_pairs=1, balls_available=1)
    for kwargs, code in [
        ({"paddles_used": 2}, "pickleball_paddles_exceed_court"),
        ({"paddles_used": 1, "shoes_used": 2}, "pickleball_shoes_exceed_court"),
        (
            {"paddles_used": 1, "shoes_used": 1, "balls_used": 2},
            "pickleball_balls_exceed_court",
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
    # Outdoor at exactly the wind limit, ending at dusk, a
    # junior coached and a tournament refereed.
    booking = book(
        seeded,
        "2027-03-01T18:00",
        "2027-03-01T19:00",
        court_id=2,
        purpose="tournament",
        referee="Rae Ref",
        coach="Sam Coach",
        youngest_age=10,
        ball_type="outdoor",
        wind_knots=15,
    )
    assert booking["guests"] == 4
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T18:30",
            "2027-03-01T19:00",
            court_id=2,
            ball_type="outdoor",
        )
    assert exc.value.code == "pickleball_court_occupied"
    # Adjacent window does not clash; a single game to 15.
    book(
        seeded,
        "2027-03-01T17:00",
        "2027-03-01T18:00",
        court_id=2,
        ball_type="outdoor",
        scoring="rally-15",
        best_of=1,
    )
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-02T17:00", "2027-03-02T20:01")
    assert exc.value.code == "pickleball_booking_too_long"
    # Exactly three hours and exactly ninety minutes are allowed.
    book(seeded, "2027-03-02T17:00", "2027-03-02T20:00", best_of=5)
    book(seeded, "2027-03-03T17:00", "2027-03-03T18:30", best_of=5)


def test_invoice_deposit_and_report(seeded: sqlite3.Connection) -> None:
    make_court(seeded)
    booking = book(seeded, "2027-03-01T17:00", "2027-03-01T18:30", shoes_used=4)
    assert booking["paddle_cents"] == 400
    assert booking["ball_cents"] == 150
    assert booking["shoe_cents"] == 300
    pickleball.transition_booking(seeded, ACTOR, 1, "completed")
    invoice = pickleball.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    # 1.5h bills 2 started hours at 2000, 2 paddles at 400,
    # 3 balls at 150, 4 shoe pairs at 300.
    assert invoice["total_cents"] == 4000 + 800 + 450 + 1200
    with pytest.raises(MoorwiseError) as exc:
        pickleball.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    assert exc.value.code == "pickleball_booking_already_invoiced"
    pickleball.settle_deposit(seeded, ACTOR, 1, "forfeited")
    report = pickleball.pickleball_report(seeded)
    assert report["courts"] == 1
    assert report["courts_by_kind"] == {"indoor": 1, "outdoor": 0}
    assert report["courts_by_surface"] == {
        "synthetic": 1,
        "acrylic": 0,
        "concrete": 0,
    }
    assert report["courts_by_net_type"] == {"portable": 0, "permanent": 1}
    assert report["floodlit_courts"] == 0
    assert report["spectator_seats"] == 60
    assert report["paddle_sets"] == 4
    assert report["shoe_pairs"] == 4
    assert report["balls_available"] == 12
    assert report["players"] == 4
    assert report["paddles_used"] == 2
    assert report["balls_used"] == 3
    assert report["shoes_used"] == 4
    assert report["bookings_by_format"] == {
        "singles": 0,
        "doubles": 0,
        "mixed-doubles": 1,
    }
    assert report["bookings_by_purpose"] == {
        "match": 1,
        "practice": 0,
        "coaching": 0,
        "tournament": 0,
    }
    assert report["bookings_by_scoring"] == {
        "rally-11": 1,
        "rally-15": 0,
        "rally-21": 0,
    }
    assert report["bookings_by_level"] == {
        "beginner": 0,
        "intermediate": 0,
        "advanced": 0,
        "all-levels": 1,
    }
    assert report["bookings_by_ball_type"] == {"indoor": 1, "outdoor": 0}
    assert report["deposits_forfeited_cents"] == 3000


def test_cancelled_deposit_rules(seeded: sqlite3.Connection) -> None:
    make_court(seeded)
    book(seeded, "2027-03-01T17:00", "2027-03-01T18:00")
    pickleball.transition_booking(seeded, ACTOR, 1, "cancelled")
    with pytest.raises(MoorwiseError) as exc:
        pickleball.settle_deposit(seeded, ACTOR, 1, "forfeited")
    assert exc.value.code == "pickleball_deposit_forfeit_needs_completed"
    pickleball.settle_deposit(seeded, ACTOR, 1, "returned")
    with pytest.raises(MoorwiseError) as exc:
        pickleball.settle_deposit(seeded, ACTOR, 1, "returned")
    assert exc.value.code == "pickleball_deposit_already_settled"
    # The cancelled window is free again; no hire beyond one
    # ball invoices as the hour plus that ball.
    booking = pickleball.book_court(
        seeded,
        ACTOR,
        court_id=1,
        customer_id=1,
        starts_at="2027-03-01T17:00",
        ends_at="2027-03-01T18:00",
        players=2,
        format="singles",
        paddles_used=0,
        balls_used=1,
        shoes_used=0,
    )
    assert booking["id"] == 2
    pickleball.transition_booking(seeded, ACTOR, 2, "completed")
    invoice = pickleball.invoice_booking(seeded, ACTOR, booking_id=2, due_date="2027-03-15")
    assert invoice["total_cents"] == 2000 + 150


def test_court_status_guard(seeded: sqlite3.Connection) -> None:
    make_court(seeded)
    book(seeded, "2999-03-01T17:00", "2999-03-01T18:00")
    with pytest.raises(MoorwiseError) as exc:
        pickleball.set_court_status(seeded, ACTOR, 1, "maintenance")
    assert exc.value.code == "pickleball_court_has_future_bookings"
    pickleball.transition_booking(seeded, ACTOR, 1, "cancelled")
    assert pickleball.set_court_status(seeded, ACTOR, 1, "maintenance")["status"] == "maintenance"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2999-03-02T17:00", "2999-03-02T18:00")
    assert exc.value.code == "pickleball_court_not_available"
