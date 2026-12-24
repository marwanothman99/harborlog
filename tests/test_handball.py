from __future__ import annotations

import sqlite3

import pytest

from harborlog import handball
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def make_court(
    conn: sqlite3.Connection,
    code: str = "HB1",
    kind: str = "indoor",
    court_size: str = "full",
    surface: str = "wood",
    capacity: int = 20,
    length_cm: int = 4000,
    ceiling_cm: int = 900,
    goals: int = 2,
    spectator_seats: int = 200,
    floodlit: bool = False,
    scoreboard: bool = True,
    suspension_clock: bool = True,
    resin_allowed: bool = True,
    balls_available: int = 12,
    bib_sets: int = 20,
    shoe_pairs: int = 20,
    glove_pairs: int = 4,
) -> dict[str, object]:
    return handball.create_court(
        conn,
        ACTOR,
        code=code,
        name="Harbour handball court",
        kind=kind,
        court_size=court_size,
        surface=surface,
        capacity=capacity,
        length_cm=length_cm,
        ceiling_cm=ceiling_cm,
        goals=goals,
        spectator_seats=spectator_seats,
        floodlit=floodlit,
        scoreboard=scoreboard,
        suspension_clock=suspension_clock,
        resin_allowed=resin_allowed,
        balls_available=balls_available,
        bib_sets=bib_sets,
        shoe_pairs=shoe_pairs,
        glove_pairs=glove_pairs,
        hourly_cents=3000,
        deposit_cents=5000,
        ball_cents=250,
        bib_cents=150,
        shoe_cents=300,
        glove_cents=400,
    )


def make_beach_court(conn: sqlite3.Connection, code: str = "HB2") -> dict[str, object]:
    return make_court(
        conn,
        code=code,
        kind="beach",
        court_size="beach",
        surface="sand",
        capacity=16,
        length_cm=2700,
        ceiling_cm=0,
        floodlit=True,
        suspension_clock=False,
        resin_allowed=False,
        bib_sets=16,
        shoe_pairs=0,
    )


def book(
    conn: sqlite3.Connection,
    starts: str,
    ends: str,
    players: int = 14,
    court_id: int = 1,
    format: str = "7v7",
    purpose: str = "match",
    level: str = "intermediate",
    coach: str = "",
    referee: str = "",
    timekeeper: str = "",
    youngest_age: int = 0,
    ball_size: str = "size-3",
    periods: int = 2,
    period_minutes: int = 30,
    goals_used: int = 2,
    defense: str = "6-0",
    resin_used: bool = False,
    wind_knots: int = 0,
    balls_used: int = 2,
    bibs_used: int = 14,
    shoes_used: int = 6,
    gloves_used: int = 2,
) -> dict[str, object]:
    return handball.book_court(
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
        timekeeper=timekeeper,
        youngest_age=youngest_age,
        ball_size=ball_size,
        periods=periods,
        period_minutes=period_minutes,
        goals_used=goals_used,
        defense=defense,
        resin_used=resin_used,
        wind_knots=wind_knots,
        balls_used=balls_used,
        bibs_used=bibs_used,
        shoes_used=shoes_used,
        gloves_used=gloves_used,
    )


def test_court_crud_and_duplicate_code(seeded: sqlite3.Connection) -> None:
    court = make_court(seeded)
    assert court["court_size"] == "full"
    assert court["goals"] == 2
    assert court["suspension_clock"] == 1
    assert court["resin_allowed"] == 1
    assert handball.get_court(seeded, 1)["code"] == "HB1"
    make_beach_court(seeded)
    make_court(
        seeded,
        code="HB3",
        kind="outdoor",
        court_size="half",
        surface="asphalt",
        capacity=12,
        length_cm=2000,
        ceiling_cm=0,
        goals=1,
        spectator_seats=0,
        floodlit=True,
        scoreboard=False,
        suspension_clock=False,
        resin_allowed=False,
        bib_sets=12,
        shoe_pairs=12,
    )
    assert [c["code"] for c in handball.list_courts(seeded, kind="beach")] == ["HB2"]
    assert [c["code"] for c in handball.list_courts(seeded, kind="outdoor")] == ["HB3"]
    with pytest.raises(MoorwiseError) as exc:
        make_court(seeded)
    assert exc.value.code == "duplicate_handball_code"


