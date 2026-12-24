import sqlite3

import pytest

from harborlog import softball
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def make_diamond(
    conn: sqlite3.Connection,
    code: str = "SB1",
    kind: str = "slow-pitch",
    capacity: int = 36,
    base_distance_m: int = 21,
    fence_distance_m: int = 80,
    surface: str = "grass",
    spectator_seats: int = 500,
    floodlit: bool = True,
    scoreboard: bool = True,
    backstop: bool = True,
    dugouts: int = 2,
    bat_sets: int = 24,
    glove_pairs: int = 24,
    helmet_sets: int = 24,
    balls_available: int = 36,
) -> dict[str, object]:
    return softball.create_diamond(
        conn,
        ACTOR,
        code=code,
        name="Harbour softball diamond",
        kind=kind,
        capacity=capacity,
        base_distance_m=base_distance_m,
        fence_distance_m=fence_distance_m,
        surface=surface,
        spectator_seats=spectator_seats,
        floodlit=floodlit,
        scoreboard=scoreboard,
        backstop=backstop,
        dugouts=dugouts,
        bat_sets=bat_sets,
        glove_pairs=glove_pairs,
        helmet_sets=helmet_sets,
        balls_available=balls_available,
        hourly_cents=3000,
        deposit_cents=5000,
        bat_cents=400,
        glove_cents=300,
        helmet_cents=250,
        ball_cents=150,
    )


def book(
    conn: sqlite3.Connection,
    starts: str,
    ends: str,
    players: int = 20,
    diamond_id: int = 1,
    format: str = "ten-a-side",
    purpose: str = "match",
    division: str = "mixed",
    level: str = "all-levels",
    coach: str = "",
    umpire: str = "Uma Umpire",
    scorekeeper: str = "",
    innings: int = 7,
    youngest_age: int = 0,
    ball_size: str = "12-inch",
    wind_knots: int = 0,
    bats_used: int = 4,
    gloves_used: int = 10,
    helmets_used: int = 4,
    balls_used: int = 6,
) -> dict[str, object]:
    return softball.book_diamond(
        conn,
        ACTOR,
        diamond_id=diamond_id,
        customer_id=1,
        starts_at=starts,
        ends_at=ends,
        players=players,
        format=format,
        purpose=purpose,
        division=division,
        level=level,
        coach=coach,
        umpire=umpire,
        scorekeeper=scorekeeper,
        innings=innings,
        youngest_age=youngest_age,
        ball_size=ball_size,
        wind_knots=wind_knots,
        bats_used=bats_used,
        gloves_used=gloves_used,
        helmets_used=helmets_used,
        balls_used=balls_used,
    )


def test_diamond_crud_and_duplicate_code(seeded: sqlite3.Connection) -> None:
    diamond = make_diamond(seeded)
    assert diamond["kind"] == "slow-pitch"
    assert diamond["base_distance_m"] == 21
    assert diamond["fence_distance_m"] == 80
    assert softball.get_diamond(seeded, 1)["code"] == "SB1"
    make_diamond(
        seeded,
        code="SB2",
        kind="youth",
        capacity=24,
        base_distance_m=16,
        fence_distance_m=50,
        surface="clay",
        spectator_seats=0,
        floodlit=False,
        scoreboard=False,
        bat_sets=12,
        glove_pairs=12,
        helmet_sets=12,
        balls_available=12,
    )
    assert [d["code"] for d in softball.list_diamonds(seeded, kind="youth")] == ["SB2"]
    with pytest.raises(MoorwiseError) as exc:
        make_diamond(seeded)
    assert exc.value.code == "duplicate_softball_code"


