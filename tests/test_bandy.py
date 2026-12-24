import sqlite3

import pytest

from harborlog import bandy
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def make_rink(
    conn: sqlite3.Connection,
    code: str = "BA1",
    kind: str = "outdoor",
    surface: str = "artificial-ice",
    capacity: int = 36,
    length_cm: int = 10500,
    width_cm: int = 6200,
    ceiling_cm: int = 0,
    goals: int = 2,
    spectator_seats: int = 2000,
    changing_rooms: int = 4,
    penalty_boxes: int = 2,
    floodlit: bool = True,
    scoreboard: bool = True,
    goal_nets: bool = True,
    boards: bool = True,
    resurfacer: bool = True,
    balls_available: int = 36,
    stick_sets: int = 36,
    helmet_sets: int = 36,
    bib_sets: int = 36,
    skate_pairs: int = 36,
    keeper_kits: int = 4,
) -> dict[str, object]:
    return bandy.create_rink(
        conn,
        ACTOR,
        code=code,
        name="Harbour bandy rink",
        kind=kind,
        surface=surface,
        capacity=capacity,
        length_cm=length_cm,
        width_cm=width_cm,
        ceiling_cm=ceiling_cm,
        goals=goals,
        spectator_seats=spectator_seats,
        changing_rooms=changing_rooms,
        penalty_boxes=penalty_boxes,
        floodlit=floodlit,
        scoreboard=scoreboard,
        goal_nets=goal_nets,
        boards=boards,
        resurfacer=resurfacer,
        balls_available=balls_available,
        stick_sets=stick_sets,
        helmet_sets=helmet_sets,
        bib_sets=bib_sets,
        skate_pairs=skate_pairs,
        keeper_kits=keeper_kits,
        hourly_cents=5000,
        deposit_cents=8000,
        ball_cents=200,
        stick_cents=600,
        helmet_cents=400,
        bib_cents=150,
        skate_cents=700,
        keeper_kit_cents=1200,
    )


def make_indoor(conn: sqlite3.Connection, code: str = "BA2") -> dict[str, object]:
    return make_rink(
        conn,
        code=code,
        kind="indoor",
        surface="synthetic-ice",
        capacity=32,
        length_cm=8500,
        width_cm=5200,
        ceiling_cm=900,
        spectator_seats=500,
        changing_rooms=2,
        floodlit=False,
        balls_available=24,
        stick_sets=32,
        helmet_sets=32,
        bib_sets=32,
        skate_pairs=32,
        keeper_kits=2,
    )


def make_small(conn: sqlite3.Connection, code: str = "BA3", **over: object) -> dict[str, object]:
    args: dict[str, object] = {
        "kind": "rink",
        "surface": "natural-ice",
        "capacity": 20,
        "length_cm": 6000,
        "width_cm": 3000,
        "goals": 1,
        "spectator_seats": 0,
        "changing_rooms": 0,
        "penalty_boxes": 0,
        "floodlit": False,
        "scoreboard": False,
        "goal_nets": False,
        "boards": True,
        "resurfacer": False,
        "balls_available": 12,
        "stick_sets": 20,
        "helmet_sets": 20,
        "bib_sets": 20,
        "skate_pairs": 20,
        "keeper_kits": 2,
    }
    args.update(over)
    return make_rink(conn, code=code, **args)  # type: ignore[arg-type]


def book(
    conn: sqlite3.Connection,
    starts: str,
    ends: str,
    players: int = 22,
    rink_id: int = 1,
    format: str = "eleven-a-side",
    purpose: str = "match",
    division: str = "men",
    level: str = "all-levels",
    coach: str = "",
    referee: str = "Rob Referee",
    linesman: str = "",
    youngest_age: int = 0,
    halves: int = 2,
    half_minutes: int = 45,
    extra_time_minutes: int = 0,
    penalty_strokes: bool = False,
    sin_bin: bool = False,
    ice_resurfaced: bool = True,
    goals_used: int = 2,
    wind_knots: int = 0,
    balls_used: int = 2,
    sticks_used: int = 20,
    helmets_used: int = 22,
    bibs_used: int = 22,
    skates_used: int = 10,
    keeper_kits_used: int = 2,
) -> dict[str, object]:
    return bandy.book_rink(
        conn,
        ACTOR,
        rink_id=rink_id,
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
        linesman=linesman,
        youngest_age=youngest_age,
        halves=halves,
        half_minutes=half_minutes,
        extra_time_minutes=extra_time_minutes,
        penalty_strokes=penalty_strokes,
        sin_bin=sin_bin,
        ice_resurfaced=ice_resurfaced,
        goals_used=goals_used,
        wind_knots=wind_knots,
        balls_used=balls_used,
        sticks_used=sticks_used,
        helmets_used=helmets_used,
        bibs_used=bibs_used,
        skates_used=skates_used,
        keeper_kits_used=keeper_kits_used,
    )