def test_court_validation(seeded: sqlite3.Connection) -> None:
    beach = {
        "kind": "beach",
        "court_size": "beach",
        "surface": "sand",
        "capacity": 16,
        "length_cm": 2700,
        "ceiling_cm": 0,
        "resin_allowed": False,
        "bib_sets": 16,
        "shoe_pairs": 0,
    }
    cases: list[tuple[dict[str, object], str]] = [
        ({"kind": "beach"}, "handball_beach_size_mismatch"),
        ({"court_size": "beach"}, "handball_beach_size_mismatch"),
        (
            {"kind": "outdoor", "surface": "wood", "ceiling_cm": 0},
            "handball_wood_floor_needs_indoor",
        ),
        ({"surface": "sand"}, "handball_sand_needs_beach"),
        ({**beach, "surface": "synthetic"}, "handball_beach_needs_sand"),
        ({"surface": "asphalt"}, "handball_asphalt_needs_outdoor"),
        ({"capacity": 13}, "invalid_handball_capacity"),
        ({"capacity": 31}, "invalid_handball_capacity"),
        ({"capacity": True}, "invalid_handball_capacity"),
        ({"length_cm": 3799}, "invalid_handball_length_cm"),
        ({"length_cm": 4201}, "invalid_handball_length_cm"),
        ({"goals": 1}, "invalid_handball_goals"),
        ({"goals": True}, "invalid_handball_goals"),
        ({"ceiling_cm": 699}, "invalid_handball_ceiling_cm"),
        ({"ceiling_cm": 1501}, "invalid_handball_ceiling_cm"),
        ({"ceiling_cm": True}, "invalid_handball_ceiling_cm"),
        (
            {"kind": "outdoor", "surface": "asphalt", "resin_allowed": False},
            "invalid_handball_ceiling_cm",
        ),
        ({"spectator_seats": 501}, "invalid_handball_spectator_seats"),
        ({"floodlit": 1}, "invalid_handball_floodlit"),
        ({"floodlit": True}, "handball_indoor_not_floodlit"),
        ({"scoreboard": 1}, "invalid_handball_scoreboard"),
        ({"suspension_clock": 1}, "invalid_handball_suspension_clock"),
        (
            {"scoreboard": False, "suspension_clock": True},
            "handball_suspension_clock_needs_scoreboard",
        ),
        ({"resin_allowed": 1}, "invalid_handball_resin_allowed"),
        (
            {
                "kind": "outdoor",
                "surface": "asphalt",
                "ceiling_cm": 0,
                "resin_allowed": True,
            },
            "handball_resin_needs_indoor",
        ),
        ({"balls_available": 25}, "invalid_handball_balls_available"),
        ({"bib_sets": 21}, "invalid_handball_bib_sets"),
        ({"shoe_pairs": True}, "invalid_handball_shoe_pairs"),
        ({"glove_pairs": 21}, "invalid_handball_glove_pairs"),
        ({**beach, "shoe_pairs": 1}, "handball_beach_no_shoes"),
    ]
    for overrides, code in cases:
        with pytest.raises(MoorwiseError) as exc:
            make_court(seeded, **overrides)  # type: ignore[arg-type]
        assert exc.value.code == code, overrides
    assert handball.list_courts(seeded) == []


