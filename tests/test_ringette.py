import sqlite3

import pytest

from harborlog import ringette
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def make_rink(
    conn: sqlite3.Connection,
    code: str = "RG1",
    kind: str = "indoor",
    rink_size: str = "championship",
    surface: str = "artificial-ice",
    capacity: int = 36,
    length_cm: int = 6100,
    width_cm: int = 2600,
    ceiling_cm: int = 900,
    goals: int = 2,
    spectator_seats: int = 2000,
    changing_rooms: int = 8,
    penalty_boxes: int = 2,
    floodlit: bool = False,
    scoreboard: bool = True,
    shot_clock: bool = True,
    goal_nets: bool = True,
    boards: bool = True,
    free_play_lines: bool = True,
    resurfacer: bool = True,
    rings_available: int = 36,
    stick_sets: int = 36,
    skate_pairs: int = 36,
    helmet_sets: int = 36,
    glove_sets: int = 36,
    bib_sets: int = 36,
    keeper_kits: int = 4,
) -> dict[str, object]:
    return ringette.create_rink(
        conn,
        ACTOR,
        code=code,
        name="Harbour ringette rink",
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
        penalty_boxes=penalty_boxes,
        floodlit=floodlit,
        scoreboard=scoreboard,
        shot_clock=shot_clock,
        goal_nets=goal_nets,
        boards=boards,
        free_play_lines=free_play_lines,
        resurfacer=resurfacer,
        rings_available=rings_available,
        stick_sets=stick_sets,
        skate_pairs=skate_pairs,
        helmet_sets=helmet_sets,
        glove_sets=glove_sets,
        bib_sets=bib_sets,
        keeper_kits=keeper_kits,
        hourly_cents=5000,
        deposit_cents=8000,
        ring_cents=200,
        stick_cents=600,
        skate_cents=700,
        helmet_cents=400,
        glove_cents=300,
        bib_cents=150,
        keeper_kit_cents=1200,
    )


def make_standard_rink(conn: sqlite3.Connection, code: str = "RG2") -> dict[str, object]:
    return make_rink(
        conn,
        code=code,
        rink_size="standard",
        capacity=28,
        length_cm=5000,
        width_cm=2200,
        spectator_seats=500,
        rings_available=24,
        stick_sets=28,
        skate_pairs=28,
        helmet_sets=28,
        glove_sets=28,
        bib_sets=28,
    )


def make_training_rink(conn: sqlite3.Connection, code: str = "RG3") -> dict[str, object]:
    return make_rink(
        conn,
        code=code,
        rink_size="training",
        surface="synthetic-ice",
        capacity=20,
        length_cm=3600,
        width_cm=1800,
        goals=1,
        spectator_seats=0,
        changing_rooms=2,
        penalty_boxes=0,
        scoreboard=False,
        shot_clock=False,
        goal_nets=False,
        boards=False,
        free_play_lines=False,
        resurfacer=False,
        rings_available=12,
        stick_sets=20,
        skate_pairs=20,
        helmet_sets=20,
        glove_sets=20,
        bib_sets=20,
        keeper_kits=2,
    )


def make_outdoor_rink(conn: sqlite3.Connection, code: str = "RG4") -> dict[str, object]:
    return make_rink(
        conn,
        code=code,
        kind="outdoor",
        surface="natural-ice",
        ceiling_cm=0,
        floodlit=True,
    )


