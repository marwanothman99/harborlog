import sqlite3

import pytest

from harborlog import roller_hockey
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def make_rink(
    conn: sqlite3.Connection,
    code: str = "RO1",
    kind: str = "indoor",
    rink_size: str = "championship",
    surface: str = "sport-court",
    capacity: int = 30,
    length_cm: int = 6000,
    width_cm: int = 3000,
    ceiling_cm: int = 800,
    goals: int = 2,
    spectator_seats: int = 2000,
    changing_rooms: int = 8,
    floodlit: bool = False,
    scoreboard: bool = True,
    goal_nets: bool = True,
    boards: bool = True,
    penalty_box: bool = True,
    pucks_available: int = 36,
    stick_sets: int = 30,
    skate_pairs: int = 30,
    helmet_sets: int = 30,
    glove_sets: int = 30,
    shin_guard_sets: int = 30,
    keeper_kits: int = 4,
) -> dict[str, object]:
    return roller_hockey.create_rink(
        conn,
        ACTOR,
        code=code,
        name="Harbour roller hockey rink",
        kind=kind,
        rink_size=rink_size,
        surface=surface,
        capacity=capacity,
        length_cm=length_cm,
        width_cm=width_cm,
        ceiling_cm=ceiling_cm,
        goals=goals,
        spectator_seats=spectator_seats,
        changing_rooms=changing_rooms,
        floodlit=floodlit,
        scoreboard=scoreboard,
        goal_nets=goal_nets,
        boards=boards,
        penalty_box=penalty_box,
        pucks_available=pucks_available,
        stick_sets=stick_sets,
        skate_pairs=skate_pairs,
        helmet_sets=helmet_sets,
        glove_sets=glove_sets,
        shin_guard_sets=shin_guard_sets,
        keeper_kits=keeper_kits,
        hourly_cents=4000,
        deposit_cents=6000,
        puck_cents=250,
        stick_cents=500,
        skate_cents=600,
        helmet_cents=400,
        glove_cents=200,
        shin_guard_cents=300,
        keeper_kit_cents=1000,
    )


def make_standard(conn: sqlite3.Connection, code: str = "RO2") -> dict[str, object]:
    return make_rink(
        conn,
        code=code,
        kind="outdoor",
        rink_size="standard",
        surface="sport-court",
        capacity=24,
        length_cm=4400,
        width_cm=2200,
        ceiling_cm=0,
        spectator_seats=500,
        changing_rooms=4,
        floodlit=True,
        pucks_available=12,
        stick_sets=24,
        skate_pairs=24,
        helmet_sets=24,
        glove_sets=24,
        shin_guard_sets=24,
        keeper_kits=2,
    )


def make_training(conn: sqlite3.Connection, code: str = "RO3") -> dict[str, object]:
    return make_rink(
        conn,
        code=code,
        kind="outdoor",
        rink_size="training",
        surface="asphalt",
        capacity=20,
        length_cm=3000,
        width_cm=1500,
        ceiling_cm=0,
        spectator_seats=0,
        changing_rooms=0,
        floodlit=False,
        scoreboard=False,
        goal_nets=False,
        boards=False,
        penalty_box=False,
        pucks_available=12,
        stick_sets=20,
        skate_pairs=20,
        helmet_sets=20,
        glove_sets=20,
        shin_guard_sets=20,
        keeper_kits=2,
    )


def book(
    conn: sqlite3.Connection,
    starts: str,
    ends: str,
    players: int = 20,
    rink_id: int = 1,
    format: str = "four-a-side",
    purpose: str = "match",
    division: str = "men",
    level: str = "all-levels",
    coach: str = "",
    referee: str = "Rob Referee",
    linesman: str = "",
    youngest_age: int = 0,
    periods: int = 3,
    period_minutes: int = 20,
    body_checking: bool = False,
    extra_time_minutes: int = 0,
    penalty_shootout: bool = False,
    goals_used: int = 2,
    wind_knots: int = 0,
    pucks_used: int = 3,
    sticks_used: int = 20,
    skates_used: int = 20,
    helmets_used: int = 20,
    gloves_used: int = 20,
    shin_guards_used: int = 20,
    keeper_kits_used: int = 2,
) -> dict[str, object]:
    return roller_hockey.book_rink(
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
        periods=periods,
        period_minutes=period_minutes,
        body_checking=body_checking,
        extra_time_minutes=extra_time_minutes,
        penalty_shootout=penalty_shootout,
        goals_used=goals_used,
        wind_knots=wind_knots,
        pucks_used=pucks_used,
        sticks_used=sticks_used,
        skates_used=skates_used,
        helmets_used=helmets_used,
        gloves_used=gloves_used,
        shin_guards_used=shin_guards_used,
        keeper_kits_used=keeper_kits_used,
    )