def test_booking_gates(seeded: sqlite3.Connection) -> None:
    make_court(seeded)
    cases: list[tuple[dict[str, object], str]] = [
        ({"coach": "x" * 121}, "invalid_handball_coach"),
        ({"referee": "x" * 121}, "invalid_handball_referee"),
        ({"timekeeper": "x" * 121}, "invalid_handball_timekeeper"),
        ({"resin_used": 1}, "invalid_handball_resin_used"),
        (
            {"format": "goalkeeper-practice", "players": 4, "goals_used": 1, "defense": "none"},
            "handball_goalkeeper_practice_not_competitive",
        ),
        (
            {
                "format": "goalkeeper-practice",
                "purpose": "tournament",
                "players": 4,
                "goals_used": 1,
                "defense": "none",
            },
            "handball_goalkeeper_practice_not_competitive",
        ),
        ({"purpose": "coaching"}, "handball_coaching_needs_coach"),
        ({"purpose": "tournament"}, "handball_tournament_needs_referee"),
        (
            {"purpose": "tournament", "referee": "Rae Referee"},
            "handball_tournament_needs_timekeeper",
        ),
        (
            {
                "purpose": "tournament",
                "level": "beginner",
                "referee": "Rae Referee",
                "timekeeper": "Tim Keeper",
            },
            "handball_tournament_not_beginner",
        ),
        ({"level": "advanced"}, "handball_advanced_needs_coach"),
        ({"defense": "3-2-1"}, "handball_defense_needs_coach"),
        (
            {"format": "goalkeeper-practice", "purpose": "practice", "players": 4, "goals_used": 1},
            "handball_goalkeeper_practice_no_defense",
        ),
        (
            {"format": "beach-4v4", "players": 8, "period_minutes": 10},
            "handball_beach_defense",
        ),
        ({"players": 13}, "invalid_handball_players"),
        ({"players": 31}, "invalid_handball_players"),
        ({"players": True}, "invalid_handball_players"),
        ({"youngest_age": 121}, "invalid_handball_youngest_age"),
        ({"youngest_age": 5, "ball_size": "size-0"}, "handball_player_too_young"),
        ({"youngest_age": 10, "ball_size": "size-2"}, "handball_junior_needs_small_ball"),
        (
            {"youngest_age": 10, "ball_size": "size-1"},
            "handball_junior_needs_coach",
        ),
        ({"youngest_age": 15}, "handball_youth_not_size_3_ball"),
        ({"periods": 0}, "invalid_handball_periods"),
        ({"periods": 5}, "invalid_handball_periods"),
        ({"periods": 3}, "invalid_handball_periods"),
        ({"period_minutes": 9}, "invalid_handball_period_minutes"),
        ({"period_minutes": 12}, "invalid_handball_period_minutes"),
        (
            {
                "format": "beach-4v4",
                "players": 8,
                "period_minutes": 15,
                "defense": "man-to-man",
            },
            "invalid_handball_period_minutes",
        ),
        ({"period_minutes": 10}, "invalid_handball_period_minutes"),
        ({"goals_used": 0}, "invalid_handball_goals_used"),
        ({"goals_used": 3}, "invalid_handball_goals_used"),
        ({"goals_used": 1}, "invalid_handball_goals_used"),
        ({"wind_knots": 61}, "invalid_handball_wind_knots"),
        ({"balls_used": 0}, "invalid_handball_balls_used"),
        ({"balls_used": 13}, "invalid_handball_balls_used"),
        ({"bibs_used": 15}, "invalid_handball_bibs_used"),
        ({"shoes_used": 15}, "invalid_handball_shoes_used"),
        ({"gloves_used": 15}, "invalid_handball_gloves_used"),
        ({"gloves_used": 3}, "invalid_handball_gloves_used"),
    ]
    for overrides, code in cases:
        with pytest.raises(MoorwiseError) as exc:
            book(seeded, "2027-03-01T17:00", "2027-03-01T18:30", **overrides)  # type: ignore[arg-type]
        assert exc.value.code == code, overrides
    assert handball.list_bookings(seeded) == []
    # A match window must hold 2x30 plus fifteen minutes of breaks.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:00")
    assert exc.value.code == "handball_window_too_short"
    # A tournament window must hold 2x30 plus twenty-five.
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T17:00",
            "2027-03-01T18:20",
            purpose="tournament",
            referee="Rae Referee",
            timekeeper="Tim Keeper",
        )
    assert exc.value.code == "handball_window_too_short"
    assert handball.list_bookings(seeded) == []