def book(
    conn: sqlite3.Connection,
    starts: str,
    ends: str,
    players: int = 12,
    rink_id: int = 1,
    format: str = "six-a-side",
    purpose: str = "match",
    division: str = "women",
    level: str = "all-levels",
    coach: str = "",
    referee: str = "Rae Referee",
    second_referee: str = "",
    youngest_age: int = 0,
    halves: int = 2,
    half_minutes: int = 20,
    extra_time_minutes: int = 0,
    penalty_shootout: bool = False,
    shot_clock_seconds: int = 30,
    free_play_lines: bool = True,
    sin_bin: bool = False,
    ice_resurfaced: bool = True,
    goals_used: int = 2,
    wind_knots: int = 0,
    rings_used: int = 2,
    sticks_used: int = 12,
    skates_used: int = 12,
    helmets_used: int = 12,
    gloves_used: int = 12,
    bibs_used: int = 12,
    keeper_kits_used: int = 2,
) -> dict[str, object]:
    return ringette.book_rink(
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
        second_referee=second_referee,
        youngest_age=youngest_age,
        halves=halves,
        half_minutes=half_minutes,
        extra_time_minutes=extra_time_minutes,
        penalty_shootout=penalty_shootout,
        shot_clock_seconds=shot_clock_seconds,
        free_play_lines=free_play_lines,
        sin_bin=sin_bin,
        ice_resurfaced=ice_resurfaced,
        goals_used=goals_used,
        wind_knots=wind_knots,
        rings_used=rings_used,
        sticks_used=sticks_used,
        skates_used=skates_used,
        helmets_used=helmets_used,
        gloves_used=gloves_used,
        bibs_used=bibs_used,
        keeper_kits_used=keeper_kits_used,
    )


def test_rink_crud_and_duplicate_code(seeded: sqlite3.Connection) -> None:
    rink = make_rink(seeded)
    assert rink["kind"] == "indoor"
    assert rink["rink_size"] == "championship"
    assert ringette.get_rink(seeded, 1)["code"] == "RG1"
    make_standard_rink(seeded)
    make_training_rink(seeded)
    make_outdoor_rink(seeded)
    assert [r["code"] for r in ringette.list_rinks(seeded, kind="outdoor")] == ["RG4"]
    with pytest.raises(MoorwiseError) as exc:
        make_rink(seeded)
    assert exc.value.code == "duplicate_ringette_code"