def test_rink_crud_and_duplicate_code(seeded: sqlite3.Connection) -> None:
    rink = make_rink(seeded)
    assert rink["kind"] == "indoor"
    assert rink["rink_size"] == "championship"
    assert roller_hockey.get_rink(seeded, 1)["code"] == "RO1"
    make_standard(seeded)
    assert [r["code"] for r in roller_hockey.list_rinks(seeded, kind="outdoor")] == ["RO2"]
    with pytest.raises(MoorwiseError) as exc:
        make_rink(seeded)
    assert exc.value.code == "duplicate_roller_hockey_code"


def test_rink_validation(seeded: sqlite3.Connection) -> None:
    standard = {
        "kind": "outdoor",
        "rink_size": "standard",
        "surface": "sport-court",
        "capacity": 24,
        "length_cm": 4400,
        "width_cm": 2200,
        "ceiling_cm": 0,
        "floodlit": True,
        "stick_sets": 24,
        "skate_pairs": 24,
        "helmet_sets": 24,
        "glove_sets": 24,
        "shin_guard_sets": 24,
    }
    training = {
        "kind": "outdoor",
        "rink_size": "training",
        "surface": "asphalt",
        "capacity": 20,
        "length_cm": 3000,
        "width_cm": 1500,
        "ceiling_cm": 0,
        "scoreboard": False,
        "boards": False,
        "penalty_box": False,
        "stick_sets": 20,
        "skate_pairs": 20,
        "helmet_sets": 20,
        "glove_sets": 20,
        "shin_guard_sets": 20,
    }
    for kwargs, code in [
        ({"kind": "beach"}, "invalid_choice"),
        ({"rink_size": "full"}, "invalid_choice"),
        ({"surface": "ice"}, "invalid_choice"),
        (
            {
                **standard,
                "surface": "acrylic",
                "kind": "indoor",
                "ceiling_cm": 800,
                "floodlit": False,
            },
            "roller_hockey_acrylic_needs_outdoor",
        ),
        ({"surface": "asphalt"}, "roller_hockey_asphalt_needs_outdoor"),
        ({"surface": "acrylic"}, "roller_hockey_acrylic_needs_outdoor"),
        (
            {
                **standard,
                "surface": "asphalt",
                "rink_size": "championship",
                "capacity": 30,
                "length_cm": 6000,
                "width_cm": 3000,
                "stick_sets": 30,
                "skate_pairs": 30,
                "helmet_sets": 30,
                "glove_sets": 30,
                "shin_guard_sets": 30,
            },
            "roller_hockey_championship_surface",
        ),
        ({"capacity": 19}, "invalid_roller_hockey_capacity"),
        ({"capacity": 31}, "invalid_roller_hockey_capacity"),
        ({"capacity": True}, "invalid_roller_hockey_capacity"),
        ({**standard, "capacity": 25}, "invalid_roller_hockey_capacity"),
        ({**training, "capacity": 9}, "invalid_roller_hockey_capacity"),
        ({"length_cm": 4999}, "invalid_roller_hockey_length_cm"),
        ({"length_cm": 6001}, "invalid_roller_hockey_length_cm"),
        ({**training, "length_cm": 2499}, "invalid_roller_hockey_length_cm"),
        ({"width_cm": 2499}, "invalid_roller_hockey_width_cm"),
        ({"width_cm": 3001}, "invalid_roller_hockey_width_cm"),
        ({**standard, "width_cm": 2401}, "invalid_roller_hockey_width_cm"),
        ({"goals": 0}, "invalid_roller_hockey_goals"),
        ({"goals": 3}, "invalid_roller_hockey_goals"),
        ({"goals": 1}, "invalid_roller_hockey_goals"),
        ({**standard, "goals": 1}, "invalid_roller_hockey_goals"),
        ({"ceiling_cm": 599}, "invalid_roller_hockey_ceiling_cm"),
        ({"ceiling_cm": 1501}, "invalid_roller_hockey_ceiling_cm"),
        ({**standard, "ceiling_cm": 800}, "invalid_roller_hockey_ceiling_cm"),
        ({"spectator_seats": 2001}, "invalid_roller_hockey_spectator_seats"),
        ({"changing_rooms": 9}, "invalid_roller_hockey_changing_rooms"),
        ({"pucks_available": 37}, "invalid_roller_hockey_pucks_available"),
        ({"keeper_kits": 5}, "invalid_roller_hockey_keeper_kits"),
        ({"floodlit": True}, "roller_hockey_indoor_not_floodlit"),
        ({"scoreboard": 1}, "invalid_roller_hockey_scoreboard"),
        ({"goal_nets": 1}, "invalid_roller_hockey_goal_nets"),
        ({"boards": 1}, "invalid_roller_hockey_boards"),
        ({"penalty_box": 1}, "invalid_roller_hockey_penalty_box"),
        ({"boards": False}, "roller_hockey_rink_needs_boards"),
        ({**standard, "boards": False}, "roller_hockey_rink_needs_boards"),
        ({"scoreboard": False}, "roller_hockey_penalty_box_needs_scoreboard"),
        ({"stick_sets": 31}, "invalid_roller_hockey_stick_sets"),
        ({"skate_pairs": 31}, "invalid_roller_hockey_skate_pairs"),
        ({"helmet_sets": 31}, "invalid_roller_hockey_helmet_sets"),
        ({"glove_sets": True}, "invalid_roller_hockey_glove_sets"),
        ({"shin_guard_sets": 31}, "invalid_roller_hockey_shin_guard_sets"),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            make_rink(seeded, **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code
    # Boundaries are allowed: smallest training rink, one
    # goal, no boards, asphalt outdoors.
    rink = make_rink(
        seeded,
        **{
            **training,
            "capacity": 10,
            "length_cm": 2500,
            "width_cm": 1200,
            "goals": 1,
            "spectator_seats": 0,
            "changing_rooms": 0,
            "pucks_available": 0,
            "stick_sets": 10,
            "skate_pairs": 10,
            "helmet_sets": 10,
            "glove_sets": 10,
            "shin_guard_sets": 10,
            "keeper_kits": 0,
        },  # type: ignore[arg-type]
    )
    assert rink["rink_size"] == "training"
    assert rink["goals"] == 1


def test_booking_gates(seeded: sqlite3.Connection) -> None:
    make_rink(seeded)
    make_standard(seeded)
    make_training(seeded)
    three_a = {
        "format": "three-a-side",
        "period_minutes": 15,
        "players": 16,
        "sticks_used": 16,
        "skates_used": 16,
        "helmets_used": 16,
        "gloves_used": 16,
        "shin_guards_used": 16,
    }
    two_a = {
        "format": "two-a-side",
        "period_minutes": 12,
        "players": 12,
        "sticks_used": 12,
        "skates_used": 12,
        "helmets_used": 12,
        "gloves_used": 12,
        "shin_guards_used": 12,
    }
    keeper = {
        "format": "goalie-practice",
        "purpose": "practice",
        "period_minutes": 12,
        "players": 4,
        "goals_used": 1,
        "pucks_used": 1,
        "sticks_used": 4,
        "skates_used": 4,
        "helmets_used": 4,
        "gloves_used": 4,
        "shin_guards_used": 4,
        "keeper_kits_used": 2,
    }
    for kwargs, code in [
        ({"format": "six-a-side"}, "invalid_choice"),
        ({"purpose": "friendly"}, "invalid_choice"),
        ({"division": "open"}, "invalid_choice"),
        ({"level": "elite"}, "invalid_choice"),
        ({"coach": "x" * 121}, "invalid_roller_hockey_coach"),
        ({**keeper, "purpose": "match"}, "roller_hockey_goalie_practice_not_competitive"),
        ({"purpose": "coaching"}, "roller_hockey_coaching_needs_coach"),
        ({"level": "advanced"}, "roller_hockey_advanced_needs_coach"),
        ({"referee": ""}, "roller_hockey_match_needs_referee"),
        ({"purpose": "tournament"}, "roller_hockey_tournament_needs_linesman"),
        (
            {"purpose": "tournament", "linesman": "rob referee"},
            "roller_hockey_linesman_is_referee",
        ),
        (
            {"purpose": "tournament", "linesman": "Sue Second", "level": "beginner"},
            "roller_hockey_beginner_tournament",
        ),
        ({"players": 9}, "invalid_roller_hockey_players"),
        ({**three_a, "players": 7}, "invalid_roller_hockey_players"),
        ({**two_a, "players": 5}, "invalid_roller_hockey_players"),
        ({"youngest_age": 6}, "roller_hockey_too_young"),
        (
            {"youngest_age": 10, "period_minutes": 12, "division": "mixed"},
            "roller_hockey_junior_needs_coach",
        ),
        (
            {"division": "junior", "youngest_age": 18, "period_minutes": 15},
            "roller_hockey_junior_division_age",
        ),
        ({"division": "masters", "youngest_age": 30}, "roller_hockey_masters_division_age"),
        ({"periods": 2}, "invalid_roller_hockey_periods"),
        ({"periods": 4}, "invalid_roller_hockey_periods"),
        ({"period_minutes": 25}, "invalid_roller_hockey_period_minutes"),
        ({"period_minutes": 18}, "invalid_roller_hockey_period_minutes"),
        ({"period_minutes": 15}, "invalid_roller_hockey_period_minutes"),
        ({"division": "women", "period_minutes": 20}, "invalid_roller_hockey_period_minutes"),
        ({**three_a, "period_minutes": 20}, "invalid_roller_hockey_period_minutes"),
        ({**two_a, "period_minutes": 15}, "invalid_roller_hockey_period_minutes"),
        ({**keeper, "period_minutes": 15}, "invalid_roller_hockey_period_minutes"),
        (
            {
                "youngest_age": 10,
                "coach": "Sam Coach",
                "division": "mixed",
                "period_minutes": 15,
                "helmets_used": 20,
            },
            "invalid_roller_hockey_period_minutes",
        ),
        (
            {"division": "junior", "youngest_age": 16, "period_minutes": 20, "helmets_used": 20},
            "invalid_roller_hockey_period_minutes",
        ),
        ({"extra_time_minutes": 10}, "invalid_roller_hockey_extra_time_minutes"),
        ({"extra_time_minutes": 3}, "invalid_roller_hockey_extra_time_minutes"),
        ({"extra_time_minutes": 5}, "roller_hockey_extra_time_needs_tournament"),
        ({"penalty_shootout": 1}, "invalid_roller_hockey_penalty_shootout"),
        ({"penalty_shootout": True}, "roller_hockey_shootout_needs_tournament"),
        (
            {"purpose": "tournament", "linesman": "Sue Second", "penalty_shootout": True},
            "roller_hockey_shootout_needs_extra_time",
        ),
        ({"goals_used": 1}, "invalid_roller_hockey_goals_used"),
        ({**keeper, "goals_used": 2}, "invalid_roller_hockey_goals_used"),
        ({"goals_used": 3}, "invalid_roller_hockey_goals_used"),
        ({"wind_knots": 61}, "invalid_roller_hockey_wind_knots"),
        ({"pucks_used": 0}, "invalid_roller_hockey_pucks_used"),
        ({"pucks_used": 13}, "invalid_roller_hockey_pucks_used"),
        ({"pucks_used": 2}, "roller_hockey_match_needs_pucks"),
        ({"keeper_kits_used": 1}, "roller_hockey_match_needs_keeper_kits"),
        ({"keeper_kits_used": 5}, "invalid_roller_hockey_keeper_kits_used"),
        ({**keeper, "keeper_kits_used": 3}, "invalid_roller_hockey_keeper_kits_used"),
        ({"sticks_used": 21}, "invalid_roller_hockey_sticks_used"),
        ({"skates_used": 21}, "invalid_roller_hockey_skates_used"),
        ({"helmets_used": 21}, "invalid_roller_hockey_helmets_used"),
        ({"gloves_used": 21}, "invalid_roller_hockey_gloves_used"),
        ({"shin_guards_used": 21}, "invalid_roller_hockey_shin_guards_used"),
        ({"sticks_used": 19}, "roller_hockey_match_needs_sticks"),
        ({"skates_used": 19}, "roller_hockey_match_needs_skates"),
        ({"helmets_used": 19}, "roller_hockey_match_needs_helmets"),
        ({"shin_guards_used": 19}, "roller_hockey_match_needs_shin_guards"),
        ({"body_checking": 1}, "invalid_roller_hockey_body_checking"),
        ({**three_a, "body_checking": True}, "roller_hockey_body_checking_not_allowed"),
        (
            {"body_checking": True, "division": "women", "period_minutes": 15},
            "roller_hockey_body_checking_not_allowed",
        ),
        ({"body_checking": True, "youngest_age": 17}, "roller_hockey_body_checking_not_allowed"),
        (
            {"youngest_age": 17, "purpose": "practice", "referee": "", "helmets_used": 19},
            "roller_hockey_junior_needs_helmets",
        ),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            book(seeded, "2027-03-01T17:00", "2027-03-01T18:30", **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code, kwargs
    assert roller_hockey.list_bookings(seeded) == []
    # Rink-shape gates, checked against the rink booked.
    for rink_id, kwargs, code in [
        (3, {}, "roller_hockey_four_needs_full_rink"),
        (1, three_a, "roller_hockey_three_needs_small_rink"),
        (2, two_a, "roller_hockey_two_needs_training_rink"),
        (1, {"wind_knots": 1}, "roller_hockey_indoor_wind"),
        (2, {"wind_knots": 21}, "roller_hockey_wind_too_strong"),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            book(seeded, "2027-03-01T17:00", "2027-03-01T18:30", rink_id=rink_id, **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code
    # A one-goal training rink cannot host a two-goal game.
    make_rink(
        seeded,
        code="RO4",
        kind="outdoor",
        rink_size="training",
        surface="asphalt",
        capacity=20,
        length_cm=3000,
        width_cm=1500,
        ceiling_cm=0,
        goals=1,
        spectator_seats=0,
        changing_rooms=0,
        scoreboard=True,
        goal_nets=False,
        boards=True,
        penalty_box=False,
        pucks_available=12,
        stick_sets=20,
        skate_pairs=20,
        helmet_sets=20,
        glove_sets=20,
        shin_guard_sets=20,
        keeper_kits=2,
    )
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:30", rink_id=4, **three_a)  # type: ignore[arg-type]
    assert exc.value.code == "roller_hockey_goals_beyond_rink"
    # Fittings: a match needs a scoreboard inside boards, a
    # tournament a penalty box.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:30", rink_id=3, **three_a)  # type: ignore[arg-type]
    assert exc.value.code == "roller_hockey_match_needs_scoreboard"
    make_rink(
        seeded,
        code="RO5",
        kind="outdoor",
        rink_size="training",
        surface="asphalt",
        capacity=20,
        length_cm=3000,
        width_cm=1500,
        ceiling_cm=0,
        spectator_seats=0,
        changing_rooms=0,
        scoreboard=True,
        goal_nets=False,
        boards=False,
        penalty_box=False,
        pucks_available=12,
        stick_sets=20,
        skate_pairs=20,
        helmet_sets=20,
        glove_sets=20,
        shin_guard_sets=20,
        keeper_kits=2,
    )
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:30", rink_id=5, **three_a)  # type: ignore[arg-type]
    assert exc.value.code == "roller_hockey_match_needs_boards"
    make_rink(seeded, code="RO6", penalty_box=False)
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T17:00",
            "2027-03-01T18:30",
            rink_id=6,
            purpose="tournament",
            linesman="Sue Second",
        )
    assert exc.value.code == "roller_hockey_tournament_needs_penalty_box"
    # Inventory beyond what the rink holds is refused whole.
    make_rink(
        seeded,
        code="RO7",
        pucks_available=2,
        stick_sets=10,
        skate_pairs=10,
        helmet_sets=5,
        glove_sets=10,
        shin_guard_sets=10,
        keeper_kits=1,
    )
    for kwargs, code in [
        ({}, "roller_hockey_pucks_exceed_rink"),
        ({"pucks_used": 3, "sticks_used": 20}, "roller_hockey_pucks_exceed_rink"),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            book(seeded, "2027-03-01T17:00", "2027-03-01T18:30", rink_id=7, **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code
    # The window must hold the game clock plus breaks.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:00")
    assert exc.value.code == "roller_hockey_window_too_short"
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T17:00",
            "2027-03-01T18:25",
            purpose="tournament",
            linesman="Sue Second",
            extra_time_minutes=5,
            penalty_shootout=True,
        )
    assert exc.value.code == "roller_hockey_window_too_short"
    assert roller_hockey.list_bookings(seeded) == []
    # Boundaries play: a tournament with shootout in exactly
    # the minimum window, junior coaching, masters, women,
    # outdoor wind at the limit, two-a-side on training.
    book(
        seeded,
        "2027-03-01T17:00",
        "2027-03-01T18:35",
        purpose="tournament",
        linesman="Sue Second",
        extra_time_minutes=5,
        penalty_shootout=True,
    )
    book(
        seeded,
        "2027-03-02T17:00",
        "2027-03-02T18:00",
        division="junior",
        youngest_age=10,
        coach="Sam Coach",
        period_minutes=12,
        helmets_used=20,
    )
    book(seeded, "2027-03-03T17:00", "2027-03-03T18:30", division="masters", youngest_age=35)
    book(seeded, "2027-03-04T17:00", "2027-03-04T18:05", division="women", period_minutes=15)
    book(
        seeded, "2027-03-01T17:00", "2027-03-01T18:30", rink_id=2, wind_knots=20, body_checking=True
    )
    book(
        seeded,
        "2027-03-01T17:00",
        "2027-03-01T18:00",
        rink_id=3,
        purpose="practice",
        referee="",
        keeper_kits_used=2,
        **two_a,
    )  # type: ignore[arg-type]
    # An unlit outdoor rink closes at 19:00, exactly allowed.
    practice = {
        **two_a,
        "purpose": "practice",
        "referee": "",
        "pucks_used": 1,
        "keeper_kits_used": 0,
    }
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-02T18:00", "2027-03-02T19:01", rink_id=3, **practice)  # type: ignore[arg-type]
    assert exc.value.code == "roller_hockey_rink_not_floodlit"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-02T23:00", "2027-03-03T00:30", rink_id=3, **practice)  # type: ignore[arg-type]
    assert exc.value.code == "roller_hockey_rink_not_floodlit"
    book(seeded, "2027-03-02T18:00", "2027-03-02T19:00", rink_id=3, **practice)  # type: ignore[arg-type]


def test_overlap_adjacency_and_length(seeded: sqlite3.Connection) -> None:
    make_rink(seeded)
    book(seeded, "2027-03-01T17:00", "2027-03-01T18:30")
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T18:00", "2027-03-01T19:30")
    assert exc.value.code == "roller_hockey_rink_occupied"
    # Adjacent windows do not clash.
    book(seeded, "2027-03-01T18:30", "2027-03-01T20:00")
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-02T13:00", "2027-03-02T17:01")
    assert exc.value.code == "roller_hockey_booking_too_long"
    # Exactly four hours is allowed.
    book(seeded, "2027-03-02T13:00", "2027-03-02T17:00")


def test_invoice_deposit_and_report(seeded: sqlite3.Connection) -> None:
    make_rink(seeded)
    booking = book(seeded, "2027-03-01T17:00", "2027-03-01T18:30")
    assert booking["puck_cents"] == 250
    assert booking["skate_cents"] == 600
    assert booking["keeper_kit_cents"] == 1000
    roller_hockey.transition_booking(seeded, ACTOR, 1, "completed")
    invoice = roller_hockey.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    # 1.5h bills 2 started hours at 4000, 3 pucks at 250,
    # 20 sticks at 500, 20 skates at 600, 20 helmets at 400,
    # 20 gloves at 200, 20 shin guards at 300, 2 keeper kits
    # at 1000.
    assert invoice["total_cents"] == 8000 + 750 + 10000 + 12000 + 8000 + 4000 + 6000 + 2000
    with pytest.raises(MoorwiseError) as exc:
        roller_hockey.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    assert exc.value.code == "roller_hockey_booking_already_invoiced"
    roller_hockey.settle_deposit(seeded, ACTOR, 1, "forfeited")
    report = roller_hockey.roller_hockey_report(seeded)
    assert report["rinks"] == 1
    assert report["rinks_by_kind"] == {"indoor": 1, "outdoor": 0}
    assert report["rinks_by_rink_size"] == {
        "championship": 1,
        "standard": 0,
        "training": 0,
    }
    assert report["rinks_by_surface"] == {
        "sport-court": 1,
        "polished-concrete": 0,
        "asphalt": 0,
        "acrylic": 0,
    }
    assert report["floodlit_rinks"] == 0
    assert report["scoreboard_rinks"] == 1
    assert report["goal_nets_rinks"] == 1
    assert report["boards_rinks"] == 1
    assert report["penalty_box_rinks"] == 1
    assert report["goals"] == 2
    assert report["spectator_seats"] == 2000
    assert report["changing_rooms"] == 8
    assert report["pucks_available"] == 36
    assert report["stick_sets"] == 30
    assert report["skate_pairs"] == 30
    assert report["helmet_sets"] == 30
    assert report["glove_sets"] == 30
    assert report["shin_guard_sets"] == 30
    assert report["keeper_kits"] == 4
    assert report["players"] == 20
    assert report["pucks_used"] == 3
    assert report["sticks_used"] == 20
    assert report["skates_used"] == 20
    assert report["helmets_used"] == 20
    assert report["gloves_used"] == 20
    assert report["shin_guards_used"] == 20
    assert report["keeper_kits_used"] == 2
    assert report["bookings_by_format"] == {
        "four-a-side": 1,
        "three-a-side": 0,
        "two-a-side": 0,
        "goalie-practice": 0,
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
        "masters": 0,
    }
    assert report["bookings_by_level"] == {
        "beginner": 0,
        "intermediate": 0,
        "advanced": 0,
        "all-levels": 1,
    }
    assert report["deposits_forfeited_cents"] == 6000


def test_cancelled_deposit_rules(seeded: sqlite3.Connection) -> None:
    make_rink(seeded)
    book(seeded, "2027-03-01T17:00", "2027-03-01T18:30")
    roller_hockey.transition_booking(seeded, ACTOR, 1, "cancelled")
    with pytest.raises(MoorwiseError) as exc:
        roller_hockey.settle_deposit(seeded, ACTOR, 1, "forfeited")
    assert exc.value.code == "roller_hockey_deposit_forfeit_needs_completed"
    roller_hockey.settle_deposit(seeded, ACTOR, 1, "returned")
    with pytest.raises(MoorwiseError) as exc:
        roller_hockey.settle_deposit(seeded, ACTOR, 1, "returned")
    assert exc.value.code == "roller_hockey_deposit_already_settled"
    # The cancelled window is free again; goalie practice
    # with no hire beyond one puck invoices hour plus puck.
    booking = roller_hockey.book_rink(
        seeded,
        ACTOR,
        rink_id=1,
        customer_id=1,
        starts_at="2027-03-01T17:00",
        ends_at="2027-03-01T18:00",
        players=2,
        format="goalie-practice",
        purpose="practice",
        period_minutes=12,
        goals_used=1,
        pucks_used=1,
    )
    assert booking["id"] == 2
    roller_hockey.transition_booking(seeded, ACTOR, 2, "completed")
    invoice = roller_hockey.invoice_booking(seeded, ACTOR, booking_id=2, due_date="2027-03-15")
    assert invoice["total_cents"] == 4000 + 250


def test_rink_status_guard(seeded: sqlite3.Connection) -> None:
    make_rink(seeded)
    book(seeded, "2999-03-01T17:00", "2999-03-01T18:30")
    with pytest.raises(MoorwiseError) as exc:
        roller_hockey.set_rink_status(seeded, ACTOR, 1, "maintenance")
    assert exc.value.code == "roller_hockey_rink_has_future_bookings"
    roller_hockey.transition_booking(seeded, ACTOR, 1, "cancelled")
    assert roller_hockey.set_rink_status(seeded, ACTOR, 1, "maintenance")["status"] == (
        "maintenance"
    )
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2999-03-02T17:00", "2999-03-02T18:30")
    assert exc.value.code == "roller_hockey_rink_not_available"