def test_court_booking_gates(seeded: sqlite3.Connection) -> None:
    make_court(seeded)
    make_beach_court(seeded)
    make_court(
        seeded,
        code="HB3",
        court_size="half",
        capacity=20,
        length_cm=2000,
        goals=1,
        bib_sets=20,
        shoe_pairs=20,
    )
    make_court(
        seeded,
        code="HB4",
        kind="outdoor",
        court_size="half",
        surface="asphalt",
        capacity=12,
        length_cm=2000,
        ceiling_cm=0,
        goals=1,
        floodlit=False,
        scoreboard=False,
        suspension_clock=False,
        resin_allowed=False,
        bib_sets=12,
        shoe_pairs=12,
    )
    make_court(seeded, code="HB5", suspension_clock=False, resin_allowed=False)
    make_court(
        seeded,
        code="HB6",
        balls_available=1,
        bib_sets=1,
        shoe_pairs=1,
        glove_pairs=1,
    )

    def refused(code: str, **overrides: object) -> None:
        with pytest.raises(MoorwiseError) as exc:
            book(seeded, "2027-03-01T17:00", "2027-03-01T18:30", **overrides)  # type: ignore[arg-type]
        assert exc.value.code == code, overrides

    refused(
        "handball_beach_format_needs_beach_court",
        players=8,
        format="beach-4v4",
        period_minutes=10,
        defense="man-to-man",
        bibs_used=8,
    )
    refused("handball_format_not_on_beach", court_id=2, shoes_used=0)
    refused(
        "handball_format_not_on_beach",
        court_id=2,
        players=12,
        format="6v6",
        bibs_used=12,
        shoes_used=0,
    )
    refused("handball_7v7_needs_full_court", court_id=3)
    refused(
        "handball_goals_exceed_court",
        court_id=3,
        players=12,
        format="6v6",
        bibs_used=12,
    )
    refused(
        "handball_match_needs_scoreboard",
        court_id=4,
        players=12,
        format="6v6",
        goals_used=1,
        bibs_used=12,
    )
    refused(
        "handball_tournament_needs_suspension_clock",
        court_id=5,
        purpose="tournament",
        referee="Rae Referee",
        timekeeper="Tim Keeper",
    )
    refused("handball_resin_not_allowed", court_id=5, resin_used=True)
    refused("handball_indoor_wind", wind_knots=5)
    refused(
        "handball_wind_too_strong",
        court_id=2,
        players=8,
        format="beach-4v4",
        purpose="coaching",
        coach="Sam Coach",
        period_minutes=10,
        defense="man-to-man",
        wind_knots=21,
        bibs_used=8,
        shoes_used=0,
    )
    # An unlit outdoor court closes at 19:00, across midnight too.
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T18:30",
            "2027-03-01T19:30",
            court_id=4,
            players=12,
            format="6v6",
            purpose="practice",
            goals_used=1,
            bibs_used=12,
        )
    assert exc.value.code == "handball_court_not_floodlit"
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T23:30",
            "2027-03-02T00:30",
            court_id=4,
            players=12,
            format="6v6",
            purpose="practice",
            goals_used=1,
            bibs_used=12,
        )
    assert exc.value.code == "handball_court_not_floodlit"
    for overrides, code in [
        ({"balls_used": 2}, "handball_balls_exceed_court"),
        ({"balls_used": 1, "bibs_used": 2}, "handball_bibs_exceed_court"),
        (
            {"balls_used": 1, "bibs_used": 1, "shoes_used": 2},
            "handball_shoes_exceed_court",
        ),
        (
            {"balls_used": 1, "bibs_used": 1, "shoes_used": 1, "gloves_used": 2},
            "handball_gloves_exceed_court",
        ),
    ]:
        refused(code, court_id=6, **overrides)
    assert handball.list_bookings(seeded) == []

    # Beach coaching at exactly the wind limit, barefoot.
    booking = book(
        seeded,
        "2027-03-01T20:00",
        "2027-03-01T20:45",
        court_id=2,
        players=8,
        format="beach-4v4",
        purpose="coaching",
        coach="Sam Coach",
        period_minutes=10,
        defense="man-to-man",
        wind_knots=20,
        bibs_used=8,
        shoes_used=0,
    )
    assert booking["guests"] == 8
    # An unlit court booked to exactly closing time is allowed.
    book(
        seeded,
        "2027-03-01T18:00",
        "2027-03-01T19:00",
        court_id=4,
        players=12,
        format="6v6",
        purpose="practice",
        youngest_age=15,
        ball_size="size-2",
        goals_used=1,
        bibs_used=12,
    )
    # Juniors coached with a small ball; goalkeepers with extra gloves.
    book(
        seeded,
        "2027-03-01T17:00",
        "2027-03-01T18:00",
        purpose="coaching",
        coach="Sam Coach",
        youngest_age=10,
        ball_size="size-1",
        period_minutes=20,
    )
    booking = book(
        seeded,
        "2027-03-01T19:00",
        "2027-03-01T20:00",
        players=4,
        format="goalkeeper-practice",
        purpose="coaching",
        coach="Sam Coach",
        period_minutes=15,
        goals_used=1,
        defense="none",
        balls_used=4,
        bibs_used=0,
        shoes_used=0,
        gloves_used=4,
    )
    assert booking["gloves_used"] == 4


def test_overlap_adjacency_and_max_window(seeded: sqlite3.Connection) -> None:
    make_court(seeded)
    # A tournament in exactly eighty-five minutes, advanced coached.
    book(
        seeded,
        "2027-03-01T17:00",
        "2027-03-01T18:25",
        purpose="tournament",
        level="advanced",
        coach="Sam Coach",
        referee="Rae Referee",
        timekeeper="Tim Keeper",
        youngest_age=16,
        defense="3-2-1",
        resin_used=True,
    )
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:30", "2027-03-01T18:45")
    assert exc.value.code == "handball_court_occupied"
    # Adjacent window does not clash; exactly 75 minutes holds a match.
    book(seeded, "2027-03-01T18:25", "2027-03-01T19:40")
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-02T17:00", "2027-03-02T21:01")
    assert exc.value.code == "handball_booking_too_long"
    # Exactly four hours is allowed.
    book(seeded, "2027-03-02T17:00", "2027-03-02T21:00")