def test_diamond_validation(seeded: sqlite3.Connection) -> None:
    for kwargs, code in [
        ({"kind": "indoor"}, "invalid_choice"),
        ({"surface": "sand"}, "invalid_choice"),
        # Capacity, bases and fence sit in per-kind ranges.
        ({"capacity": 19}, "invalid_softball_capacity"),
        ({"capacity": 37}, "invalid_softball_capacity"),
        ({"capacity": True}, "invalid_softball_capacity"),
        ({"base_distance_m": 19}, "invalid_softball_base_distance_m"),
        ({"base_distance_m": 23}, "invalid_softball_base_distance_m"),
        ({"fence_distance_m": 70}, "invalid_softball_fence_distance_m"),
        ({"fence_distance_m": 91}, "invalid_softball_fence_distance_m"),
        (
            {"kind": "youth", "capacity": 24, "base_distance_m": 18, "fence_distance_m": 50},
            "invalid_softball_base_distance_m",
        ),
        (
            {"kind": "fast-pitch", "capacity": 30, "base_distance_m": 18, "fence_distance_m": 71},
            "invalid_softball_fence_distance_m",
        ),
        ({"spectator_seats": 1001}, "invalid_softball_spectator_seats"),
        ({"floodlit": 1}, "invalid_softball_floodlit"),
        ({"scoreboard": 1}, "invalid_softball_scoreboard"),
        ({"backstop": 1}, "invalid_softball_backstop"),
        ({"dugouts": 3}, "invalid_softball_dugouts"),
        ({"bat_sets": 37}, "invalid_softball_bat_sets"),
        ({"glove_pairs": True}, "invalid_softball_glove_pairs"),
        ({"helmet_sets": 37}, "invalid_softball_helmet_sets"),
        ({"balls_available": 37}, "invalid_softball_balls_available"),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            make_diamond(seeded, **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code
    # Boundaries are allowed: smallest youth diamond.
    diamond = make_diamond(
        seeded,
        kind="youth",
        capacity=12,
        base_distance_m=15,
        fence_distance_m=40,
        spectator_seats=0,
        dugouts=0,
        bat_sets=12,
        glove_pairs=12,
        helmet_sets=12,
        balls_available=0,
    )
    assert diamond["capacity"] == 12


def test_booking_gates(seeded: sqlite3.Connection) -> None:
    make_diamond(seeded)
    make_diamond(
        seeded,
        code="SB2",
        kind="youth",
        capacity=24,
        base_distance_m=16,
        fence_distance_m=50,
        surface="clay",
        floodlit=False,
        scoreboard=False,
        backstop=False,
        dugouts=1,
        bat_sets=12,
        glove_pairs=12,
        helmet_sets=12,
        balls_available=12,
    )
    for kwargs, code in [
        ({"players": 19}, "invalid_softball_players"),
        ({"players": True}, "invalid_softball_players"),
        ({"format": "nine-a-side", "players": 17}, "invalid_softball_players"),
        (
            {"format": "batting-practice", "purpose": "practice", "players": 1},
            "invalid_softball_players",
        ),
        ({"format": "eleven-a-side"}, "invalid_choice"),
        ({"purpose": "league"}, "invalid_choice"),
        ({"division": "coed"}, "invalid_choice"),
        ({"level": "pro"}, "invalid_choice"),
        ({"ball_size": "10-inch"}, "invalid_choice"),
        ({"format": "batting-practice"}, "softball_batting_practice_not_competitive"),
        (
            {"format": "batting-practice", "purpose": "tournament"},
            "softball_batting_practice_not_competitive",
        ),
        ({"purpose": "coaching"}, "softball_coaching_needs_coach"),
        ({"level": "advanced"}, "softball_advanced_needs_instructor"),
        ({"umpire": ""}, "softball_match_needs_umpire"),
        ({"purpose": "tournament"}, "softball_tournament_needs_scorekeeper"),
        (
            {"purpose": "tournament", "scorekeeper": "Uma Umpire"},
            "softball_scorekeeper_is_umpire",
        ),
        (
            {"purpose": "tournament", "scorekeeper": "Sue Score", "level": "beginner"},
            "softball_beginner_tournament",
        ),
        ({"innings": 6}, "invalid_softball_innings"),
        ({"innings": 9}, "invalid_softball_innings"),
        ({"coach": "x" * 121}, "invalid_softball_coach"),
        ({"umpire": "x" * 121}, "invalid_softball_umpire"),
        ({"scorekeeper": "x" * 121}, "invalid_softball_scorekeeper"),
        ({"youngest_age": 7}, "softball_too_young"),
        ({"youngest_age": 10, "ball_size": "11-inch"}, "softball_junior_needs_coach"),
        ({"youngest_age": 121}, "invalid_softball_youngest_age"),
        ({"division": "junior"}, "softball_junior_division_age"),
        (
            {"division": "junior", "youngest_age": 18},
            "softball_junior_division_age",
        ),
        (
            {"youngest_age": 10, "coach": "Sam Coach"},
            "softball_junior_ball_size",
        ),
        (
            {"youngest_age": 12, "ball_size": "11-inch"},
            "softball_adult_ball_size",
        ),
        ({"wind_knots": 61}, "invalid_softball_wind_knots"),
        ({"balls_used": 0}, "invalid_softball_balls_used"),
        ({"balls_used": 2}, "softball_match_needs_balls"),
        ({"helmets_used": 1}, "softball_match_needs_helmets"),
        ({"bats_used": 21}, "invalid_softball_bats_used"),
        ({"gloves_used": 21}, "invalid_softball_gloves_used"),
        ({"helmets_used": 21}, "invalid_softball_helmets_used"),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            book(seeded, "2027-03-01T17:00", "2027-03-01T19:00", **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code
    assert softball.list_bookings(seeded) == []
    # A competitive window holds its innings plus breaks:
    # seven innings need 120 minutes for a match, 130 for a
    # tournament, five innings 90 for a match.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:59")
    assert exc.value.code == "softball_window_too_short"
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T17:00",
            "2027-03-01T19:09",
            purpose="tournament",
            scorekeeper="Sue Score",
        )
    assert exc.value.code == "softball_window_too_short"
    # Format held to the diamond built.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T19:00", format="nine-a-side", players=18)
    assert exc.value.code == "softball_format_diamond_mismatch"
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T17:00",
            "2027-03-01T19:00",
            diamond_id=2,
            division="women",
            ball_size="11-inch",
        )
    assert exc.value.code == "softball_format_diamond_mismatch"
    # Ball size held to the diamond.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T19:00", ball_size="11-inch")
    assert exc.value.code == "softball_ball_size_mismatch"
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T17:00",
            "2027-03-01T18:30",
            diamond_id=2,
            format="nine-a-side",
            players=18,
            division="women",
            innings=5,
        )
    assert exc.value.code == "softball_ball_size_mismatch"
    # Mixed is the slow-pitch game.
    make_diamond(
        seeded,
        code="SB3",
        kind="fast-pitch",
        capacity=30,
        base_distance_m=18,
        fence_distance_m=65,
        surface="turf",
    )
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T17:00",
            "2027-03-01T19:00",
            diamond_id=3,
            format="nine-a-side",
            players=18,
        )
    assert exc.value.code == "softball_mixed_needs_slow_pitch"
    # A competitive game needs a backstop and two dugouts; a
    # tournament needs a scoreboard.
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T17:00",
            "2027-03-01T18:30",
            diamond_id=2,
            format="nine-a-side",
            players=18,
            division="junior",
            coach="Sam Coach",
            youngest_age=10,
            ball_size="11-inch",
            innings=5,
        )
    assert exc.value.code == "softball_match_needs_backstop"
    make_diamond(
        seeded,
        code="SB4",
        kind="youth",
        capacity=24,
        base_distance_m=16,
        fence_distance_m=50,
        scoreboard=False,
        dugouts=1,
        bat_sets=12,
        glove_pairs=12,
        helmet_sets=12,
        balls_available=12,
    )
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T17:00",
            "2027-03-01T18:30",
            diamond_id=4,
            format="nine-a-side",
            players=18,
            division="junior",
            coach="Sam Coach",
            youngest_age=10,
            ball_size="11-inch",
            innings=5,
        )
    assert exc.value.code == "softball_match_needs_dugouts"
    make_diamond(
        seeded,
        code="SB5",
        kind="youth",
        capacity=24,
        base_distance_m=16,
        fence_distance_m=50,
        scoreboard=False,
        bat_sets=12,
        glove_pairs=12,
        helmet_sets=12,
        balls_available=12,
    )
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T17:00",
            "2027-03-01T18:40",
            diamond_id=5,
            format="nine-a-side",
            players=18,
            purpose="tournament",
            scorekeeper="Sue Score",
            division="junior",
            coach="Sam Coach",
            youngest_age=10,
            ball_size="11-inch",
            innings=5,
        )
    assert exc.value.code == "softball_tournament_needs_scoreboard"
    # Past the wind limit fly balls will not stay fair.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T19:00", wind_knots=26)
    assert exc.value.code == "softball_wind_too_strong"
    # An unlit diamond closes at 19:00.
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T18:00",
            "2027-03-01T19:30",
            diamond_id=2,
            format="batting-practice",
            purpose="practice",
            players=6,
            division="women",
            ball_size="11-inch",
            bats_used=2,
            gloves_used=6,
            helmets_used=2,
            balls_used=6,
        )
    assert exc.value.code == "softball_diamond_not_floodlit"
    assert softball.list_bookings(seeded) == []
    # Inventory gates: bats, gloves, helmets, balls.
    make_diamond(
        seeded,
        code="SB6",
        bat_sets=2,
        glove_pairs=2,
        helmet_sets=2,
        balls_available=3,
    )
    for kwargs, code in [
        ({"bats_used": 4}, "softball_bats_exceed_diamond"),
        ({"bats_used": 2, "gloves_used": 10}, "softball_gloves_exceed_diamond"),
        (
            {"bats_used": 2, "gloves_used": 2, "helmets_used": 4},
            "softball_helmets_exceed_diamond",
        ),
        (
            {"bats_used": 2, "gloves_used": 2, "helmets_used": 2, "balls_used": 6},
            "softball_balls_exceed_diamond",
        ),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            book(seeded, "2027-03-01T17:00", "2027-03-01T19:00", diamond_id=6, **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code
    # Exactly the wind limit, exactly the match window, a
    # tournament refereed and scored.
    booking = book(
        seeded,
        "2027-03-01T17:00",
        "2027-03-01T19:10",
        purpose="tournament",
        scorekeeper="Sue Score",
        wind_knots=25,
    )
    assert booking["guests"] == 20
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T18:00", "2027-03-01T20:00")
    assert exc.value.code == "softball_diamond_occupied"
    # Adjacent window does not clash; five innings in ninety
    # minutes; a junior coached on the youth diamond.
    book(seeded, "2027-03-01T19:10", "2027-03-01T20:40", innings=5)
    book(
        seeded,
        "2027-03-01T17:00",
        "2027-03-01T18:30",
        diamond_id=5,
        format="nine-a-side",
        players=18,
        division="junior",
        coach="Sam Coach",
        youngest_age=10,
        ball_size="11-inch",
        innings=5,
        bats_used=4,
        gloves_used=9,
        helmets_used=4,
        balls_used=6,
    )
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-02T17:00", "2027-03-02T21:01")
    assert exc.value.code == "softball_booking_too_long"
    # Exactly four hours is allowed.
    book(seeded, "2027-03-02T17:00", "2027-03-02T21:00")


def test_invoice_deposit_and_report(seeded: sqlite3.Connection) -> None:
    make_diamond(seeded)
    booking = book(seeded, "2027-03-01T17:00", "2027-03-01T18:30", innings=5)
    assert booking["bat_cents"] == 400
    assert booking["glove_cents"] == 300
    assert booking["helmet_cents"] == 250
    assert booking["ball_cents"] == 150
    softball.transition_booking(seeded, ACTOR, 1, "completed")
    invoice = softball.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    # 1.5h bills 2 started hours at 3000, 4 bats at 400,
    # 10 gloves at 300, 4 helmets at 250, 6 balls at 150.
    assert invoice["total_cents"] == 6000 + 1600 + 3000 + 1000 + 900
    with pytest.raises(MoorwiseError) as exc:
        softball.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    assert exc.value.code == "softball_booking_already_invoiced"
    softball.settle_deposit(seeded, ACTOR, 1, "forfeited")
    report = softball.softball_report(seeded)
    assert report["diamonds"] == 1
    assert report["diamonds_by_kind"] == {"slow-pitch": 1, "fast-pitch": 0, "youth": 0}
    assert report["diamonds_by_surface"] == {"grass": 1, "turf": 0, "clay": 0}
    assert report["floodlit_diamonds"] == 1
    assert report["scoreboard_diamonds"] == 1
    assert report["spectator_seats"] == 500
    assert report["dugouts"] == 2
    assert report["bat_sets"] == 24
    assert report["glove_pairs"] == 24
    assert report["helmet_sets"] == 24
    assert report["balls_available"] == 36
    assert report["players"] == 20
    assert report["bats_used"] == 4
    assert report["gloves_used"] == 10
    assert report["helmets_used"] == 4
    assert report["balls_used"] == 6
    assert report["bookings_by_format"] == {
        "ten-a-side": 1,
        "nine-a-side": 0,
        "batting-practice": 0,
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
        "intermediate": 0,
        "advanced": 0,
        "all-levels": 1,
    }
    assert report["bookings_by_ball_size"] == {"11-inch": 0, "12-inch": 1}
    assert report["deposits_forfeited_cents"] == 5000


def test_cancelled_deposit_rules(seeded: sqlite3.Connection) -> None:
    make_diamond(seeded)
    book(seeded, "2027-03-01T17:00", "2027-03-01T19:00")
    softball.transition_booking(seeded, ACTOR, 1, "cancelled")
    with pytest.raises(MoorwiseError) as exc:
        softball.settle_deposit(seeded, ACTOR, 1, "forfeited")
    assert exc.value.code == "softball_deposit_forfeit_needs_completed"
    softball.settle_deposit(seeded, ACTOR, 1, "returned")
    with pytest.raises(MoorwiseError) as exc:
        softball.settle_deposit(seeded, ACTOR, 1, "returned")
    assert exc.value.code == "softball_deposit_already_settled"
    # The cancelled window is free again; batting practice
    # with no hire beyond one ball invoices hour plus ball.
    booking = softball.book_diamond(
        seeded,
        ACTOR,
        diamond_id=1,
        customer_id=1,
        starts_at="2027-03-01T17:00",
        ends_at="2027-03-01T18:00",
        players=2,
        format="batting-practice",
        purpose="practice",
        division="women",
        balls_used=1,
    )
    assert booking["id"] == 2
    softball.transition_booking(seeded, ACTOR, 2, "completed")
    invoice = softball.invoice_booking(seeded, ACTOR, booking_id=2, due_date="2027-03-15")
    assert invoice["total_cents"] == 3000 + 150


def test_diamond_status_guard(seeded: sqlite3.Connection) -> None:
    make_diamond(seeded)
    book(seeded, "2999-03-01T17:00", "2999-03-01T19:00")
    with pytest.raises(MoorwiseError) as exc:
        softball.set_diamond_status(seeded, ACTOR, 1, "maintenance")
    assert exc.value.code == "softball_diamond_has_future_bookings"
    softball.transition_booking(seeded, ACTOR, 1, "cancelled")
    assert softball.set_diamond_status(seeded, ACTOR, 1, "maintenance")["status"] == "maintenance"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2999-03-02T17:00", "2999-03-02T19:00")
    assert exc.value.code == "softball_diamond_not_available"