def test_rink_crud_and_duplicate_code(seeded: sqlite3.Connection) -> None:
    rink = make_rink(seeded)
    assert rink["kind"] == "outdoor"
    assert rink["goals"] == 2
    assert bandy.get_rink(seeded, 1)["code"] == "BA1"
    make_indoor(seeded)
    assert [r["code"] for r in bandy.list_rinks(seeded, kind="indoor")] == ["BA2"]
    with pytest.raises(MoorwiseError) as exc:
        make_rink(seeded)
    assert exc.value.code == "duplicate_bandy_code"


def test_rink_validation(seeded: sqlite3.Connection) -> None:
    indoor = {
        "kind": "indoor",
        "surface": "synthetic-ice",
        "capacity": 32,
        "length_cm": 8500,
        "width_cm": 5200,
        "ceiling_cm": 900,
        "floodlit": False,
        "stick_sets": 32,
        "helmet_sets": 32,
        "bib_sets": 32,
        "skate_pairs": 32,
    }
    small = {
        "kind": "rink",
        "surface": "natural-ice",
        "capacity": 20,
        "length_cm": 6000,
        "width_cm": 3000,
        "floodlit": False,
        "stick_sets": 20,
        "helmet_sets": 20,
        "bib_sets": 20,
        "skate_pairs": 20,
    }
    for kwargs, code in [
        ({"kind": "beach"}, "invalid_choice"),
        ({"surface": "grass"}, "invalid_choice"),
        ({**indoor, "surface": "natural-ice"}, "bandy_natural_ice_needs_outdoor"),
        ({"surface": "synthetic-ice"}, "bandy_synthetic_ice_needs_small_rink"),
        ({"capacity": 21}, "invalid_bandy_capacity"),
        ({"capacity": 37}, "invalid_bandy_capacity"),
        ({"capacity": True}, "invalid_bandy_capacity"),
        ({**indoor, "capacity": 33}, "invalid_bandy_capacity"),
        ({**small, "capacity": 11}, "invalid_bandy_capacity"),
        ({"length_cm": 9499}, "invalid_bandy_length_cm"),
        ({"length_cm": 11001}, "invalid_bandy_length_cm"),
        ({**indoor, "length_cm": 9401}, "invalid_bandy_length_cm"),
        ({**small, "length_cm": 6501}, "invalid_bandy_length_cm"),
        ({"width_cm": 5999}, "invalid_bandy_width_cm"),
        ({"width_cm": 6501}, "invalid_bandy_width_cm"),
        ({**indoor, "width_cm": 5901}, "invalid_bandy_width_cm"),
        ({**small, "width_cm": 4401}, "invalid_bandy_width_cm"),
        ({"goals": 0}, "invalid_bandy_goals"),
        ({"goals": 3}, "invalid_bandy_goals"),
        ({"goals": 1}, "invalid_bandy_goals"),
        ({**indoor, "goals": 1}, "invalid_bandy_goals"),
        ({"ceiling_cm": 100}, "invalid_bandy_ceiling_cm"),
        ({**small, "ceiling_cm": 100}, "invalid_bandy_ceiling_cm"),
        ({**indoor, "ceiling_cm": 599}, "invalid_bandy_ceiling_cm"),
        ({**indoor, "ceiling_cm": 1501}, "invalid_bandy_ceiling_cm"),
        ({"spectator_seats": 2001}, "invalid_bandy_spectator_seats"),
        ({"changing_rooms": 9}, "invalid_bandy_changing_rooms"),
        ({"penalty_boxes": 3}, "invalid_bandy_penalty_boxes"),
        ({"balls_available": 37}, "invalid_bandy_balls_available"),
        ({"keeper_kits": 5}, "invalid_bandy_keeper_kits"),
        ({**indoor, "floodlit": True}, "bandy_indoor_not_floodlit"),
        ({"scoreboard": 1}, "invalid_bandy_scoreboard"),
        ({"resurfacer": "yes"}, "invalid_bandy_resurfacer"),
        ({**small, "boards": False}, "bandy_rink_needs_boards"),
        ({"stick_sets": 37}, "invalid_bandy_stick_sets"),
        ({"helmet_sets": -1}, "invalid_bandy_helmet_sets"),
        ({"bib_sets": 37}, "invalid_bandy_bib_sets"),
        ({"skate_pairs": 37}, "invalid_bandy_skate_pairs"),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            make_rink(seeded, **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code, kwargs
    assert bandy.list_rinks(seeded) == []


def test_booking_gates(seeded: sqlite3.Connection) -> None:
    make_rink(seeded)
    make_indoor(seeded)
    make_small(seeded)
    start, end = "2027-03-01T17:00", "2027-03-01T19:30"
    for kwargs, code in [
        ({"format": "five-a-side"}, "invalid_choice"),
        ({"purpose": "friendly"}, "invalid_choice"),
        ({"division": "masters"}, "invalid_choice"),
        ({"level": "elite"}, "invalid_choice"),
        ({"coach": 3}, "invalid_bandy_coach"),
        ({"sin_bin": 1}, "invalid_bandy_sin_bin"),
        (
            {"format": "skills-practice", "players": 4, "sticks_used": 2, "helmets_used": 4},
            "bandy_skills_practice_not_competitive",
        ),
        ({"purpose": "coaching", "referee": ""}, "bandy_coaching_needs_coach"),
        ({"level": "advanced"}, "bandy_advanced_needs_coach"),
        ({"referee": ""}, "bandy_match_needs_referee"),
        (
            {"purpose": "tournament", "extra_time_minutes": 10},
            "bandy_tournament_needs_linesman",
        ),
        (
            {"purpose": "tournament", "linesman": "rob referee", "extra_time_minutes": 10},
            "bandy_linesman_is_referee",
        ),
        (
            {
                "purpose": "tournament",
                "linesman": "Lou Linesman",
                "level": "beginner",
                "extra_time_minutes": 10,
            },
            "bandy_beginner_tournament",
        ),
        ({"players": 21, "sticks_used": 19, "helmets_used": 21}, "invalid_bandy_players"),
        (
            {
                "format": "seven-a-side",
                "players": 13,
                "sticks_used": 11,
                "helmets_used": 13,
                "half_minutes": 30,
            },
            "invalid_bandy_players",
        ),
        (
            {
                "format": "rink-bandy",
                "rink_id": 3,
                "players": 17,
                "sticks_used": 15,
                "helmets_used": 17,
                "half_minutes": 30,
            },
            "invalid_bandy_players",
        ),
        ({"players": True}, "invalid_bandy_players"),
        ({"youngest_age": 7, "coach": "Cal Coach"}, "bandy_too_young"),
        ({"youngest_age": 121}, "invalid_bandy_youngest_age"),
        ({"youngest_age": 12, "half_minutes": 25}, "bandy_junior_needs_coach"),
        (
            {"division": "junior", "youngest_age": 18, "half_minutes": 30},
            "bandy_junior_division_age",
        ),
        ({"halves": 1}, "invalid_bandy_halves"),
        ({"halves": 3}, "invalid_bandy_halves"),
        ({"half_minutes": 50}, "invalid_bandy_half_minutes"),
        ({"half_minutes": 22}, "invalid_bandy_half_minutes"),
        ({"half_minutes": 35}, "invalid_bandy_half_minutes"),
        (
            {"division": "women", "half_minutes": 45},
            "invalid_bandy_half_minutes",
        ),
        (
            {
                "format": "seven-a-side",
                "players": 14,
                "sticks_used": 12,
                "helmets_used": 14,
                "half_minutes": 35,
            },
            "invalid_bandy_half_minutes",
        ),
        (
            {
                "format": "seven-a-side",
                "players": 14,
                "sticks_used": 12,
                "helmets_used": 14,
                "bibs_used": 14,
                "youngest_age": 12,
                "coach": "Cal Coach",
                "half_minutes": 30,
            },
            "invalid_bandy_half_minutes",
        ),
        (
            {
                "purpose": "practice",
                "referee": "",
                "division": "junior",
                "youngest_age": 16,
                "half_minutes": 35,
                "ice_resurfaced": False,
            },
            "invalid_bandy_half_minutes",
        ),
        ({"extra_time_minutes": 15}, "invalid_bandy_extra_time_minutes"),
        ({"extra_time_minutes": 10}, "bandy_extra_time_needs_tournament"),
        ({"penalty_strokes": True}, "bandy_penalty_strokes_need_tournament"),
        (
            {
                "purpose": "tournament",
                "linesman": "Lou Linesman",
                "penalty_strokes": True,
            },
            "bandy_penalty_strokes_need_extra_time",
        ),
        (
            {"purpose": "practice", "referee": "", "sin_bin": True, "ice_resurfaced": False},
            "bandy_sin_bin_competitive",
        ),
        ({"ice_resurfaced": False}, "bandy_match_needs_resurfaced_ice"),
        ({"goals_used": 1}, "invalid_bandy_goals_used"),
        ({"goals_used": 3}, "invalid_bandy_goals_used"),
        ({"wind_knots": 61}, "invalid_bandy_wind_knots"),
        ({"balls_used": 0}, "invalid_bandy_balls_used"),
        ({"balls_used": 13}, "invalid_bandy_balls_used"),
        ({"balls_used": 1}, "bandy_match_needs_balls"),
        ({"keeper_kits_used": 5}, "invalid_bandy_keeper_kits_used"),
        ({"keeper_kits_used": 1}, "bandy_match_needs_keeper_kits"),
        (
            {
                "format": "skills-practice",
                "purpose": "practice",
                "referee": "",
                "players": 4,
                "sticks_used": 4,
                "helmets_used": 4,
                "keeper_kits_used": 3,
                "ice_resurfaced": False,
            },
            "invalid_bandy_keeper_kits_used",
        ),
        ({"sticks_used": 23}, "invalid_bandy_sticks_used"),
        ({"sticks_used": 22}, "bandy_match_needs_sticks"),
        ({"sticks_used": 19}, "bandy_match_needs_sticks"),
        ({"helmets_used": 21}, "bandy_match_needs_helmets"),
        (
            {
                "format": "skills-practice",
                "purpose": "practice",
                "referee": "",
                "players": 4,
                "sticks_used": 4,
                "helmets_used": 3,
                "bibs_used": 0,
                "skates_used": 0,
                "youngest_age": 16,
                "ice_resurfaced": False,
            },
            "bandy_junior_needs_helmets",
        ),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            book(seeded, start, end, **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code, kwargs
    assert bandy.list_bookings(seeded) == []

    # Window gates: too long, and a competitive window that
    # cannot hold two 45-minute halves plus breaks.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T12:00", "2027-03-01T17:30")
    assert exc.value.code == "bandy_booking_too_long"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, start, "2027-03-01T18:30")
    assert exc.value.code == "bandy_window_too_short"


def test_booking_rink_gates(seeded: sqlite3.Connection) -> None:
    make_rink(seeded)
    make_indoor(seeded)
    make_small(seeded)
    start, end = "2027-03-01T17:00", "2027-03-01T19:30"
    # Eleven-a-side and seven-a-side need the full ice;
    # rink bandy needs the small boarded sheet.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, start, end, rink_id=3)
    assert exc.value.code == "bandy_format_needs_full_ice"
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            start,
            end,
            rink_id=3,
            format="seven-a-side",
            players=14,
            sticks_used=12,
            helmets_used=14,
            bibs_used=14,
            half_minutes=30,
        )
    assert exc.value.code == "bandy_format_needs_full_ice"
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            start,
            end,
            format="rink-bandy",
            players=12,
            sticks_used=10,
            helmets_used=12,
            bibs_used=12,
            half_minutes=30,
        )
    assert exc.value.code == "bandy_rink_bandy_needs_rink"
    # Skills practice at two goals on a one-goal sheet.
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            start,
            "2027-03-01T18:00",
            rink_id=3,
            format="skills-practice",
            purpose="practice",
            referee="",
            players=4,
            sticks_used=4,
            helmets_used=4,
            bibs_used=0,
            skates_used=0,
            keeper_kits_used=0,
            ice_resurfaced=False,
        )
    assert exc.value.code == "bandy_goals_beyond_rink"
    # A bare rink: no scoreboard, nets, resurfacer or box.
    make_rink(
        seeded,
        code="BA4",
        spectator_seats=0,
        penalty_boxes=0,
        scoreboard=False,
        goal_nets=False,
        resurfacer=False,
    )
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, start, end, rink_id=4)
    assert exc.value.code == "bandy_match_needs_scoreboard"
    make_rink(
        seeded,
        code="BA5",
        spectator_seats=0,
        penalty_boxes=0,
        goal_nets=False,
        resurfacer=False,
    )
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, start, end, rink_id=5)
    assert exc.value.code == "bandy_match_needs_goal_nets"
    make_rink(seeded, code="BA6", spectator_seats=0, penalty_boxes=0, resurfacer=False)
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, start, end, rink_id=6)
    assert exc.value.code == "bandy_resurfaced_needs_resurfacer"
    make_rink(seeded, code="BA7", spectator_seats=0, penalty_boxes=0)
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, start, end, rink_id=7, sin_bin=True)
    assert exc.value.code == "bandy_sin_bin_needs_penalty_box"
    # Wind: none indoors, at most 25 knots on open ice.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, start, end, rink_id=2, wind_knots=5)
    assert exc.value.code == "bandy_indoor_wind"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, start, end, wind_knots=26)
    assert exc.value.code == "bandy_wind_too_strong"
    # An unlit rink closes at 19:00.
    make_small(seeded, code="BA8", goals=2, scoreboard=True, goal_nets=True, resurfacer=True)
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T18:00",
            "2027-03-01T19:30",
            rink_id=8,
            format="rink-bandy",
            players=12,
            sticks_used=10,
            helmets_used=12,
            bibs_used=12,
            half_minutes=30,
        )
    assert exc.value.code == "bandy_rink_not_floodlit"
    # Equipment beyond the rink's inventory is refused whole.
    make_rink(seeded, code="BA9", spectator_seats=0, balls_available=1)
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, start, end, rink_id=9)
    assert exc.value.code == "bandy_balls_exceed_rink"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, start, end, players=37, sticks_used=35, helmets_used=37, bibs_used=0)
    assert exc.value.code == "bandy_rink_too_small"
    assert bandy.list_bookings(seeded) == []

    # Exactly 25 knots plays, and an adjacent booking does
    # not clash with the half-open window before it.
    first = book(seeded, start, end, wind_knots=25, sin_bin=True)
    assert first["wind_knots"] == 25
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T19:00", "2027-03-01T21:30")
    assert exc.value.code == "bandy_rink_occupied"
    second = book(seeded, end, "2027-03-01T22:00")
    assert second["id"] == 2


