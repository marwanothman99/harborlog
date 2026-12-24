import sqlite3

import pytest

from harborlog import futsal
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def make_court(
    conn: sqlite3.Connection,
    code: str = "FS1",
    kind: str = "indoor",
    court_size: str = "international",
    surface: str = "wood",
    capacity: int = 20,
    length_cm: int = 4000,
    width_cm: int = 2200,
    ceiling_cm: int = 900,
    goals: int = 2,
    spectator_seats: int = 200,
    floodlit: bool = False,
    scoreboard: bool = True,
    foul_board: bool = True,
    balls_available: int = 12,
    bib_sets: int = 20,
    shoe_pairs: int = 20,
    glove_pairs: int = 8,
) -> dict[str, object]:
    return futsal.create_court(
        conn,
        ACTOR,
        code=code,
        name="Harbour futsal court",
        kind=kind,
        court_size=court_size,
        surface=surface,
        capacity=capacity,
        length_cm=length_cm,
        width_cm=width_cm,
        ceiling_cm=ceiling_cm,
        goals=goals,
        spectator_seats=spectator_seats,
        floodlit=floodlit,
        scoreboard=scoreboard,
        foul_board=foul_board,
        balls_available=balls_available,
        bib_sets=bib_sets,
        shoe_pairs=shoe_pairs,
        glove_pairs=glove_pairs,
        hourly_cents=3500,
        deposit_cents=6000,
        ball_cents=250,
        bib_cents=150,
        shoe_cents=300,
        glove_cents=400,
    )


def book(
    conn: sqlite3.Connection,
    starts: str,
    ends: str,
    players: int = 12,
    court_id: int = 1,
    format: str = "5v5",
    purpose: str = "match",
    division: str = "mixed",
    level: str = "intermediate",
    coach: str = "",
    referee: str = "Rae Referee",
    second_referee: str = "",
    youngest_age: int = 0,
    ball_size: str = "standard",
    halves: int = 2,
    half_minutes: int = 20,
    goals_used: int = 2,
    foul_limit: int = 5,
    extra_time_minutes: int = 0,
    wind_knots: int = 0,
    balls_used: int = 2,
    bibs_used: int = 10,
    shoes_used: int = 6,
    gloves_used: int = 2,
) -> dict[str, object]:
    return futsal.book_court(
        conn,
        ACTOR,
        court_id=court_id,
        customer_id=1,
        starts_at=starts,
        ends_at=ends,
        players=players,
        format=format,
        purpose=purpose,
        division=division,
        level=level,
        coach=coach,
        referee=referee,
        second_referee=second_referee,
        youngest_age=youngest_age,
        ball_size=ball_size,
        halves=halves,
        half_minutes=half_minutes,
        goals_used=goals_used,
        foul_limit=foul_limit,
        extra_time_minutes=extra_time_minutes,
        wind_knots=wind_knots,
        balls_used=balls_used,
        bibs_used=bibs_used,
        shoes_used=shoes_used,
        gloves_used=gloves_used,
    )


def test_court_crud_and_duplicate_code(seeded: sqlite3.Connection) -> None:
    court = make_court(seeded)
    assert court["court_size"] == "international"
    assert court["goals"] == 2
    assert court["foul_board"] == 1
    assert futsal.get_court(seeded, 1)["code"] == "FS1"
    make_court(
        seeded,
        code="FS2",
        kind="outdoor",
        court_size="training",
        surface="asphalt",
        capacity=12,
        length_cm=2400,
        width_cm=1400,
        ceiling_cm=0,
        goals=1,
        spectator_seats=0,
        floodlit=True,
        scoreboard=False,
        foul_board=False,
        bib_sets=12,
        shoe_pairs=12,
    )
    assert [c["code"] for c in futsal.list_courts(seeded, kind="outdoor")] == ["FS2"]
    with pytest.raises(MoorwiseError) as exc:
        make_court(seeded)
    assert exc.value.code == "duplicate_futsal_code"


