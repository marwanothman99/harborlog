import sqlite3

import pytest

from harborlog import baseball
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def make_diamond(
    conn: sqlite3.Connection,
    code: str = "BB1",
    kind: str = "regulation",
    capacity: int = 36,
    base_distance_m: int = 27,
    mound_distance_m: int = 18,
    fence_distance_m: int = 110,
    surface: str = "grass",
    spectator_seats: int = 1000,
    floodlit: bool = True,
    scoreboard: bool = True,
    backstop: bool = True,
    dugouts: int = 2,
    bullpens: int = 2,
    batting_cages: int = 2,
    bat_sets: int = 24,
    glove_pairs: int = 24,
    helmet_sets: int = 24,
    catcher_kits: int = 4,
    pitching_machines: int = 2,
    balls_available: int = 48,
) -> dict[str, object]:
    return baseball.create_diamond(
        conn,
        ACTOR,
        code=code,
        name="Harbour baseball diamond",
        kind=kind,
        capacity=capacity,
        base_distance_m=base_distance_m,
        mound_distance_m=mound_distance_m,
        fence_distance_m=fence_distance_m,
        surface=surface,
        spectator_seats=spectator_seats,
        floodlit=floodlit,
        scoreboard=scoreboard,
        backstop=backstop,
        dugouts=dugouts,
        bullpens=bullpens,
        batting_cages=batting_cages,
        bat_sets=bat_sets,
        glove_pairs=glove_pairs,
        helmet_sets=helmet_sets,
        catcher_kits=catcher_kits,
        pitching_machines=pitching_machines,
        balls_available=balls_available,
        hourly_cents=4000,
        deposit_cents=6000,
        bat_cents=500,
        glove_cents=300,
        helmet_cents=250,
        catcher_cents=900,
        ball_cents=200,
        machine_cents=1500,
    )


def youth_diamond(
    conn: sqlite3.Connection, code: str = "BB2", **overrides: object
) -> dict[str, object]:
    kwargs: dict[str, object] = {
        "code": code,
        "kind": "youth",
        "capacity": 24,
        "base_distance_m": 18,
        "mound_distance_m": 14,
        "fence_distance_m": 65,
        "surface": "clay",
        "spectator_seats": 100,
        "floodlit": False,
        "scoreboard": False,
        "backstop": False,
        "dugouts": 1,
        "bullpens": 0,
        "batting_cages": 0,
        "bat_sets": 12,
        "glove_pairs": 12,
        "helmet_sets": 12,
        "catcher_kits": 2,
        "pitching_machines": 0,
        "balls_available": 24,
    }
    kwargs.update(overrides)
    return make_diamond(conn, **kwargs)  # type: ignore[arg-type]


def book(
    conn: sqlite3.Connection,
    starts: str,
    ends: str,
    players: int = 20,
    diamond_id: int = 1,
    format: str = "nine-a-side",
    purpose: str = "match",
    division: str = "men",
    level: str = "all-levels",
    coach: str = "",
    umpire: str = "Uma Umpire",
    base_umpire: str = "",
    innings: int = 9,
    youngest_age: int = 0,
    pitch_limit: int = 0,
    bat_material: str = "wood",
    designated_hitter: bool = False,
    mercy_rule_runs: int = 0,
    wind_knots: int = 0,
    bats_used: int = 4,
    gloves_used: int = 10,
    helmets_used: int = 4,
    catcher_kits_used: int = 2,
    balls_used: int = 12,
    machines_used: int = 0,
) -> dict[str, object]:
    return baseball.book_diamond(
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
        base_umpire=base_umpire,
        innings=innings,
        youngest_age=youngest_age,
        pitch_limit=pitch_limit,
        bat_material=bat_material,
        designated_hitter=designated_hitter,
        mercy_rule_runs=mercy_rule_runs,
        wind_knots=wind_knots,
        bats_used=bats_used,
        gloves_used=gloves_used,
        helmets_used=helmets_used,
        catcher_kits_used=catcher_kits_used,
        balls_used=balls_used,
        machines_used=machines_used,
    )