def test_invoice_deposit_and_report(seeded: sqlite3.Connection) -> None:
    make_rink(seeded)
    booking = book(seeded, "2027-03-01T17:00", "2027-03-01T19:30")
    assert booking["ball_cents"] == 200
    assert booking["stick_cents"] == 600
    assert booking["skate_cents"] == 700
    assert booking["keeper_kit_cents"] == 1200
    bandy.transition_booking(seeded, ACTOR, 1, "completed")
    invoice = bandy.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    # 2.5h bills 3 started hours at 5000, 2 balls at 200,
    # 20 sticks at 600, 22 helmets at 400, 22 bibs at 150,
    # 10 skates at 700, 2 keeper kits at 1200.
    assert invoice["total_cents"] == 15000 + 400 + 12000 + 8800 + 3300 + 7000 + 2400
    with pytest.raises(MoorwiseError) as exc:
        bandy.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    assert exc.value.code == "bandy_booking_already_invoiced"
    bandy.settle_deposit(seeded, ACTOR, 1, "forfeited")
    report = bandy.bandy_report(seeded)
    assert report["rinks"] == 1
    assert report["rinks_by_kind"] == {"outdoor": 1, "indoor": 0, "rink": 0}
    assert report["rinks_by_surface"] == {
        "natural-ice": 0,
        "artificial-ice": 1,
        "synthetic-ice": 0,
    }
    assert report["floodlit_rinks"] == 1
    assert report["scoreboard_rinks"] == 1
    assert report["goal_nets_rinks"] == 1
    assert report["boards_rinks"] == 1
    assert report["resurfacer_rinks"] == 1
    assert report["goals"] == 2
    assert report["spectator_seats"] == 2000
    assert report["changing_rooms"] == 4
    assert report["penalty_boxes"] == 2
    assert report["balls_available"] == 36
    assert report["stick_sets"] == 36
    assert report["helmet_sets"] == 36
    assert report["bib_sets"] == 36
    assert report["skate_pairs"] == 36
    assert report["keeper_kits"] == 4
    assert report["players"] == 22
    assert report["balls_used"] == 2
    assert report["sticks_used"] == 20
    assert report["helmets_used"] == 22
    assert report["bibs_used"] == 22
    assert report["skates_used"] == 10
    assert report["keeper_kits_used"] == 2
    assert report["bookings_by_format"] == {
        "eleven-a-side": 1,
        "seven-a-side": 0,
        "rink-bandy": 0,
        "skills-practice": 0,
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
    assert report["deposits_forfeited_cents"] == 8000


def test_cancelled_deposit_rules(seeded: sqlite3.Connection) -> None:
    make_rink(seeded)
    book(seeded, "2027-03-01T17:00", "2027-03-01T19:30")
    bandy.transition_booking(seeded, ACTOR, 1, "cancelled")
    with pytest.raises(MoorwiseError) as exc:
        bandy.settle_deposit(seeded, ACTOR, 1, "forfeited")
    assert exc.value.code == "bandy_deposit_forfeit_needs_completed"
    bandy.settle_deposit(seeded, ACTOR, 1, "returned")
    with pytest.raises(MoorwiseError) as exc:
        bandy.settle_deposit(seeded, ACTOR, 1, "returned")
    assert exc.value.code == "bandy_deposit_already_settled"
    # The cancelled window is free again; skills practice
    # with no hire beyond one ball invoices hour plus ball.
    booking = bandy.book_rink(
        seeded,
        ACTOR,
        rink_id=1,
        customer_id=1,
        starts_at="2027-03-01T17:00",
        ends_at="2027-03-01T18:00",
        players=2,
        format="skills-practice",
        purpose="practice",
        goals_used=1,
        balls_used=1,
    )
    assert booking["id"] == 2
    bandy.transition_booking(seeded, ACTOR, 2, "completed")
    invoice = bandy.invoice_booking(seeded, ACTOR, booking_id=2, due_date="2027-03-15")
    assert invoice["total_cents"] == 5000 + 200


def test_tournament_and_rink_bandy(seeded: sqlite3.Connection) -> None:
    make_rink(seeded)
    make_small(
        seeded,
        goals=2,
        floodlit=True,
        scoreboard=True,
        goal_nets=True,
        resurfacer=True,
        penalty_boxes=1,
    )
    # A tournament with extra time and penalty strokes in
    # exactly the minimum window: 2x45 + 20 + 30 breaks.
    tourney = book(
        seeded,
        "2027-03-01T17:00",
        "2027-03-01T19:20",
        purpose="tournament",
        level="advanced",
        coach="Cal Coach",
        linesman="Lou Linesman",
        extra_time_minutes=20,
        penalty_strokes=True,
        sin_bin=True,
    )
    assert tourney["penalty_strokes"] == 1
    # Rink bandy on the small sheet, junior division.
    small = book(
        seeded,
        "2027-03-01T17:00",
        "2027-03-01T18:30",
        rink_id=2,
        format="rink-bandy",
        division="junior",
        coach="Cal Coach",
        youngest_age=12,
        players=12,
        sticks_used=10,
        helmets_used=12,
        bibs_used=12,
        skates_used=12,
        half_minutes=25,
        wind_knots=25,
    )
    assert small["format"] == "rink-bandy"


def test_rink_status_guard(seeded: sqlite3.Connection) -> None:
    make_rink(seeded)
    book(seeded, "2999-03-01T17:00", "2999-03-01T19:30")
    with pytest.raises(MoorwiseError) as exc:
        bandy.set_rink_status(seeded, ACTOR, 1, "maintenance")
    assert exc.value.code == "bandy_rink_has_future_bookings"
    bandy.transition_booking(seeded, ACTOR, 1, "cancelled")
    assert bandy.set_rink_status(seeded, ACTOR, 1, "maintenance")["status"] == "maintenance"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2999-03-02T17:00", "2999-03-02T19:30")
    assert exc.value.code == "bandy_rink_not_available"