def test_court_validation(seeded: sqlite3.Connection) -> None:
    training = {
        "court_size": "training",
        "capacity": 12,
        "length_cm": 2400,
        "width_cm": 1400,
        "bib_sets": 12,
        "shoe_pairs": 12,
    }
    for kwargs, code in [
        ({"kind": "covered"}, "invalid_choice"),
        ({"court_size": "mini"}, "invalid_choice"),
        ({"surface": "grass"}, "invalid_choice"),
        # Wood is a hall floor; asphalt is laid outdoors.
        ({"kind": "outdoor", "ceiling_cm": 0}, "futsal_wood_floor_needs_indoor"),
        ({"surface": "asphalt"}, "futsal_hard_surface_needs_outdoor"),
        ({"surface": "concrete"}, "futsal_hard_surface_needs_outdoor"),
        # Capacity and dimensions are held to the size built.
        ({"capacity": 13}, "invalid_futsal_capacity"),
        ({"capacity": 25}, "invalid_futsal_capacity"),
        ({"capacity": True}, "invalid_futsal_capacity"),
        ({**training, "capacity": 15}, "invalid_futsal_capacity"),
        ({"length_cm": 3799}, "invalid_futsal_length_cm"),
        ({"length_cm": 4201}, "invalid_futsal_length_cm"),
        ({**training, "length_cm": 2901}, "invalid_futsal_length_cm"),
        ({"width_cm": 1999}, "invalid_futsal_width_cm"),
        ({"width_cm": 2501}, "invalid_futsal_width_cm"),
        ({**training, "width_cm": 1551}, "invalid_futsal_width_cm"),
        ({"goals": 1}, "invalid_futsal_goals"),
        ({"goals": True}, "invalid_futsal_goals"),
        ({**training, "goals": 0}, "invalid_futsal_goals"),
        ({**training, "goals": 3}, "invalid_futsal_goals"),
        # A lofted clearance needs headroom indoors; outdoors
        # no ceiling is recorded.
        ({"ceiling_cm": 599}, "invalid_futsal_ceiling_cm"),
        ({"ceiling_cm": 1501}, "invalid_futsal_ceiling_cm"),
        ({"ceiling_cm": True}, "invalid_futsal_ceiling_cm"),
        ({"kind": "outdoor", "surface": "synthetic"}, "invalid_futsal_ceiling_cm"),
        ({"spectator_seats": 501}, "invalid_futsal_spectator_seats"),
        ({"floodlit": 1}, "invalid_futsal_floodlit"),
        ({"floodlit": True}, "futsal_indoor_not_floodlit"),
        ({"scoreboard": 1}, "invalid_futsal_scoreboard"),
        ({"foul_board": 1}, "invalid_futsal_foul_board"),
        (
            {"scoreboard": False, "foul_board": True},
            "futsal_foul_board_needs_scoreboard",
        ),
        ({"balls_available": 25}, "invalid_futsal_balls_available"),
        ({"bib_sets": 21}, "invalid_futsal_bib_sets"),
        ({"shoe_pairs": True}, "invalid_futsal_shoe_pairs"),
        ({"glove_pairs": 9}, "invalid_futsal_glove_pairs"),
        (
            {**training, "capacity": 6, "bib_sets": 6, "shoe_pairs": 6, "glove_pairs": 8},
            "invalid_futsal_glove_pairs",
        ),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            make_court(seeded, **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code
    # Boundaries are allowed: smallest training court, one
    # goal, no seats.
    court = make_court(
        seeded,
        kind="outdoor",
        court_size="training",
        surface="concrete",
        capacity=6,
        length_cm=2000,
        width_cm=1200,
        ceiling_cm=0,
        goals=1,
        spectator_seats=0,
        scoreboard=False,
        foul_board=False,
        bib_sets=6,
        shoe_pairs=6,
        glove_pairs=6,
    )
    assert court["capacity"] == 6


def test_booking_gates(seeded: sqlite3.Connection) -> None:
    make_court(seeded)
    for kwargs, code in [
        ({"format": "6v6"}, "invalid_choice"),
        ({"purpose": "league"}, "invalid_choice"),
        ({"division": "veterans"}, "invalid_choice"),
        ({"level": "pro"}, "invalid_choice"),
        ({"ball_size": "mini"}, "invalid_choice"),
        ({"coach": "x" * 121}, "invalid_futsal_coach"),
        ({"referee": "x" * 121}, "invalid_futsal_referee"),
        ({"second_referee": "x" * 121}, "invalid_futsal_second_referee"),
        (
            {"format": "shooting", "players": 4, "goals_used": 1},
            "futsal_shooting_not_competitive",
        ),
        (
            {
                "format": "shooting",
                "players": 4,
                "goals_used": 1,
                "purpose": "tournament",
                "second_referee": "Sue Second",
            },
            "futsal_shooting_not_competitive",
        ),
        (
            {
                "format": "4v4",
                "players": 8,
                "purpose": "tournament",
                "second_referee": "Sue Second",
            },
            "futsal_tournament_needs_5v5",
        ),
        ({"purpose": "coaching"}, "futsal_coaching_needs_coach"),
        ({"referee": ""}, "futsal_match_needs_referee"),
        (
            {"purpose": "tournament", "referee": ""},
            "futsal_match_needs_referee",
        ),
        ({"purpose": "tournament"}, "futsal_tournament_needs_second_referee"),
        (
            {"purpose": "tournament", "second_referee": "rae referee"},
            "futsal_referees_must_differ",
        ),
        ({"level": "advanced"}, "futsal_advanced_needs_coach"),
        ({"players": 9}, "invalid_futsal_players"),
        ({"players": 25}, "invalid_futsal_players"),
        ({"players": True}, "invalid_futsal_players"),
        ({"format": "4v4", "players": 7}, "invalid_futsal_players"),
        ({"youngest_age": 121}, "invalid_futsal_youngest_age"),
        ({"division": "junior"}, "futsal_junior_division_needs_age"),
        (
            {"division": "junior", "youngest_age": 18},
            "futsal_junior_division_needs_age",
        ),
        (
            {"youngest_age": 5, "ball_size": "junior", "half_minutes": 15, "coach": "Sam Coach"},
            "futsal_player_too_young",
        ),
        (
            {"youngest_age": 10, "purpose": "practice", "half_minutes": 15},
            "futsal_junior_needs_junior_ball",
        ),
        (
            {"youngest_age": 14, "ball_size": "junior"},
            "futsal_senior_needs_standard_ball",
        ),
        (
            {"youngest_age": 10, "ball_size": "junior", "half_minutes": 15},
            "futsal_junior_needs_coach",
        ),
        ({"halves": 0}, "invalid_futsal_halves"),
        ({"halves": 5}, "invalid_futsal_halves"),
        ({"halves": 3}, "invalid_futsal_halves"),
        ({"half_minutes": 9}, "invalid_futsal_half_minutes"),
        ({"half_minutes": 12}, "invalid_futsal_half_minutes"),
        ({"half_minutes": 21}, "invalid_futsal_half_minutes"),
        ({"half_minutes": 10}, "invalid_futsal_half_minutes"),
        (
            {"youngest_age": 10, "ball_size": "junior", "coach": "Sam Coach"},
            "futsal_junior_half_too_long",
        ),
        ({"goals_used": 0}, "invalid_futsal_goals_used"),
        ({"goals_used": 3}, "invalid_futsal_goals_used"),
        ({"goals_used": 1}, "invalid_futsal_goals_used"),
        (
            {"format": "shooting", "players": 4, "purpose": "practice", "foul_limit": 0},
            "invalid_futsal_goals_used",
        ),
        ({"foul_limit": 6}, "invalid_futsal_foul_limit"),
        ({"foul_limit": 0}, "invalid_futsal_foul_limit"),
        (
            {"purpose": "practice", "foul_limit": 3},
            "invalid_futsal_foul_limit",
        ),
        ({"extra_time_minutes": 7}, "invalid_futsal_extra_time_minutes"),
        ({"extra_time_minutes": 5}, "futsal_extra_time_needs_tournament"),
        ({"wind_knots": 61}, "invalid_futsal_wind_knots"),
        ({"balls_used": 0}, "invalid_futsal_balls_used"),
        ({"balls_used": 13}, "invalid_futsal_balls_used"),
        ({"bibs_used": 13}, "invalid_futsal_bibs_used"),
        ({"shoes_used": 13}, "invalid_futsal_shoes_used"),
        ({"gloves_used": 13}, "invalid_futsal_gloves_used"),
        ({"gloves_used": 5}, "invalid_futsal_gloves_used"),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            book(seeded, "2027-03-01T17:00", "2027-03-01T18:30", **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code
    assert futsal.list_bookings(seeded) == []
    # The window must hold the stopped clock plus breaks: a
    # 2x20 match needs 55 minutes, a tournament with ten
    # minutes of extra time 75.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T17:54")
    assert exc.value.code == "futsal_window_too_short"
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T17:00",
            "2027-03-01T18:14",
            purpose="tournament",
            second_referee="Sue Second",
            extra_time_minutes=10,
        )
    assert exc.value.code == "futsal_window_too_short"
    assert futsal.list_bookings(seeded) == []


def test_court_booking_gates(seeded: sqlite3.Connection) -> None:
    make_court(seeded)
    standard = {
        "court_size": "standard",
        "capacity": 16,
        "length_cm": 3400,
        "width_cm": 1800,
        "bib_sets": 16,
        "shoe_pairs": 16,
    }
    make_court(
        seeded,
        code="FS2",
        kind="outdoor",
        court_size="training",
        surface="asphalt",
        capacity=14,
        length_cm=2600,
        width_cm=1500,
        ceiling_cm=0,
        goals=1,
        floodlit=True,
        scoreboard=False,
        foul_board=False,
        bib_sets=14,
        shoe_pairs=14,
    )
    make_court(seeded, code="FS3", scoreboard=False, foul_board=False, **standard)
    make_court(seeded, code="FS4", foul_board=False, **standard)
    make_court(
        seeded,
        code="FS5",
        kind="outdoor",
        surface="concrete",
        ceiling_cm=0,
        foul_board=False,
        **standard,
    )
    make_court(seeded, code="FS6", balls_available=1, bib_sets=1, shoe_pairs=1, glove_pairs=1)
    make_court(
        seeded,
        code="FS7",
        court_size="standard",
        capacity=10,
        length_cm=3200,
        width_cm=1700,
        bib_sets=10,
        shoe_pairs=10,
    )
    # A tournament needs the international court; 5v5 and a
    # match need at least the standard court; a small-sided
    # game cannot use a second goal the training court lacks.
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T17:00",
            "2027-03-01T18:30",
            court_id=3,
            purpose="tournament",
            second_referee="Sue Second",
        )
    assert exc.value.code == "futsal_tournament_needs_international_court"
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T17:00",
            "2027-03-01T18:00",
            court_id=2,
            purpose="practice",
            foul_limit=0,
        )
    assert exc.value.code == "futsal_5v5_needs_standard_court"
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T17:00",
            "2027-03-01T18:00",
            court_id=2,
            players=8,
            format="4v4",
            bibs_used=8,
        )
    assert exc.value.code == "futsal_match_needs_standard_court"
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T17:00",
            "2027-03-01T18:00",
            court_id=2,
            players=6,
            format="3v3",
            purpose="practice",
            foul_limit=0,
            bibs_used=6,
            shoes_used=6,
        )
    assert exc.value.code == "futsal_goals_exceed_court"
    # A match needs a scoreboard, a tournament a foul board.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:30", court_id=3)
    assert exc.value.code == "futsal_match_needs_scoreboard"
    make_court(seeded, code="FS8", foul_board=False)
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T17:00",
            "2027-03-01T18:30",
            court_id=8,
            purpose="tournament",
            second_referee="Sue Second",
        )
    assert exc.value.code == "futsal_tournament_needs_foul_board"
    # Indoors there is no wind to declare; outdoors play stops
    # past the wind limit and at dusk on an unlit court.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:30", wind_knots=3)
    assert exc.value.code == "futsal_indoor_wind"
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T17:00",
            "2027-03-01T18:00",
            court_id=5,
            players=4,
            format="shooting",
            purpose="practice",
            goals_used=1,
            foul_limit=0,
            wind_knots=21,
            bibs_used=0,
            shoes_used=0,
            gloves_used=0,
        )
    assert exc.value.code == "futsal_wind_too_strong"
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T18:30",
            "2027-03-01T19:30",
            court_id=5,
            players=4,
            format="shooting",
            purpose="practice",
            goals_used=1,
            foul_limit=0,
            bibs_used=0,
            shoes_used=0,
            gloves_used=0,
        )
    assert exc.value.code == "futsal_court_not_floodlit"
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T23:30",
            "2027-03-02T00:30",
            court_id=5,
            players=4,
            format="shooting",
            purpose="practice",
            goals_used=1,
            foul_limit=0,
            bibs_used=0,
            shoes_used=0,
            gloves_used=0,
        )
    assert exc.value.code == "futsal_court_not_floodlit"
    # Inventory and capacity gates refuse whole.
    for kwargs, code in [
        ({"balls_used": 2}, "futsal_balls_exceed_court"),
        ({"balls_used": 1, "bibs_used": 2}, "futsal_bibs_exceed_court"),
        (
            {"balls_used": 1, "bibs_used": 1, "shoes_used": 2},
            "futsal_shoes_exceed_court",
        ),
        (
            {"balls_used": 1, "bibs_used": 1, "shoes_used": 1, "gloves_used": 2},
            "futsal_gloves_exceed_court",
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
    # A junior match on the unlit standard court at exactly
    # the wind limit, coached with a junior ball.
    booking = book(
        seeded,
        "2027-03-01T17:00",
        "2027-03-01T18:00",
        court_id=5,
        players=8,
        format="4v4",
        division="junior",
        coach="Sam Coach",
        youngest_age=10,
        ball_size="junior",
        half_minutes=15,
        wind_knots=20,
        bibs_used=8,
        shoes_used=8,
    )
    assert booking["guests"] == 8
    # An unlit court booked to exactly closing time is allowed.
    book(
        seeded,
        "2027-03-01T18:00",
        "2027-03-01T19:00",
        court_id=5,
        players=2,
        format="shooting",
        purpose="practice",
        goals_used=1,
        foul_limit=0,
        halves=1,
        half_minutes=10,
        bibs_used=0,
        shoes_used=0,
        gloves_used=0,
    )
    # A tournament in exactly seventy-five minutes with extra
    # time, advanced and coached.
    book(
        seeded,
        "2027-03-01T17:00",
        "2027-03-01T18:15",
        purpose="tournament",
        level="advanced",
        coach="Sam Coach",
        second_referee="Sue Second",
        extra_time_minutes=10,
    )
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:30", "2027-03-01T18:30")
    assert exc.value.code == "futsal_court_occupied"
    # Adjacent window does not clash; exactly 55 minutes
    # holds a match.
    book(seeded, "2027-03-01T18:15", "2027-03-01T19:10")
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-02T17:00", "2027-03-02T21:01")
    assert exc.value.code == "futsal_booking_too_long"
    # Exactly four hours is allowed.
    book(seeded, "2027-03-02T17:00", "2027-03-02T21:00")


def test_invoice_deposit_and_report(seeded: sqlite3.Connection) -> None:
    make_court(seeded)
    booking = book(seeded, "2027-03-01T17:00", "2027-03-01T18:30")
    assert booking["ball_cents"] == 250
    assert booking["bib_cents"] == 150
    assert booking["shoe_cents"] == 300
    assert booking["glove_cents"] == 400
    futsal.transition_booking(seeded, ACTOR, 1, "completed")
    invoice = futsal.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    # 1.5h bills 2 started hours at 3500, 2 balls at 250,
    # 10 bibs at 150, 6 shoe pairs at 300, 2 glove pairs
    # at 400.
    assert invoice["total_cents"] == 7000 + 500 + 1500 + 1800 + 800
    with pytest.raises(MoorwiseError) as exc:
        futsal.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    assert exc.value.code == "futsal_booking_already_invoiced"
    futsal.settle_deposit(seeded, ACTOR, 1, "forfeited")
    report = futsal.futsal_report(seeded)
    assert report["courts"] == 1
    assert report["courts_by_kind"] == {"indoor": 1, "outdoor": 0}
    assert report["courts_by_court_size"] == {
        "international": 1,
        "standard": 0,
        "training": 0,
    }
    assert report["courts_by_surface"] == {
        "wood": 1,
        "synthetic": 0,
        "asphalt": 0,
        "concrete": 0,
    }
    assert report["floodlit_courts"] == 0
    assert report["scoreboard_courts"] == 1
    assert report["foul_board_courts"] == 1
    assert report["goals"] == 2
    assert report["spectator_seats"] == 200
    assert report["balls_available"] == 12
    assert report["bib_sets"] == 20
    assert report["shoe_pairs"] == 20
    assert report["glove_pairs"] == 8
    assert report["players"] == 12
    assert report["balls_used"] == 2
    assert report["bibs_used"] == 10
    assert report["shoes_used"] == 6
    assert report["gloves_used"] == 2
    assert report["bookings_by_format"] == {
        "5v5": 1,
        "4v4": 0,
        "3v3": 0,
        "shooting": 0,
    }
    assert report["bookings_by_purpose"] == {
        "match": 1,
        "practice": 0,
        "coaching": 0,
        "tournament": 0,
    }
    assert report["bookings_by_division"] == {
        "men": 0,
        "women": 0,
        "mixed": 1,
        "junior": 0,
    }
    assert report["bookings_by_level"] == {
        "beginner": 0,
        "intermediate": 1,
        "advanced": 0,
        "all-levels": 0,
    }
    assert report["bookings_by_ball_size"] == {"junior": 0, "standard": 1}
    assert report["deposits_forfeited_cents"] == 6000


def test_cancelled_deposit_rules(seeded: sqlite3.Connection) -> None:
    make_court(seeded)
    book(seeded, "2027-03-01T17:00", "2027-03-01T18:00")
    futsal.transition_booking(seeded, ACTOR, 1, "cancelled")
    with pytest.raises(MoorwiseError) as exc:
        futsal.settle_deposit(seeded, ACTOR, 1, "forfeited")
    assert exc.value.code == "futsal_deposit_forfeit_needs_completed"
    futsal.settle_deposit(seeded, ACTOR, 1, "returned")
    with pytest.raises(MoorwiseError) as exc:
        futsal.settle_deposit(seeded, ACTOR, 1, "returned")
    assert exc.value.code == "futsal_deposit_already_settled"
    # The cancelled window is free again; a hire-free shooting
    # session invoices as the hour plus its one ball.
    booking = futsal.book_court(
        seeded,
        ACTOR,
        court_id=1,
        customer_id=1,
        starts_at="2027-03-01T17:00",
        ends_at="2027-03-01T18:00",
        players=2,
        format="shooting",
        purpose="practice",
        goals_used=1,
        foul_limit=0,
        halves=1,
        half_minutes=10,
        balls_used=1,
        bibs_used=0,
        shoes_used=0,
        gloves_used=0,
    )
    assert booking["id"] == 2
    futsal.transition_booking(seeded, ACTOR, 2, "completed")
    invoice = futsal.invoice_booking(seeded, ACTOR, booking_id=2, due_date="2027-03-15")
    assert invoice["total_cents"] == 3500 + 250


def test_court_status_guard(seeded: sqlite3.Connection) -> None:
    make_court(seeded)
    book(seeded, "2999-03-01T17:00", "2999-03-01T18:00")
    with pytest.raises(MoorwiseError) as exc:
        futsal.set_court_status(seeded, ACTOR, 1, "maintenance")
    assert exc.value.code == "futsal_court_has_future_bookings"
    futsal.transition_booking(seeded, ACTOR, 1, "cancelled")
    assert futsal.set_court_status(seeded, ACTOR, 1, "maintenance")["status"] == "maintenance"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2999-03-02T17:00", "2999-03-02T18:00")
    assert exc.value.code == "futsal_court_not_available"