def test_rink_validation(seeded: sqlite3.Connection) -> None:
    for kwargs, code in [
        ({"kind": "covered"}, "invalid_choice"),
        ({"rink_size": "olympic"}, "invalid_choice"),
        ({"surface": "grass"}, "invalid_choice"),
        ({"surface": "natural-ice"}, "ringette_natural_ice_needs_outdoor"),
        ({"surface": "synthetic-ice"}, "ringette_synthetic_ice_needs_small_rink"),
        ({"capacity": 23}, "invalid_ringette_capacity"),
        ({"capacity": 37}, "invalid_ringette_capacity"),
        ({"capacity": True}, "invalid_ringette_capacity"),
        (
            {
                "rink_size": "standard",
                "capacity": 29,
                "length_cm": 5000,
                "width_cm": 2200,
                "stick_sets": 28,
                "skate_pairs": 28,
                "helmet_sets": 28,
                "glove_sets": 28,
                "bib_sets": 28,
            },
            "invalid_ringette_capacity",
        ),
        ({"length_cm": 5599}, "invalid_ringette_length_cm"),
        ({"length_cm": 6401}, "invalid_ringette_length_cm"),
        ({"width_cm": 2399}, "invalid_ringette_width_cm"),
        ({"width_cm": 2801}, "invalid_ringette_width_cm"),
        ({"goals": 1}, "invalid_ringette_goals"),
        ({"goals": 3}, "invalid_ringette_goals"),
        ({"ceiling_cm": 599}, "invalid_ringette_ceiling_cm"),
        ({"ceiling_cm": 1501}, "invalid_ringette_ceiling_cm"),
        ({"ceiling_cm": 0}, "invalid_ringette_ceiling_cm"),
        (
            {"kind": "outdoor", "surface": "natural-ice", "ceiling_cm": 900},
            "invalid_ringette_ceiling_cm",
        ),
        ({"floodlit": True}, "ringette_indoor_not_floodlit"),
        ({"floodlit": 1}, "invalid_ringette_floodlit"),
        ({"spectator_seats": 2001}, "invalid_ringette_spectator_seats"),
        ({"changing_rooms": 9}, "invalid_ringette_changing_rooms"),
        ({"penalty_boxes": 3}, "invalid_ringette_penalty_boxes"),
        ({"scoreboard": 1}, "invalid_ringette_scoreboard"),
        ({"shot_clock": 1}, "invalid_ringette_shot_clock"),
        ({"goal_nets": 1}, "invalid_ringette_goal_nets"),
        ({"boards": False}, "ringette_rink_needs_boards"),
        ({"free_play_lines": 1}, "invalid_ringette_free_play_lines"),
        ({"resurfacer": 1}, "invalid_ringette_resurfacer"),
        ({"scoreboard": False}, "ringette_shot_clock_needs_scoreboard"),
        (
            {"scoreboard": False, "shot_clock": False},
            "ringette_penalty_boxes_need_scoreboard",
        ),
        ({"rings_available": 37}, "invalid_ringette_rings_available"),
        ({"keeper_kits": 5}, "invalid_ringette_keeper_kits"),
        ({"stick_sets": 37}, "invalid_ringette_stick_sets"),
        ({"skate_pairs": 37}, "invalid_ringette_skate_pairs"),
        ({"helmet_sets": 37}, "invalid_ringette_helmet_sets"),
        ({"glove_sets": 37}, "invalid_ringette_glove_sets"),
        ({"bib_sets": True}, "invalid_ringette_bib_sets"),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            make_rink(seeded, **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code, kwargs
    # Boundaries are allowed: smallest outdoor training rink,
    # one goal, no boards.
    rink = make_rink(
        seeded,
        kind="outdoor",
        rink_size="training",
        surface="natural-ice",
        capacity=8,
        length_cm=3000,
        width_cm=1500,
        ceiling_cm=0,
        goals=1,
        spectator_seats=0,
        changing_rooms=0,
        penalty_boxes=0,
        scoreboard=False,
        shot_clock=False,
        goal_nets=False,
        boards=False,
        free_play_lines=False,
        resurfacer=False,
        rings_available=0,
        stick_sets=8,
        skate_pairs=8,
        helmet_sets=8,
        glove_sets=8,
        bib_sets=8,
        keeper_kits=0,
    )
    assert rink["capacity"] == 8


def test_booking_gates(seeded: sqlite3.Connection) -> None:
    make_rink(seeded)
    for kwargs, code in [
        ({"format": "five-a-side"}, "invalid_choice"),
        ({"purpose": "friendly"}, "invalid_choice"),
        ({"division": "men"}, "invalid_choice"),
        ({"level": "elite"}, "invalid_choice"),
        (
            {
                "format": "goalkeeper-practice",
                "goals_used": 1,
                "half_minutes": 15,
                "keeper_kits_used": 2,
            },
            "ringette_goalkeeper_practice_not_competitive",
        ),
        ({"purpose": "coaching"}, "ringette_coaching_needs_coach"),
        ({"level": "advanced"}, "ringette_advanced_needs_coach"),
        ({"referee": ""}, "ringette_match_needs_referee"),
        ({"purpose": "tournament"}, "ringette_tournament_needs_second_referee"),
        (
            {"purpose": "tournament", "second_referee": "rae referee"},
            "ringette_second_referee_is_referee",
        ),
        (
            {
                "purpose": "tournament",
                "second_referee": "Sue Second",
                "level": "beginner",
            },
            "ringette_beginner_tournament",
        ),
        ({"players": 11}, "invalid_ringette_players"),
        ({"players": True}, "invalid_ringette_players"),
        (
            {"format": "four-a-side", "players": 7, "half_minutes": 18},
            "invalid_ringette_players",
        ),
        ({"youngest_age": 5}, "ringette_too_young"),
        ({"youngest_age": 121}, "invalid_ringette_youngest_age"),
        ({"youngest_age": 10, "half_minutes": 15}, "ringette_junior_needs_coach"),
        ({"division": "junior"}, "ringette_junior_division_age"),
        ({"division": "junior", "youngest_age": 18}, "ringette_junior_division_age"),
        ({"division": "masters", "youngest_age": 34}, "ringette_masters_division_age"),
        ({"halves": 0}, "invalid_ringette_halves"),
        ({"halves": 3}, "invalid_ringette_halves"),
        ({"halves": 1}, "invalid_ringette_halves"),
        ({"half_minutes": 14}, "invalid_ringette_half_minutes"),
        ({"half_minutes": 26}, "invalid_ringette_half_minutes"),
        ({"half_minutes": 17}, "invalid_ringette_half_minutes"),
        ({"half_minutes": 18}, "invalid_ringette_half_minutes"),
        (
            {
                "format": "four-a-side",
                "players": 8,
                "sticks_used": 8,
                "skates_used": 8,
                "helmets_used": 8,
                "gloves_used": 8,
                "bibs_used": 8,
            },
            "invalid_ringette_half_minutes",
        ),
        (
            {
                "format": "goalkeeper-practice",
                "purpose": "practice",
                "referee": "",
                "players": 4,
                "goals_used": 1,
                "half_minutes": 18,
                "rings_used": 1,
                "sticks_used": 4,
                "skates_used": 4,
                "helmets_used": 4,
                "gloves_used": 4,
                "bibs_used": 4,
                "keeper_kits_used": 1,
                "ice_resurfaced": False,
                "shot_clock_seconds": 0,
                "free_play_lines": False,
            },
            "invalid_ringette_half_minutes",
        ),
        (
            {"youngest_age": 10, "coach": "Sam Coach", "half_minutes": 18},
            "invalid_ringette_half_minutes",
        ),
        (
            {"division": "junior", "youngest_age": 14, "half_minutes": 20},
            "invalid_ringette_half_minutes",
        ),
        ({"extra_time_minutes": 11}, "invalid_ringette_extra_time_minutes"),
        ({"extra_time_minutes": 7}, "invalid_ringette_extra_time_minutes"),
        ({"extra_time_minutes": 5}, "ringette_extra_time_needs_tournament"),
        ({"penalty_shootout": 1}, "invalid_ringette_penalty_shootout"),
        ({"penalty_shootout": True}, "ringette_shootout_needs_tournament"),
        (
            {"purpose": "tournament", "second_referee": "Sue Second", "penalty_shootout": True},
            "ringette_shootout_needs_extra_time",
        ),
        ({"shot_clock_seconds": 31}, "invalid_ringette_shot_clock_seconds"),
        ({"shot_clock_seconds": 24}, "invalid_ringette_shot_clock_seconds"),
        ({"shot_clock_seconds": 0}, "ringette_match_needs_shot_clock"),
        ({"free_play_lines": False}, "ringette_match_needs_free_play_lines"),
        ({"free_play_lines": 1}, "invalid_ringette_free_play_lines"),
        (
            {"purpose": "practice", "referee": "", "sin_bin": True},
            "ringette_sin_bin_competitive",
        ),
        ({"sin_bin": 1}, "invalid_ringette_sin_bin"),
        ({"ice_resurfaced": False}, "ringette_match_needs_resurfaced_ice"),
        ({"ice_resurfaced": 1}, "invalid_ringette_ice_resurfaced"),
        ({"goals_used": 0}, "invalid_ringette_goals_used"),
        ({"goals_used": 3}, "invalid_ringette_goals_used"),
        ({"goals_used": 1}, "invalid_ringette_goals_used"),
        ({"wind_knots": 61}, "invalid_ringette_wind_knots"),
        ({"rings_used": 0}, "invalid_ringette_rings_used"),
        ({"rings_used": 13}, "invalid_ringette_rings_used"),
        ({"rings_used": 1}, "ringette_match_needs_rings"),
        ({"keeper_kits_used": 5}, "invalid_ringette_keeper_kits_used"),
        ({"keeper_kits_used": 1}, "ringette_match_needs_keeper_kits"),
        (
            {
                "format": "goalkeeper-practice",
                "purpose": "practice",
                "referee": "",
                "players": 4,
                "goals_used": 1,
                "half_minutes": 15,
                "rings_used": 1,
                "sticks_used": 4,
                "skates_used": 4,
                "helmets_used": 4,
                "gloves_used": 4,
                "bibs_used": 4,
                "keeper_kits_used": 3,
                "ice_resurfaced": False,
                "shot_clock_seconds": 0,
                "free_play_lines": False,
            },
            "invalid_ringette_keeper_kits_used",
        ),
        ({"sticks_used": 13}, "invalid_ringette_sticks_used"),
        ({"skates_used": 13}, "invalid_ringette_skates_used"),
        ({"helmets_used": 13}, "invalid_ringette_helmets_used"),
        ({"gloves_used": 13}, "invalid_ringette_gloves_used"),
        ({"bibs_used": 13}, "invalid_ringette_bibs_used"),
        ({"sticks_used": 11}, "ringette_match_needs_sticks"),
        ({"skates_used": 11}, "ringette_match_needs_skates"),
        ({"helmets_used": 11}, "ringette_match_needs_helmets"),
        (
            {
                "purpose": "practice",
                "referee": "",
                "youngest_age": 17,
                "helmets_used": 11,
                "ice_resurfaced": False,
            },
            "ringette_junior_needs_helmets",
        ),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            book(seeded, "2027-03-01T17:00", "2027-03-01T19:00", **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code, kwargs
    assert ringette.list_bookings(seeded) == []


def test_rink_gates_and_window(seeded: sqlite3.Connection) -> None:
    make_rink(seeded)
    make_standard_rink(seeded)
    make_training_rink(seeded)
    make_outdoor_rink(seeded)
    for kwargs, code in [
        ({"rink_id": 3}, "ringette_format_needs_full_ice"),
        (
            {
                "rink_id": 1,
                "format": "four-a-side",
                "players": 8,
                "half_minutes": 18,
                "sticks_used": 8,
                "skates_used": 8,
                "helmets_used": 8,
                "gloves_used": 8,
                "bibs_used": 8,
            },
            "ringette_format_needs_small_ice",
        ),
        (
            {
                "rink_id": 2,
                "format": "goalkeeper-practice",
                "purpose": "practice",
                "referee": "",
                "players": 4,
                "goals_used": 1,
                "half_minutes": 15,
                "rings_used": 1,
                "sticks_used": 4,
                "skates_used": 4,
                "helmets_used": 4,
                "gloves_used": 4,
                "bibs_used": 4,
                "keeper_kits_used": 1,
                "ice_resurfaced": False,
                "shot_clock_seconds": 0,
                "free_play_lines": False,
            },
            "ringette_goalkeeper_practice_needs_training",
        ),
        (
            {
                "players": 37,
                "sticks_used": 37,
                "skates_used": 37,
                "helmets_used": 37,
                "gloves_used": 37,
                "bibs_used": 37,
            },
            "ringette_rink_too_small",
        ),
        ({"wind_knots": 10}, "ringette_indoor_wind"),
        ({"rink_id": 4, "wind_knots": 26}, "ringette_wind_too_strong"),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            book(seeded, "2027-03-01T17:00", "2027-03-01T19:00", **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code, kwargs
    # Fittings gates, one at a time.
    for field, kwargs, code in [
        (
            "scoreboard",
            {"scoreboard": False, "shot_clock": False, "penalty_boxes": 0},
            "ringette_match_needs_scoreboard",
        ),
        ("goal_nets", {"goal_nets": False}, "ringette_match_needs_goal_nets"),
        ("shot_clock", {"shot_clock": False}, "ringette_shot_clock_beyond_rink"),
        ("free_play_lines", {"free_play_lines": False}, "ringette_free_play_lines_beyond_rink"),
        ("resurfacer", {"resurfacer": False}, "ringette_resurfaced_needs_resurfacer"),
        ("penalty_boxes", {"penalty_boxes": 0}, "ringette_sin_bin_needs_penalty_box"),
    ]:
        rink = make_rink(seeded, code=f"RG-{field}", **kwargs)  # type: ignore[arg-type]
        with pytest.raises(MoorwiseError) as exc:
            book(
                seeded,
                "2027-03-01T17:00",
                "2027-03-01T19:00",
                rink_id=int(rink["id"]),
                sin_bin=True,
            )  # type: ignore[arg-type]
        assert exc.value.code == code, field
    # Inventory gates, one item at a time.
    for field, kwargs in [
        ("rings", {"rings_available": 1}),
        ("sticks", {"stick_sets": 11}),
        ("skates", {"skate_pairs": 11}),
        ("helmets", {"helmet_sets": 11}),
        ("gloves", {"glove_sets": 11}),
        ("bibs", {"bib_sets": 11}),
        ("keeper_kits", {"keeper_kits": 1}),
    ]:
        rink = make_rink(seeded, code=f"RG-inv-{field}", **kwargs)  # type: ignore[arg-type]
        with pytest.raises(MoorwiseError) as exc:
            book(seeded, "2027-03-01T17:00", "2027-03-01T19:00", rink_id=int(rink["id"]))  # type: ignore[arg-type]
        assert exc.value.code == f"ringette_{field}_exceed_rink", field
    # Goals gate: goalkeeper practice at a one-goal training
    # rink asking for both goals is refused by format first.
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T17:00",
            "2027-03-01T18:00",
            rink_id=3,
            format="goalkeeper-practice",
            purpose="practice",
            referee="",
            players=4,
            goals_used=2,
            half_minutes=15,
            rings_used=1,
            sticks_used=4,
            skates_used=4,
            helmets_used=4,
            gloves_used=4,
            bibs_used=4,
            keeper_kits_used=1,
            ice_resurfaced=False,
            shot_clock_seconds=0,
            free_play_lines=False,
        )
    assert exc.value.code == "invalid_ringette_goals_used"
    # Four-a-side on the one-goal training rink asking for
    # both goals is refused by the fitted-goals gate.
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T17:00",
            "2027-03-01T18:00",
            rink_id=3,
            format="four-a-side",
            players=8,
            half_minutes=18,
            sticks_used=8,
            skates_used=8,
            helmets_used=8,
            gloves_used=8,
            bibs_used=8,
        )
    assert exc.value.code == "ringette_goals_beyond_rink"
    # Unlit outdoor rink closes at 19:00; exactly 19:00 at the
    # wind limit plays.
    unlit = make_rink(
        seeded, code="RG-unlit", kind="outdoor", surface="natural-ice", ceiling_cm=0, floodlit=False
    )
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded, "2027-03-01T18:00", "2027-03-01T19:01", rink_id=int(unlit["id"]), wind_knots=25
        )  # type: ignore[arg-type]
    assert exc.value.code == "ringette_rink_not_floodlit"
    evening = book(
        seeded, "2027-03-01T18:00", "2027-03-01T19:00", rink_id=int(unlit["id"]), wind_knots=25
    )  # type: ignore[arg-type]
    assert evening["wind_knots"] == 25
    # Window gates: too short for the game clock plus breaks,
    # overlap refused, adjacency allowed, over four hours.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T17:59")
    assert exc.value.code == "ringette_window_too_short"
    first = book(seeded, "2027-03-01T17:00", "2027-03-01T18:00")
    assert first["id"] == 2
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:30", "2027-03-01T18:30")
    assert exc.value.code == "ringette_rink_occupied"
    adjacent = book(seeded, "2027-03-01T18:00", "2027-03-01T19:00")
    assert adjacent["id"] == 3
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-02T17:00",
            "2027-03-02T21:01",
            purpose="practice",
            referee="",
            rings_used=1,
            keeper_kits_used=0,
            ice_resurfaced=False,
        )
    assert exc.value.code == "ringette_booking_too_long"
    exact = book(
        seeded,
        "2027-03-02T17:00",
        "2027-03-02T21:00",
        purpose="practice",
        referee="",
        rings_used=1,
        keeper_kits_used=0,
        ice_resurfaced=False,
    )
    assert exact["id"] == 4


def test_invoice_deposit_and_report(seeded: sqlite3.Connection) -> None:
    make_rink(seeded)
    booking = book(
        seeded,
        "2027-03-01T17:00",
        "2027-03-01T18:20",
        purpose="tournament",
        level="advanced",
        coach="Sam Coach",
        second_referee="Sue Second",
        extra_time_minutes=10,
        penalty_shootout=True,
        sin_bin=True,
    )
    assert booking["ring_cents"] == 200
    assert booking["stick_cents"] == 600
    assert booking["keeper_kit_cents"] == 1200
    ringette.transition_booking(seeded, ACTOR, 1, "completed")
    invoice = ringette.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    # 1.5h bills 2 started hours at 5000, 2 rings at 200,
    # 12 sticks at 600, 12 skates at 700, 12 helmets at 400,
    # 12 gloves at 300, 12 bibs at 150, 2 goalkeeper kits
    # at 1200.
    assert invoice["total_cents"] == (10000 + 400 + 7200 + 8400 + 4800 + 3600 + 1800 + 2400)
    with pytest.raises(MoorwiseError) as exc:
        ringette.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    assert exc.value.code == "ringette_booking_already_invoiced"
    ringette.settle_deposit(seeded, ACTOR, 1, "forfeited")
    report = ringette.ringette_report(seeded)
    assert report["rinks"] == 1
    assert report["rinks_by_kind"] == {"indoor": 1, "outdoor": 0}
    assert report["rinks_by_rink_size"] == {
        "championship": 1,
        "standard": 0,
        "training": 0,
    }
    assert report["rinks_by_surface"] == {
        "natural-ice": 0,
        "artificial-ice": 1,
        "synthetic-ice": 0,
    }
    assert report["scoreboard_rinks"] == 1
    assert report["shot_clock_rinks"] == 1
    assert report["free_play_lines_rinks"] == 1
    assert report["goals"] == 2
    assert report["spectator_seats"] == 2000
    assert report["rings_available"] == 36
    assert report["stick_sets"] == 36
    assert report["keeper_kits"] == 4
    assert report["players"] == 12
    assert report["rings_used"] == 2
    assert report["sticks_used"] == 12
    assert report["keeper_kits_used"] == 2
    assert report["bookings_by_format"] == {
        "six-a-side": 1,
        "four-a-side": 0,
        "goalkeeper-practice": 0,
    }
    assert report["bookings_by_purpose"] == {
        "match": 0,
        "practice": 0,
        "coaching": 0,
        "tournament": 1,
    }
    assert report["bookings_by_division"] == {
        "women": 1,
        "mixed": 0,
        "junior": 0,
        "masters": 0,
    }
    assert report["bookings_by_level"] == {
        "beginner": 0,
        "intermediate": 0,
        "advanced": 1,
        "all-levels": 0,
    }
    assert report["deposits_forfeited_cents"] == 8000


def test_cancelled_deposit_rules(seeded: sqlite3.Connection) -> None:
    make_rink(seeded)
    make_training_rink(seeded)
    book(seeded, "2027-03-01T17:00", "2027-03-01T19:00")
    ringette.transition_booking(seeded, ACTOR, 1, "cancelled")
    with pytest.raises(MoorwiseError) as exc:
        ringette.settle_deposit(seeded, ACTOR, 1, "forfeited")
    assert exc.value.code == "ringette_deposit_forfeit_needs_completed"
    ringette.settle_deposit(seeded, ACTOR, 1, "returned")
    with pytest.raises(MoorwiseError) as exc:
        ringette.settle_deposit(seeded, ACTOR, 1, "returned")
    assert exc.value.code == "ringette_deposit_already_settled"
    # Junior goalkeeper practice on the training rink with no
    # shot clock invoices hour plus hire.
    booking = ringette.book_rink(
        seeded,
        ACTOR,
        rink_id=2,
        customer_id=1,
        starts_at="2027-03-01T17:00",
        ends_at="2027-03-01T18:00",
        players=4,
        format="goalkeeper-practice",
        purpose="coaching",
        division="junior",
        coach="Sam Coach",
        youngest_age=10,
        halves=2,
        half_minutes=15,
        shot_clock_seconds=0,
        goals_used=1,
        rings_used=1,
        sticks_used=4,
        skates_used=4,
        helmets_used=4,
        gloves_used=4,
        bibs_used=4,
        keeper_kits_used=1,
    )
    assert booking["id"] == 2
    ringette.transition_booking(seeded, ACTOR, 2, "completed")
    invoice = ringette.invoice_booking(seeded, ACTOR, booking_id=2, due_date="2027-03-15")
    assert invoice["total_cents"] == 5000 + 200 + 2400 + 2800 + 1600 + 1200 + 600 + 1200


def test_rink_status_guard(seeded: sqlite3.Connection) -> None:
    make_rink(seeded)
    book(seeded, "2999-03-01T17:00", "2999-03-01T19:00")
    with pytest.raises(MoorwiseError) as exc:
        ringette.set_rink_status(seeded, ACTOR, 1, "maintenance")
    assert exc.value.code == "ringette_rink_has_future_bookings"
    ringette.transition_booking(seeded, ACTOR, 1, "cancelled")
    assert ringette.set_rink_status(seeded, ACTOR, 1, "maintenance")["status"] == "maintenance"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2999-03-02T17:00", "2999-03-02T19:00")
    assert exc.value.code == "ringette_rink_not_available"