def test_diamond_crud_and_duplicate_code(seeded: sqlite3.Connection) -> None:
    diamond = make_diamond(seeded)
    assert diamond["kind"] == "regulation"
    assert diamond["base_distance_m"] == 27
    assert diamond["mound_distance_m"] == 18
    assert diamond["fence_distance_m"] == 110
    assert baseball.get_diamond(seeded, 1)["code"] == "BB1"
    youth_diamond(seeded)
    assert [d["code"] for d in baseball.list_diamonds(seeded, kind="youth")] == ["BB2"]
    with pytest.raises(MoorwiseError) as exc:
        make_diamond(seeded)
    assert exc.value.code == "duplicate_baseball_code"


def test_diamond_validation(seeded: sqlite3.Connection) -> None:
    for kwargs, code in [
        ({"kind": "indoor"}, "invalid_choice"),
        ({"surface": "sand"}, "invalid_choice"),
        # Capacity, bases, mound and fence sit in per-kind ranges.
        ({"capacity": 32}, "invalid_baseball_capacity"),
        ({"capacity": 45}, "invalid_baseball_capacity"),
        ({"capacity": True}, "invalid_baseball_capacity"),
        ({"base_distance_m": 26}, "invalid_baseball_base_distance_m"),
        ({"base_distance_m": 29}, "invalid_baseball_base_distance_m"),
        ({"mound_distance_m": 17}, "invalid_baseball_mound_distance_m"),
        ({"mound_distance_m": 20}, "invalid_baseball_mound_distance_m"),
        ({"fence_distance_m": 90}, "invalid_baseball_fence_distance_m"),
        ({"fence_distance_m": 126}, "invalid_baseball_fence_distance_m"),
        (
            {
                "kind": "youth",
                "capacity": 24,
                "base_distance_m": 20,
                "mound_distance_m": 14,
                "fence_distance_m": 65,
            },
            "invalid_baseball_base_distance_m",
        ),
        (
            {
                "kind": "intermediate",
                "capacity": 32,
                "base_distance_m": 22,
                "mound_distance_m": 16,
                "fence_distance_m": 91,
            },
            "invalid_baseball_fence_distance_m",
        ),
        ({"spectator_seats": 2001}, "invalid_baseball_spectator_seats"),
        ({"floodlit": 1}, "invalid_baseball_floodlit"),
        ({"scoreboard": 1}, "invalid_baseball_scoreboard"),
        ({"backstop": 1}, "invalid_baseball_backstop"),
        ({"dugouts": 3}, "invalid_baseball_dugouts"),
        ({"bullpens": 3}, "invalid_baseball_bullpens"),
        ({"batting_cages": 5}, "invalid_baseball_batting_cages"),
        ({"bat_sets": 37}, "invalid_baseball_bat_sets"),
        ({"glove_pairs": True}, "invalid_baseball_glove_pairs"),
        ({"helmet_sets": 37}, "invalid_baseball_helmet_sets"),
        ({"catcher_kits": 5}, "invalid_baseball_catcher_kits"),
        ({"pitching_machines": 3}, "invalid_baseball_pitching_machines"),
        ({"balls_available": 49}, "invalid_baseball_balls_available"),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            make_diamond(seeded, **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code
    # Boundaries are allowed: smallest youth diamond.
    diamond = youth_diamond(
        seeded,
        capacity=18,
        base_distance_m=18,
        mound_distance_m=13,
        fence_distance_m=55,
        spectator_seats=0,
        dugouts=0,
        bat_sets=18,
        glove_pairs=18,
        helmet_sets=18,
        catcher_kits=0,
        balls_available=0,
    )
    assert diamond["capacity"] == 18


def test_booking_gates(seeded: sqlite3.Connection) -> None:
    make_diamond(seeded)
    youth_diamond(seeded)
    for kwargs, code in [
        ({"players": 17}, "invalid_baseball_players"),
        ({"players": True}, "invalid_baseball_players"),
        (
            {"format": "batting-practice", "purpose": "practice", "players": 1},
            "invalid_baseball_players",
        ),
        (
            {"format": "pitching-practice", "purpose": "practice", "players": 1},
            "invalid_baseball_players",
        ),
        ({"format": "ten-a-side"}, "invalid_choice"),
        ({"purpose": "league"}, "invalid_choice"),
        ({"division": "coed"}, "invalid_choice"),
        ({"level": "pro"}, "invalid_choice"),
        ({"bat_material": "carbon"}, "invalid_choice"),
        ({"format": "batting-practice"}, "baseball_practice_not_competitive"),
        (
            {"format": "pitching-practice", "purpose": "tournament"},
            "baseball_practice_not_competitive",
        ),
        ({"purpose": "coaching"}, "baseball_coaching_needs_coach"),
        ({"level": "advanced"}, "baseball_advanced_needs_instructor"),
        ({"umpire": ""}, "baseball_match_needs_umpire"),
        ({"purpose": "tournament"}, "baseball_tournament_needs_base_umpire"),
        (
            {"purpose": "tournament", "base_umpire": "uma umpire"},
            "baseball_base_umpire_is_umpire",
        ),
        (
            {"purpose": "tournament", "base_umpire": "Bea Base", "level": "beginner"},
            "baseball_beginner_tournament",
        ),
        ({"innings": 8}, "invalid_baseball_innings"),
        ({"innings": 10}, "invalid_baseball_innings"),
        ({"coach": "x" * 121}, "invalid_baseball_coach"),
        ({"umpire": "x" * 121}, "invalid_baseball_umpire"),
        ({"base_umpire": "x" * 121}, "invalid_baseball_base_umpire"),
        ({"youngest_age": 7}, "baseball_too_young"),
        ({"youngest_age": 10}, "baseball_junior_needs_coach"),
        ({"youngest_age": 121}, "invalid_baseball_youngest_age"),
        ({"division": "junior"}, "baseball_junior_division_age"),
        (
            {"division": "junior", "youngest_age": 18},
            "baseball_junior_division_age",
        ),
        # A junior pitcher declares an age-held pitch limit.
        (
            {"youngest_age": 10, "coach": "Sam Coach"},
            "baseball_pitch_limit",
        ),
        (
            {"youngest_age": 10, "coach": "Sam Coach", "pitch_limit": 76},
            "baseball_pitch_limit",
        ),
        (
            {"youngest_age": 15, "pitch_limit": 96},
            "baseball_pitch_limit",
        ),
        ({"pitch_limit": 121}, "invalid_baseball_pitch_limit"),
        ({"designated_hitter": 1}, "invalid_baseball_designated_hitter"),
        (
            {"purpose": "practice", "designated_hitter": True},
            "baseball_designated_hitter_not_competitive",
        ),
        ({"mercy_rule_runs": 9}, "invalid_baseball_mercy_rule_runs"),
        ({"mercy_rule_runs": 16}, "invalid_baseball_mercy_rule_runs"),
        (
            {"purpose": "practice", "mercy_rule_runs": 10},
            "baseball_mercy_rule_not_competitive",
        ),
        ({"wind_knots": 61}, "invalid_baseball_wind_knots"),
        ({"balls_used": 0}, "invalid_baseball_balls_used"),
        ({"balls_used": 5}, "baseball_match_needs_balls"),
        (
            {"purpose": "tournament", "base_umpire": "Bea Base", "balls_used": 11},
            "baseball_tournament_needs_balls",
        ),
        ({"helmets_used": 1}, "baseball_match_needs_helmets"),
        ({"catcher_kits_used": 1}, "baseball_match_needs_catcher_kits"),
        ({"catcher_kits_used": 5}, "invalid_baseball_catcher_kits_used"),
        ({"machines_used": 3}, "invalid_baseball_machines_used"),
        ({"machines_used": 1}, "baseball_machine_needs_batting_practice"),
        ({"bats_used": 21}, "invalid_baseball_bats_used"),
        ({"gloves_used": 21}, "invalid_baseball_gloves_used"),
        ({"helmets_used": 21}, "invalid_baseball_helmets_used"),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            book(seeded, "2027-03-01T17:00", "2027-03-01T20:20", **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code
    assert baseball.list_bookings(seeded) == []
    # A competitive window holds its innings plus breaks: nine
    # innings need 200 minutes for a match, 210 for a tournament.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T20:19")
    assert exc.value.code == "baseball_window_too_short"
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T17:00",
            "2027-03-01T20:29",
            purpose="tournament",
            base_umpire="Bea Base",
        )
    assert exc.value.code == "baseball_window_too_short"
    # Division and innings held to the diamond built.
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T17:00",
            "2027-03-01T20:20",
            division="junior",
            youngest_age=15,
            pitch_limit=95,
        )
    assert exc.value.code == "baseball_junior_needs_smaller_diamond"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T20:20", innings=7)
    assert exc.value.code == "baseball_innings_diamond_mismatch"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T20:20", bat_material="aluminium")
    assert exc.value.code == "baseball_regulation_needs_wood_bats"
    # The youth diamond hosts juniors only, over six innings,
    # with no designated hitter.
    youth_game = {
        "diamond_id": 2,
        "players": 18,
        "division": "junior",
        "coach": "Sam Coach",
        "youngest_age": 10,
        "pitch_limit": 75,
        "innings": 6,
        "bat_material": "aluminium",
        "bats_used": 4,
        "gloves_used": 9,
        "helmets_used": 4,
        "catcher_kits_used": 2,
        "balls_used": 6,
    }
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T14:00",
            "2027-03-01T16:20",
            **{**youth_game, "division": "men", "youngest_age": 0, "pitch_limit": 0},  # type: ignore[arg-type]
        )
    assert exc.value.code == "baseball_youth_needs_junior_division"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T14:00", "2027-03-01T16:40", **{**youth_game, "innings": 7})  # type: ignore[arg-type]
    assert exc.value.code == "baseball_innings_diamond_mismatch"
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T14:00",
            "2027-03-01T16:20",
            **{**youth_game, "designated_hitter": True},  # type: ignore[arg-type]
        )
    assert exc.value.code == "baseball_designated_hitter_needs_bigger_diamond"
    # A competitive game needs a backstop and two dugouts; a
    # tournament needs a scoreboard and a bullpen.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T14:00", "2027-03-01T16:20", **youth_game)  # type: ignore[arg-type]
    assert exc.value.code == "baseball_match_needs_backstop"
    youth_diamond(seeded, code="BB3", backstop=True, dugouts=1)
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T14:00", "2027-03-01T16:20", **{**youth_game, "diamond_id": 3})  # type: ignore[arg-type]
    assert exc.value.code == "baseball_match_needs_dugouts"
    youth_diamond(seeded, code="BB4", backstop=True, dugouts=2)
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T14:00",
            "2027-03-01T16:30",
            **{
                **youth_game,
                "diamond_id": 4,
                "purpose": "tournament",
                "base_umpire": "Bea Base",
                "balls_used": 12,
            },  # type: ignore[arg-type]
        )
    assert exc.value.code == "baseball_tournament_needs_bullpen"
    youth_diamond(seeded, code="BB5", backstop=True, dugouts=2, bullpens=1)
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T14:00",
            "2027-03-01T16:30",
            **{
                **youth_game,
                "diamond_id": 5,
                "purpose": "tournament",
                "base_umpire": "Bea Base",
                "balls_used": 12,
            },  # type: ignore[arg-type]
        )
    assert exc.value.code == "baseball_tournament_needs_scoreboard"
    # Pitching practice needs a bullpen; a machine needs a cage.
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T14:00",
            "2027-03-01T15:00",
            diamond_id=2,
            players=4,
            format="pitching-practice",
            purpose="coaching",
            division="junior",
            coach="Sam Coach",
            youngest_age=10,
            pitch_limit=50,
            innings=6,
            bats_used=0,
            gloves_used=4,
            helmets_used=0,
            catcher_kits_used=1,
            balls_used=12,
        )
    assert exc.value.code == "baseball_pitching_practice_needs_bullpen"
    make_diamond(seeded, code="BB6", batting_cages=1)
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T14:00",
            "2027-03-01T15:00",
            diamond_id=6,
            players=6,
            format="batting-practice",
            purpose="practice",
            bats_used=2,
            gloves_used=0,
            helmets_used=2,
            catcher_kits_used=0,
            balls_used=12,
            machines_used=2,
        )
    assert exc.value.code == "baseball_machines_exceed_cages"
    # An intermediate tournament refuses aluminium bats.
    make_diamond(
        seeded,
        code="BB7",
        kind="intermediate",
        capacity=28,
        base_distance_m=22,
        mound_distance_m=16,
        fence_distance_m=80,
    )
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T17:00",
            "2027-03-01T19:50",
            diamond_id=7,
            purpose="tournament",
            base_umpire="Bea Base",
            innings=7,
            bat_material="aluminium",
        )
    assert exc.value.code == "baseball_tournament_bat_material"
    # Past the wind limit fly balls will not stay fair.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T20:20", wind_knots=26)
    assert exc.value.code == "baseball_wind_too_strong"
    # An unlit diamond closes at 19:00.
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T18:00",
            "2027-03-01T19:30",
            diamond_id=2,
            players=6,
            format="batting-practice",
            purpose="practice",
            division="junior",
            coach="Sam Coach",
            youngest_age=10,
            pitch_limit=50,
            innings=6,
            bats_used=2,
            gloves_used=6,
            helmets_used=2,
            catcher_kits_used=0,
            balls_used=6,
        )
    assert exc.value.code == "baseball_diamond_not_floodlit"
    assert baseball.list_bookings(seeded) == []
    # Inventory gates: bats, gloves, helmets, catcher kits,
    # balls and machines.
    make_diamond(
        seeded,
        code="BB8",
        bat_sets=2,
        glove_pairs=2,
        helmet_sets=2,
        catcher_kits=2,
        pitching_machines=1,
        balls_available=12,
    )
    for kwargs, code in [
        ({"bats_used": 4}, "baseball_bats_exceed_diamond"),
        ({"bats_used": 2, "gloves_used": 10}, "baseball_gloves_exceed_diamond"),
        (
            {"bats_used": 2, "gloves_used": 2, "helmets_used": 4},
            "baseball_helmets_exceed_diamond",
        ),
        (
            {"bats_used": 2, "gloves_used": 2, "helmets_used": 2, "catcher_kits_used": 4},
            "baseball_catcher_kits_exceed_diamond",
        ),
        (
            {
                "bats_used": 2,
                "gloves_used": 2,
                "helmets_used": 2,
                "catcher_kits_used": 2,
                "balls_used": 13,
            },
            "baseball_balls_exceed_diamond",
        ),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            book(seeded, "2027-03-01T17:00", "2027-03-01T20:20", diamond_id=8, **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T14:00",
            "2027-03-01T15:00",
            diamond_id=8,
            players=6,
            format="batting-practice",
            purpose="practice",
            bats_used=2,
            gloves_used=0,
            helmets_used=2,
            catcher_kits_used=0,
            balls_used=12,
            machines_used=2,
        )
    assert exc.value.code == "baseball_machines_exceed_diamond"
    # Exactly the wind limit, exactly the tournament window, a
    # designated hitter and a mercy rule declared.
    booking = book(
        seeded,
        "2027-03-01T17:00",
        "2027-03-01T20:30",
        purpose="tournament",
        base_umpire="Bea Base",
        designated_hitter=True,
        mercy_rule_runs=10,
        wind_knots=25,
    )
    assert booking["guests"] == 20
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T18:00", "2027-03-01T21:20")
    assert exc.value.code == "baseball_diamond_occupied"
    # Adjacent window does not clash; a youth game on the
    # fitted youth diamond; batting practice with a machine.
    book(seeded, "2027-03-01T20:30", "2027-03-01T23:50")
    youth_diamond(seeded, code="BB9", backstop=True, dugouts=2, bullpens=1, scoreboard=True)
    book(seeded, "2027-03-01T14:00", "2027-03-01T16:20", **{**youth_game, "diamond_id": 9})  # type: ignore[arg-type]
    book(
        seeded,
        "2027-03-02T14:00",
        "2027-03-02T15:00",
        players=6,
        format="batting-practice",
        purpose="coaching",
        coach="Sam Coach",
        bats_used=2,
        gloves_used=0,
        helmets_used=2,
        catcher_kits_used=0,
        balls_used=12,
        machines_used=1,
    )
    book(
        seeded,
        "2027-03-02T15:00",
        "2027-03-02T16:00",
        players=4,
        format="pitching-practice",
        purpose="coaching",
        coach="Sam Coach",
        bats_used=0,
        gloves_used=4,
        helmets_used=0,
        catcher_kits_used=1,
        balls_used=12,
    )
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-03T17:00", "2027-03-03T22:01")
    assert exc.value.code == "baseball_booking_too_long"
    # Exactly five hours is allowed.
    book(seeded, "2027-03-03T17:00", "2027-03-03T22:00")


def test_invoice_deposit_and_report(seeded: sqlite3.Connection) -> None:
    make_diamond(seeded)
    booking = book(seeded, "2027-03-01T17:00", "2027-03-01T20:30")
    assert booking["bat_cents"] == 500
    assert booking["glove_cents"] == 300
    assert booking["helmet_cents"] == 250
    assert booking["catcher_cents"] == 900
    assert booking["ball_cents"] == 200
    assert booking["machine_cents"] == 1500
    baseball.transition_booking(seeded, ACTOR, 1, "completed")
    invoice = baseball.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    # 3.5h bills 4 started hours at 4000, 4 bats at 500,
    # 10 gloves at 300, 4 helmets at 250, 2 catcher kits at
    # 900 and 12 balls at 200.
    assert invoice["total_cents"] == 16000 + 2000 + 3000 + 1000 + 1800 + 2400
    with pytest.raises(MoorwiseError) as exc:
        baseball.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    assert exc.value.code == "baseball_booking_already_invoiced"
    baseball.settle_deposit(seeded, ACTOR, 1, "forfeited")
    report = baseball.baseball_report(seeded)
    assert report["diamonds"] == 1
    assert report["diamonds_by_kind"] == {"regulation": 1, "intermediate": 0, "youth": 0}
    assert report["diamonds_by_surface"] == {"grass": 1, "turf": 0, "clay": 0}
    assert report["floodlit_diamonds"] == 1
    assert report["scoreboard_diamonds"] == 1
    assert report["backstop_diamonds"] == 1
    assert report["spectator_seats"] == 1000
    assert report["dugouts"] == 2
    assert report["bullpens"] == 2
    assert report["batting_cages"] == 2
    assert report["bat_sets"] == 24
    assert report["glove_pairs"] == 24
    assert report["helmet_sets"] == 24
    assert report["catcher_kits"] == 4
    assert report["pitching_machines"] == 2
    assert report["balls_available"] == 48
    assert report["players"] == 20
    assert report["bats_used"] == 4
    assert report["gloves_used"] == 10
    assert report["helmets_used"] == 4
    assert report["catcher_kits_used"] == 2
    assert report["balls_used"] == 12
    assert report["machines_used"] == 0
    assert report["bookings_by_format"] == {
        "nine-a-side": 1,
        "batting-practice": 0,
        "pitching-practice": 0,
    }
    assert report["bookings_by_purpose"] == {
        "match": 1,
        "practice": 0,
        "coaching": 0,
        "tournament": 0,
    }
    assert report["bookings_by_division"] == {
        "men": 1,
        "women": 0,
        "mixed": 0,
        "junior": 0,
    }
    assert report["bookings_by_level"] == {
        "beginner": 0,
        "intermediate": 0,
        "advanced": 0,
        "all-levels": 1,
    }
    assert report["bookings_by_bat_material"] == {"wood": 1, "composite": 0, "aluminium": 0}
    assert report["deposits_forfeited_cents"] == 6000


def test_cancelled_deposit_rules(seeded: sqlite3.Connection) -> None:
    make_diamond(seeded)
    book(seeded, "2027-03-01T17:00", "2027-03-01T20:20")
    baseball.transition_booking(seeded, ACTOR, 1, "cancelled")
    with pytest.raises(MoorwiseError) as exc:
        baseball.settle_deposit(seeded, ACTOR, 1, "forfeited")
    assert exc.value.code == "baseball_deposit_forfeit_needs_completed"
    baseball.settle_deposit(seeded, ACTOR, 1, "returned")
    with pytest.raises(MoorwiseError) as exc:
        baseball.settle_deposit(seeded, ACTOR, 1, "returned")
    assert exc.value.code == "baseball_deposit_already_settled"
    # The cancelled window is free again; batting practice
    # with a machine invoices hour, machine and balls.
    booking = baseball.book_diamond(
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
        balls_used=6,
        machines_used=1,
    )
    assert booking["id"] == 2
    baseball.transition_booking(seeded, ACTOR, 2, "completed")
    invoice = baseball.invoice_booking(seeded, ACTOR, booking_id=2, due_date="2027-03-15")
    assert invoice["total_cents"] == 4000 + 1200 + 1500


def test_diamond_status_guard(seeded: sqlite3.Connection) -> None:
    make_diamond(seeded)
    book(seeded, "2999-03-01T17:00", "2999-03-01T20:20")
    with pytest.raises(MoorwiseError) as exc:
        baseball.set_diamond_status(seeded, ACTOR, 1, "maintenance")
    assert exc.value.code == "baseball_diamond_has_future_bookings"
    baseball.transition_booking(seeded, ACTOR, 1, "cancelled")
    assert baseball.set_diamond_status(seeded, ACTOR, 1, "maintenance")["status"] == "maintenance"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2999-03-02T17:00", "2999-03-02T20:20")
    assert exc.value.code == "baseball_diamond_not_available"
