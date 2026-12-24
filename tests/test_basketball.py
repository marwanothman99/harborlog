import sqlite3

import pytest

from harborlog import basketball
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def make_court(
    conn: sqlite3.Connection,
    code: str = "BB1",
    kind: str = "indoor",
    court_size: str = "full",
    surface: str = "maple",
    capacity: int = 20,
    length_cm: int = 2800,
    ceiling_cm: int = 900,
    hoops: int = 2,
    spectator_seats: int = 200,
    floodlit: bool = False,
    scoreboard: bool = True,
    shot_clock: bool = True,
    balls_available: int = 12,
    bib_sets: int = 20,
    shoe_pairs: int = 20,
) -> dict[str, object]:
    return basketball.create_court(
        conn,
        ACTOR,
        code=code,
        name="Harbour basketball court",
        kind=kind,
        court_size=court_size,
        surface=surface,
        capacity=capacity,
        length_cm=length_cm,
        ceiling_cm=ceiling_cm,
        hoops=hoops,
        spectator_seats=spectator_seats,
        floodlit=floodlit,
        scoreboard=scoreboard,
        shot_clock=shot_clock,
        balls_available=balls_available,
        bib_sets=bib_sets,
        shoe_pairs=shoe_pairs,
        hourly_cents=3000,
        deposit_cents=5000,
        ball_cents=250,
        bib_cents=150,
        shoe_cents=300,
    )


def book(
    conn: sqlite3.Connection,
    starts: str,
    ends: str,
    players: int = 12,
    court_id: int = 1,
    format: str = "5v5",
    purpose: str = "match",
    level: str = "intermediate",
    coach: str = "",
    referee: str = "",
    youngest_age: int = 0,
    ball_size: str = "men",
    periods: int = 4,
    period_minutes: int = 10,
    hoops_used: int = 2,
    wind_knots: int = 0,
    balls_used: int = 2,
    bibs_used: int = 10,
    shoes_used: int = 6,
) -> dict[str, object]:
    return basketball.book_court(
        conn,
        ACTOR,
        court_id=court_id,
        customer_id=1,
        starts_at=starts,
        ends_at=ends,
        players=players,
        format=format,
        purpose=purpose,
        level=level,
        coach=coach,
        referee=referee,
        youngest_age=youngest_age,
        ball_size=ball_size,
        periods=periods,
        period_minutes=period_minutes,
        hoops_used=hoops_used,
        wind_knots=wind_knots,
        balls_used=balls_used,
        bibs_used=bibs_used,
        shoes_used=shoes_used,
    )


def test_court_crud_and_duplicate_code(seeded: sqlite3.Connection) -> None:
    court = make_court(seeded)
    assert court["court_size"] == "full"
    assert court["hoops"] == 2
    assert court["shot_clock"] == 1
    assert basketball.get_court(seeded, 1)["code"] == "BB1"
    make_court(
        seeded,
        code="BB2",
        kind="outdoor",
        court_size="half",
        surface="asphalt",
        capacity=12,
        length_cm=1400,
        ceiling_cm=0,
        hoops=1,
        spectator_seats=0,
        floodlit=True,
        scoreboard=False,
        shot_clock=False,
        bib_sets=12,
        shoe_pairs=12,
    )
    assert [c["code"] for c in basketball.list_courts(seeded, kind="outdoor")] == ["BB2"]
    with pytest.raises(MoorwiseError) as exc:
        make_court(seeded)
    assert exc.value.code == "duplicate_basketball_code"