def test_invoice_deposit_and_report(seeded: sqlite3.Connection) -> None:
    make_court(seeded)
    booking = book(seeded, "2027-03-01T17:00", "2027-03-01T18:30")
    assert booking["ball_cents"] == 250
    assert booking["bib_cents"] == 150
    assert booking["shoe_cents"] == 300
    assert booking["glove_cents"] == 400
    handball.transition_booking(seeded, ACTOR, 1, "completed")
    invoice = handball.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    # 1.5h bills 2 started hours at 3000, 2 balls at 250,
    # 14 bibs at 150, 6 shoe pairs at 300, 2 glove pairs at 400.
    assert invoice["total_cents"] == 6000 + 500 + 2100 + 1800 + 800
    with pytest.raises(MoorwiseError) as exc:
        handball.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    assert exc.value.code == "handball_booking_already_invoiced"
    handball.settle_deposit(seeded, ACTOR, 1, "forfeited")
    report = handball.handball_report(seeded)
    assert report["courts"] == 1
    assert report["courts_by_kind"] == {"indoor": 1, "beach": 0, "outdoor": 0}
    assert report["courts_by_court_size"] == {"full": 1, "beach": 0, "half": 0}
    assert report["courts_by_surface"] == {
        "wood": 1,
        "synthetic": 0,
        "sand": 0,
        "asphalt": 0,
    }
    assert report["floodlit_courts"] == 0
    assert report["scoreboard_courts"] == 1
    assert report["suspension_clock_courts"] == 1
    assert report["resin_allowed_courts"] == 1
    assert report["goals"] == 2
    assert report["spectator_seats"] == 200
    assert report["balls_available"] == 12
    assert report["bib_sets"] == 20
    assert report["shoe_pairs"] == 20
    assert report["glove_pairs"] == 4
    assert report["players"] == 14
    assert report["balls_used"] == 2
    assert report["bibs_used"] == 14
    assert report["shoes_used"] == 6
    assert report["gloves_used"] == 2
    assert report["bookings_by_format"] == {
        "7v7": 1,
        "6v6": 0,
        "beach-4v4": 0,
        "goalkeeper-practice": 0,
    }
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
    assert report["bookings_by_ball_size"] == {
        "size-0": 0,
        "size-1": 0,
        "size-2": 0,
        "size-3": 1,
    }
    assert report["bookings_by_defense"] == {
        "6-0": 1,
        "5-1": 0,
        "3-2-1": 0,
        "man-to-man": 0,
        "none": 0,
    }
    assert report["deposits_forfeited_cents"] == 5000


def test_cancelled_deposit_rules(seeded: sqlite3.Connection) -> None:
    make_court(seeded)
    book(seeded, "2027-03-01T17:00", "2027-03-01T18:30")
    handball.transition_booking(seeded, ACTOR, 1, "cancelled")
    with pytest.raises(MoorwiseError) as exc:
        handball.settle_deposit(seeded, ACTOR, 1, "forfeited")
    assert exc.value.code == "handball_deposit_forfeit_needs_completed"
    handball.settle_deposit(seeded, ACTOR, 1, "returned")
    with pytest.raises(MoorwiseError) as exc:
        handball.settle_deposit(seeded, ACTOR, 1, "returned")
    assert exc.value.code == "handball_deposit_already_settled"
    # The cancelled window is free again; hire-free goalkeeper
    # practice invoices as the hour plus its one ball.
    booking = handball.book_court(
        seeded,
        ACTOR,
        court_id=1,
        customer_id=1,
        starts_at="2027-03-01T17:00",
        ends_at="2027-03-01T18:00",
        players=2,
        format="goalkeeper-practice",
        purpose="practice",
        period_minutes=15,
        goals_used=1,
        defense="none",
        balls_used=1,
        bibs_used=0,
        shoes_used=0,
        gloves_used=0,
    )
    assert booking["id"] == 2
    handball.transition_booking(seeded, ACTOR, 2, "completed")
    invoice = handball.invoice_booking(seeded, ACTOR, booking_id=2, due_date="2027-03-15")
    assert invoice["total_cents"] == 3000 + 250


def test_court_status_guard(seeded: sqlite3.Connection) -> None:
    make_court(seeded)
    book(seeded, "2999-03-01T17:00", "2999-03-01T18:30")
    with pytest.raises(MoorwiseError) as exc:
        handball.set_court_status(seeded, ACTOR, 1, "maintenance")
    assert exc.value.code == "handball_court_has_future_bookings"
    handball.transition_booking(seeded, ACTOR, 1, "cancelled")
    assert handball.set_court_status(seeded, ACTOR, 1, "maintenance")["status"] == "maintenance"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2999-03-02T17:00", "2999-03-02T18:30")
    assert exc.value.code == "handball_court_not_available"