def test_court_validation(seeded: sqlite3.Connection) -> None:
    for kwargs, code in [
        ({"kind": "covered"}, "invalid_choice"),
        ({"court_size": "quarter"}, "invalid_choice"),
        ({"surface": "grass"}, "invalid_choice"),
        # Maple is a hall floor; asphalt is laid outdoors.
        (
            {"kind": "outdoor", "ceiling_cm": 0},
            "basketball_maple_floor_needs_indoor",
        ),
        ({"surface": "asphalt"}, "basketball_hard_surface_needs_outdoor"),
        ({"surface": "concrete"}, "basketball_hard_surface_needs_outdoor"),
        # Capacity and length are held to the size built.
        ({"capacity": 9}, "invalid_basketball_capacity"),
        ({"capacity": 31}, "invalid_basketball_capacity"),
        ({"capacity": True}, "invalid_basketball_capacity"),
        (
            {"court_size": "half", "capacity": 21, "length_cm": 1400, "hoops": 1},
            "invalid_basketball_capacity",
        ),
        ({"length_cm": 2399}, "invalid_basketball_length_cm"),
        ({"length_cm": 3001}, "invalid_basketball_length_cm"),
        (
            {"court_size": "half", "capacity": 12, "length_cm": 1601, "hoops": 1},
            "invalid_basketball_length_cm",
        ),
        ({"hoops": 1}, "invalid_basketball_hoops"),
        ({"hoops": True}, "invalid_basketball_hoops"),
        (
            {"court_size": "half", "capacity": 12, "length_cm": 1400, "hoops": 2},
            "invalid_basketball_hoops",
        ),
        # A jump shot needs headroom indoors; outdoors no ceiling.
        ({"ceiling_cm": 699}, "invalid_basketball_ceiling_cm"),
        ({"ceiling_cm": 1501}, "invalid_basketball_ceiling_cm"),
        ({"ceiling_cm": True}, "invalid_basketball_ceiling_cm"),
        (
            {"kind": "outdoor", "surface": "synthetic"},
            "invalid_basketball_ceiling_cm",
        ),
        ({"spectator_seats": 501}, "invalid_basketball_spectator_seats"),
        ({"floodlit": 1}, "invalid_basketball_floodlit"),
        ({"floodlit": True}, "basketball_indoor_not_floodlit"),
        ({"scoreboard": 1}, "invalid_basketball_scoreboard"),
        ({"shot_clock": 1}, "invalid_basketball_shot_clock"),
        (
            {"scoreboard": False, "shot_clock": True},
            "basketball_shot_clock_needs_scoreboard",
        ),
        ({"balls_available": 25}, "invalid_basketball_balls_available"),
        ({"bib_sets": 21}, "invalid_basketball_bib_sets"),
        ({"shoe_pairs": True}, "invalid_basketball_shoe_pairs"),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            make_court(seeded, **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code
    # Boundaries are allowed: smallest half court, no seats.
    court = make_court(
        seeded,
        kind="outdoor",
        court_size="half",
        surface="concrete",
        capacity=6,
        length_cm=1200,
        ceiling_cm=0,
        hoops=1,
        spectator_seats=0,
        scoreboard=False,
        shot_clock=False,
        bib_sets=6,
        shoe_pairs=6,
    )
    assert court["capacity"] == 6


def test_booking_gates(seeded: sqlite3.Connection) -> None:
    make_court(seeded)
    for kwargs, code in [
        ({"format": "4v4"}, "invalid_choice"),
        ({"purpose": "league"}, "invalid_choice"),
        ({"level": "pro"}, "invalid_choice"),
        ({"ball_size": "mini"}, "invalid_choice"),
        ({"coach": "x" * 121}, "invalid_basketball_coach"),
        ({"referee": "x" * 121}, "invalid_basketball_referee"),
        (
            {"format": "shootaround", "players": 4, "hoops_used": 1},
            "basketball_shootaround_not_competitive",
        ),
        (
            {
                "format": "shootaround",
                "players": 4,
                "hoops_used": 1,
                "purpose": "tournament",
                "referee": "Rae Referee",
            },
            "basketball_shootaround_not_competitive",
        ),
        ({"purpose": "coaching"}, "basketball_coaching_needs_coach"),
        ({"purpose": "tournament"}, "basketball_tournament_needs_referee"),
        ({"level": "advanced"}, "basketball_advanced_needs_coach"),
        ({"players": 9}, "invalid_basketball_players"),
        ({"players": 31}, "invalid_basketball_players"),
        ({"players": True}, "invalid_basketball_players"),
        (
            {"format": "3x3", "players": 5, "hoops_used": 1},
            "invalid_basketball_players",
        ),
        ({"youngest_age": 121}, "invalid_basketball_youngest_age"),
        ({"youngest_age": 4, "ball_size": "youth"}, "basketball_player_too_young"),
        (
            {"youngest_age": 10, "purpose": "practice"},
            "basketball_junior_needs_youth_ball",
        ),
        (
            {"youngest_age": 10, "ball_size": "youth"},
            "basketball_junior_needs_coach",
        ),
        ({"youngest_age": 13}, "basketball_youth_not_men_ball"),
        ({"periods": 0}, "invalid_basketball_periods"),
        ({"periods": 5}, "invalid_basketball_periods"),
        ({"periods": 3}, "invalid_basketball_periods"),
        ({"period_minutes": 7}, "invalid_basketball_period_minutes"),
        ({"period_minutes": 9}, "invalid_basketball_period_minutes"),
        ({"period_minutes": 13}, "invalid_basketball_period_minutes"),
        ({"hoops_used": 0}, "invalid_basketball_hoops_used"),
        ({"hoops_used": 3}, "invalid_basketball_hoops_used"),
        ({"hoops_used": 1}, "invalid_basketball_hoops_used"),
        (
            {"format": "3x3", "players": 6, "hoops_used": 2},
            "invalid_basketball_hoops_used",
        ),
        ({"wind_knots": 61}, "invalid_basketball_wind_knots"),
        ({"balls_used": 0}, "invalid_basketball_balls_used"),
        ({"balls_used": 13}, "invalid_basketball_balls_used"),
        ({"bibs_used": 13}, "invalid_basketball_bibs_used"),
        ({"shoes_used": 13}, "invalid_basketball_shoes_used"),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            book(seeded, "2027-03-01T17:00", "2027-03-01T18:30", **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code
    assert basketball.list_bookings(seeded) == []
    # The window must hold the game clock plus breaks: a 4x10
    # match needs an hour, a tournament seventy minutes.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T17:59")
    assert exc.value.code == "basketball_window_too_short"
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T17:00",
            "2027-03-01T18:09",
            purpose="tournament",
            referee="Rae Referee",
        )
    assert exc.value.code == "basketball_window_too_short"
    assert basketball.list_bookings(seeded) == []


def test_court_booking_gates(seeded: sqlite3.Connection) -> None:
    make_court(seeded)
    make_court(
        seeded,
        code="BB2",
        kind="outdoor",
        court_size="half",
        surface="asphalt",
        capacity=12,
        length_cm=1400,
        ceiling_cm=0,
        hoops=1,
        floodlit=True,
        scoreboard=False,
        shot_clock=False,
        bib_sets=12,
        shoe_pairs=12,
    )
    make_court(seeded, code="BB3", scoreboard=False, shot_clock=False)
    make_court(seeded, code="BB4", shot_clock=False)
    make_court(
        seeded,
        code="BB5",
        kind="outdoor",
        surface="concrete",
        ceiling_cm=0,
        scoreboard=False,
        shot_clock=False,
    )
    make_court(seeded, code="BB6", balls_available=1, bib_sets=1, shoe_pairs=1)
    make_court(seeded, code="BB7", capacity=10, bib_sets=10, shoe_pairs=10)
    # 5v5 needs the full court; a shootaround cannot use a
    # second hoop the half court does not carry.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:30", court_id=2, players=10)
    assert exc.value.code == "basketball_5v5_needs_full_court"
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T17:00",
            "2027-03-01T18:00",
            court_id=2,
            players=4,
            format="shootaround",
            purpose="practice",
            bibs_used=0,
            shoes_used=0,
        )
    assert exc.value.code == "basketball_hoops_exceed_court"
    # A match needs a scoreboard, a tournament a shot clock.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:30", court_id=3)
    assert exc.value.code == "basketball_match_needs_scoreboard"
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T17:00",
            "2027-03-01T18:30",
            court_id=4,
            purpose="tournament",
            referee="Rae Referee",
        )
    assert exc.value.code == "basketball_tournament_needs_shot_clock"
    # Indoors there is no wind to declare; outdoors play stops
    # past the wind limit and at dusk on an unlit court.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:30", wind_knots=3)
    assert exc.value.code == "basketball_indoor_wind"
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T17:00",
            "2027-03-01T18:00",
            court_id=5,
            players=4,
            format="shootaround",
            purpose="practice",
            wind_knots=21,
            bibs_used=0,
            shoes_used=0,
        )
    assert exc.value.code == "basketball_wind_too_strong"
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T18:30",
            "2027-03-01T19:30",
            court_id=5,
            players=4,
            format="shootaround",
            purpose="practice",
            bibs_used=0,
            shoes_used=0,
        )
    assert exc.value.code == "basketball_court_not_floodlit"
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T23:30",
            "2027-03-02T00:30",
            court_id=5,
            players=4,
            format="shootaround",
            purpose="practice",
            bibs_used=0,
            shoes_used=0,
        )
    assert exc.value.code == "basketball_court_not_floodlit"
    # Inventory and capacity gates refuse whole.
    for kwargs, code in [
        ({"balls_used": 2}, "basketball_balls_exceed_court"),
        ({"balls_used": 1, "bibs_used": 2}, "basketball_bibs_exceed_court"),
        (
            {"balls_used": 1, "bibs_used": 1, "shoes_used": 2},
            "basketball_shoes_exceed_court",
        ),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            book(
                seeded,
                "2027-03-01T17:00",
                "2027-03-01T18:30",
                court_id=6,
                **kwargs,  # type: ignore[arg-type]
            )
        assert exc.value.code == code
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:30", court_id=7)
    assert exc.value.code == "guests_exceed_capacity"
    assert basketball.list_bookings(seeded) == []
    # 3x3 on the floodlit half court at exactly the wind limit,
    # juniors coached with a youth ball.
    booking = book(
        seeded,
        "2027-03-01T20:00",
        "2027-03-01T21:00",
        court_id=2,
        players=6,
        format="3x3",
        purpose="coaching",
        coach="Sam Coach",
        youngest_age=10,
        ball_size="youth",
        periods=2,
        period_minutes=8,
        hoops_used=1,
        wind_knots=20,
        bibs_used=6,
        shoes_used=6,
    )
    assert booking["guests"] == 6
    # An unlit court booked to exactly closing time is allowed.
    book(
        seeded,
        "2027-03-01T18:00",
        "2027-03-01T19:00",
        court_id=5,
        players=4,
        format="shootaround",
        purpose="practice",
        youngest_age=13,
        ball_size="women",
        bibs_used=0,
        shoes_used=0,
    )
    # A tournament in exactly seventy minutes, advanced coached.
    book(
        seeded,
        "2027-03-01T17:00",
        "2027-03-01T18:10",
        purpose="tournament",
        level="advanced",
        coach="Sam Coach",
        referee="Rae Referee",
        youngest_age=14,
    )
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:30", "2027-03-01T18:30")
    assert exc.value.code == "basketball_court_occupied"
    # Adjacent window does not clash; exactly an hour holds a match.
    book(seeded, "2027-03-01T18:10", "2027-03-01T19:10")
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-02T17:00", "2027-03-02T21:01")
    assert exc.value.code == "basketball_booking_too_long"
    # Exactly four hours is allowed.
    book(seeded, "2027-03-02T17:00", "2027-03-02T21:00", period_minutes=12)


def test_invoice_deposit_and_report(seeded: sqlite3.Connection) -> None:
    make_court(seeded)
    booking = book(seeded, "2027-03-01T17:00", "2027-03-01T18:30")
    assert booking["ball_cents"] == 250
    assert booking["bib_cents"] == 150
    assert booking["shoe_cents"] == 300
    basketball.transition_booking(seeded, ACTOR, 1, "completed")
    invoice = basketball.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    # 1.5h bills 2 started hours at 3000, 2 balls at 250,
    # 10 bibs at 150, 6 shoe pairs at 300.
    assert invoice["total_cents"] == 6000 + 500 + 1500 + 1800
    with pytest.raises(MoorwiseError) as exc:
        basketball.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    assert exc.value.code == "basketball_booking_already_invoiced"
    basketball.settle_deposit(seeded, ACTOR, 1, "forfeited")
    report = basketball.basketball_report(seeded)
    assert report["courts"] == 1
    assert report["courts_by_kind"] == {"indoor": 1, "outdoor": 0}
    assert report["courts_by_court_size"] == {"full": 1, "half": 0}
    assert report["courts_by_surface"] == {
        "maple": 1,
        "synthetic": 0,
        "asphalt": 0,
        "concrete": 0,
    }
    assert report["floodlit_courts"] == 0
    assert report["scoreboard_courts"] == 1
    assert report["shot_clock_courts"] == 1
    assert report["hoops"] == 2
    assert report["spectator_seats"] == 200
    assert report["balls_available"] == 12
    assert report["bib_sets"] == 20
    assert report["shoe_pairs"] == 20
    assert report["players"] == 12
    assert report["balls_used"] == 2
    assert report["bibs_used"] == 10
    assert report["shoes_used"] == 6
    assert report["bookings_by_format"] == {"3x3": 0, "5v5": 1, "shootaround": 0}
    assert report["bookings_by_purpose"] == {
        "match": 1,
        "practice": 0,
        "coaching": 0,
        "tournament": 0,
    }
    assert report["bookings_by_level"] == {
        "beginner": 0,
        "intermediate": 1,
        "advanced": 0,
        "all-levels": 0,
    }
    assert report["bookings_by_ball_size"] == {"youth": 0, "women": 0, "men": 1}
    assert report["deposits_forfeited_cents"] == 5000


def test_cancelled_deposit_rules(seeded: sqlite3.Connection) -> None:
    make_court(seeded)
    book(seeded, "2027-03-01T17:00", "2027-03-01T18:00")
    basketball.transition_booking(seeded, ACTOR, 1, "cancelled")
    with pytest.raises(MoorwiseError) as exc:
        basketball.settle_deposit(seeded, ACTOR, 1, "forfeited")
    assert exc.value.code == "basketball_deposit_forfeit_needs_completed"
    basketball.settle_deposit(seeded, ACTOR, 1, "returned")
    with pytest.raises(MoorwiseError) as exc:
        basketball.settle_deposit(seeded, ACTOR, 1, "returned")
    assert exc.value.code == "basketball_deposit_already_settled"
    # The cancelled window is free again; a hire-free shootaround
    # invoices as the hour plus its one ball.
    booking = basketball.book_court(
        seeded,
        ACTOR,
        court_id=1,
        customer_id=1,
        starts_at="2027-03-01T17:00",
        ends_at="2027-03-01T18:00",
        players=2,
        format="shootaround",
        purpose="practice",
        hoops_used=1,
        balls_used=1,
        bibs_used=0,
        shoes_used=0,
    )
    assert booking["id"] == 2
    basketball.transition_booking(seeded, ACTOR, 2, "completed")
    invoice = basketball.invoice_booking(seeded, ACTOR, booking_id=2, due_date="2027-03-15")
    assert invoice["total_cents"] == 3000 + 250


def test_court_status_guard(seeded: sqlite3.Connection) -> None:
    make_court(seeded)
    book(seeded, "2999-03-01T17:00", "2999-03-01T18:00")
    with pytest.raises(MoorwiseError) as exc:
        basketball.set_court_status(seeded, ACTOR, 1, "maintenance")
    assert exc.value.code == "basketball_court_has_future_bookings"
    basketball.transition_booking(seeded, ACTOR, 1, "cancelled")
    assert basketball.set_court_status(seeded, ACTOR, 1, "maintenance")["status"] == "maintenance"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2999-03-02T17:00", "2999-03-02T18:00")
    assert exc.value.code == "basketball_court_not_available"
