import sqlite3

import pytest

from harborlog import broomball
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def make_rink(
    conn: sqlite3.Connection,
    code: str = "BB1",
    kind: str = "indoor",
    rink_size: str = "full",
    surface: str = "artificial-ice",
    capacity: int = 36,
    length_cm: int = 6100,
    width_cm: int = 2600,
    ceiling_cm: int = 1000,
    goals: int = 2,
    spectator_seats: int = 2000,
    changing_rooms: int = 8,
    floodlit: bool = False,
    scoreboard: bool = True,
    goal_nets: bool = True,
    boards: bool = True,
    penalty_box: bool = True,
    resurfacer: bool = True,
    balls_available: int = 24,
    broom_sets: int = 36,
    shoe_pairs: int = 36,
    helmet_sets: int = 36,
    bib_sets: int = 36,
    keeper_kits: int = 4,
) -> dict[str, object]:
    return broomball.create_rink(
        conn,
        ACTOR,
        code=code,
        name="Harbour broomball rink",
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
        resurfacer=resurfacer,
        balls_available=balls_available,
        broom_sets=broom_sets,
        shoe_pairs=shoe_pairs,
        helmet_sets=helmet_sets,
        bib_sets=bib_sets,
        keeper_kits=keeper_kits,
        hourly_cents=5000,
        deposit_cents=8000,
        ball_cents=250,
        broom_cents=600,
        shoe_cents=700,
        helmet_cents=400,
        bib_cents=150,
        keeper_kit_cents=1200,
    )


def make_small_rink(conn: sqlite3.Connection, code: str = "BB2") -> dict[str, object]:
    return make_rink(
        conn,
        code=code,
        kind="outdoor",
        rink_size="small",
        surface="natural-ice",
        capacity=24,
        length_cm=4500,
        width_cm=2200,
        ceiling_cm=0,
        spectator_seats=500,
        changing_rooms=4,
        floodlit=True,
        balls_available=12,
        broom_sets=24,
        shoe_pairs=24,
        helmet_sets=24,
        bib_sets=24,
    )


def make_training_rink(conn: sqlite3.Connection, code: str = "BB3") -> dict[str, object]:
    return make_rink(
        conn,
        code=code,
        rink_size="training",
        surface="synthetic-ice",
        capacity=18,
        length_cm=3000,
        width_cm=1500,
        ceiling_cm=800,
        goals=1,
        spectator_seats=0,
        changing_rooms=0,
        scoreboard=False,
        goal_nets=False,
        boards=False,
        penalty_box=False,
        resurfacer=False,
        balls_available=12,
        broom_sets=18,
        shoe_pairs=18,
        helmet_sets=18,
        bib_sets=18,
        keeper_kits=2,
    )


def book(
    conn: sqlite3.Connection,
    starts: str,
    ends: str,
    players: int = 12,
    rink_id: int = 1,
    format: str = "six-a-side",
    purpose: str = "match",
    division: str = "mixed",
    level: str = "all-levels",
    coach: str = "",
    referee: str = "Rae Referee",
    second_referee: str = "",
    youngest_age: int = 0,
    halves: int = 2,
    half_minutes: int = 18,
    extra_time_minutes: int = 0,
    penalty_shootout: bool = False,
    ice_resurfaced: bool = True,
    goals_used: int = 2,
    wind_knots: int = 0,
    balls_used: int = 2,
    brooms_used: int = 12,
    shoes_used: int = 12,
    helmets_used: int = 12,
    bibs_used: int = 12,
    keeper_kits_used: int = 2,
) -> dict[str, object]:
    return broomball.book_rink(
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
        ice_resurfaced=ice_resurfaced,
        goals_used=goals_used,
        wind_knots=wind_knots,
        balls_used=balls_used,
        brooms_used=brooms_used,
        shoes_used=shoes_used,
        helmets_used=helmets_used,
        bibs_used=bibs_used,
        keeper_kits_used=keeper_kits_used,
    )


def test_rink_crud_and_duplicate_code(seeded: sqlite3.Connection) -> None:
    rink = make_rink(seeded)
    assert rink["rink_size"] == "full"
    assert rink["surface"] == "artificial-ice"
    assert broomball.get_rink(seeded, 1)["code"] == "BB1"
    make_small_rink(seeded)
    make_training_rink(seeded)
    assert [r["code"] for r in broomball.list_rinks(seeded, kind="outdoor")] == ["BB2"]
    with pytest.raises(MoorwiseError) as exc:
        make_rink(seeded)
    assert exc.value.code == "duplicate_broomball_code"


def test_rink_validation(seeded: sqlite3.Connection) -> None:
    for kwargs, code in [
        ({"kind": "covered"}, "invalid_choice"),
        ({"rink_size": "championship"}, "invalid_choice"),
        ({"surface": "parquet"}, "invalid_choice"),
        ({"surface": "natural-ice"}, "broomball_natural_ice_needs_outdoor"),
        ({"surface": "synthetic-ice"}, "broomball_synthetic_ice_needs_smaller_rink"),
        ({"capacity": 23}, "invalid_broomball_capacity"),
        ({"capacity": 37}, "invalid_broomball_capacity"),
        ({"capacity": True}, "invalid_broomball_capacity"),
        (
            {
                "rink_size": "small",
                "capacity": 29,
                "length_cm": 4500,
                "width_cm": 2200,
                "broom_sets": 24,
                "shoe_pairs": 24,
                "helmet_sets": 24,
                "bib_sets": 24,
            },
            "invalid_broomball_capacity",
        ),
        ({"length_cm": 5599}, "invalid_broomball_length_cm"),
        ({"length_cm": 6101}, "invalid_broomball_length_cm"),
        ({"width_cm": 2599}, "invalid_broomball_width_cm"),
        ({"width_cm": 3001}, "invalid_broomball_width_cm"),
        ({"goals": 0}, "invalid_broomball_goals"),
        ({"goals": 1}, "invalid_broomball_goals"),
        ({"goals": 3}, "invalid_broomball_goals"),
        ({"ceiling_cm": 599}, "invalid_broomball_ceiling_cm"),
        ({"ceiling_cm": 1501}, "invalid_broomball_ceiling_cm"),
        ({"ceiling_cm": 0}, "invalid_broomball_ceiling_cm"),
        (
            {"kind": "outdoor", "ceiling_cm": 900},
            "invalid_broomball_ceiling_cm",
        ),
        ({"spectator_seats": 2001}, "invalid_broomball_spectator_seats"),
        ({"changing_rooms": 9}, "invalid_broomball_changing_rooms"),
        ({"floodlit": True}, "broomball_indoor_not_floodlit"),
        ({"scoreboard": 1}, "invalid_broomball_scoreboard"),
        ({"goal_nets": 1}, "invalid_broomball_goal_nets"),
        ({"boards": False}, "broomball_rink_needs_boards"),
        ({"scoreboard": False}, "broomball_penalty_box_needs_scoreboard"),
        ({"balls_available": 25}, "invalid_broomball_balls_available"),
        ({"keeper_kits": 5}, "invalid_broomball_keeper_kits"),
        ({"broom_sets": 37}, "invalid_broomball_broom_sets"),
        ({"shoe_pairs": 37}, "invalid_broomball_shoe_pairs"),
        ({"helmet_sets": True}, "invalid_broomball_helmet_sets"),
        ({"bib_sets": 37}, "invalid_broomball_bib_sets"),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            make_rink(seeded, **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code, kwargs
    # Boundaries are allowed: smallest training rink, one goal.
    rink = make_rink(
        seeded,
        rink_size="training",
        surface="synthetic-ice",
        capacity=10,
        length_cm=2500,
        width_cm=1200,
        ceiling_cm=600,
        goals=1,
        spectator_seats=0,
        changing_rooms=0,
        scoreboard=False,
        goal_nets=False,
        boards=False,
        penalty_box=False,
        resurfacer=False,
        balls_available=0,
        broom_sets=10,
        shoe_pairs=10,
        helmet_sets=10,
        bib_sets=10,
        keeper_kits=0,
    )
    assert rink["capacity"] == 10


def test_booking_gates(seeded: sqlite3.Connection) -> None:
    make_rink(seeded)
    make_small_rink(seeded)
    make_training_rink(seeded)
    for kwargs, code in [
        ({"format": "five-a-side"}, "invalid_choice"),
        ({"purpose": "friendly"}, "invalid_choice"),
        ({"division": "open"}, "invalid_choice"),
        ({"level": "elite"}, "invalid_choice"),
        (
            {"format": "goalkeeper-practice", "goals_used": 1, "half_minutes": 12},
            "broomball_goalkeeper_practice_not_competitive",
        ),
        ({"purpose": "coaching"}, "broomball_coaching_needs_coach"),
        ({"level": "advanced"}, "broomball_advanced_needs_coach"),
        ({"referee": ""}, "broomball_match_needs_referee"),
        ({"purpose": "tournament"}, "broomball_tournament_needs_second_referee"),
        (
            {"purpose": "tournament", "second_referee": "rae referee"},
            "broomball_second_referee_is_referee",
        ),
        (
            {
                "purpose": "tournament",
                "second_referee": "Sue Second",
                "level": "beginner",
            },
            "broomball_beginner_tournament",
        ),
        ({"players": 11}, "invalid_broomball_players"),
        ({"players": True}, "invalid_broomball_players"),
        (
            {
                "format": "four-a-side",
                "players": 7,
                "half_minutes": 15,
                "brooms_used": 7,
                "shoes_used": 7,
                "helmets_used": 7,
                "bibs_used": 7,
            },
            "invalid_broomball_players",
        ),
        ({"youngest_age": 5}, "broomball_too_young"),
        ({"youngest_age": 121}, "invalid_broomball_youngest_age"),
        (
            {"youngest_age": 10, "half_minutes": 12},
            "broomball_junior_needs_coach",
        ),
        ({"division": "junior", "half_minutes": 15}, "broomball_junior_division_age"),
        (
            {"division": "junior", "youngest_age": 18, "half_minutes": 15},
            "broomball_junior_division_age",
        ),
        ({"division": "masters", "youngest_age": 34}, "broomball_masters_division_age"),
        ({"halves": 0}, "invalid_broomball_halves"),
        ({"halves": 3}, "invalid_broomball_halves"),
        ({"halves": 1}, "invalid_broomball_halves"),
        ({"half_minutes": 11}, "invalid_broomball_half_minutes"),
        ({"half_minutes": 21}, "invalid_broomball_half_minutes"),
        ({"half_minutes": 14}, "invalid_broomball_half_minutes"),
        ({"half_minutes": 15}, "invalid_broomball_half_minutes"),
        ({"half_minutes": 20}, "invalid_broomball_half_minutes"),
        ({"division": "women"}, "invalid_broomball_half_minutes"),
        ({"division": "junior", "youngest_age": 17}, "invalid_broomball_half_minutes"),
        (
            {
                "format": "four-a-side",
                "players": 8,
                "brooms_used": 8,
                "shoes_used": 8,
                "helmets_used": 8,
                "bibs_used": 8,
            },
            "invalid_broomball_half_minutes",
        ),
        (
            {
                "format": "goalkeeper-practice",
                "purpose": "practice",
                "referee": "",
                "players": 4,
                "goals_used": 1,
                "half_minutes": 15,
                "brooms_used": 4,
                "shoes_used": 4,
                "helmets_used": 4,
                "bibs_used": 4,
            },
            "invalid_broomball_half_minutes",
        ),
        (
            {"youngest_age": 10, "coach": "Sam Coach", "half_minutes": 15},
            "invalid_broomball_half_minutes",
        ),
        (
            {
                "format": "four-a-side",
                "players": 8,
                "youngest_age": 10,
                "coach": "Sam Coach",
                "half_minutes": 15,
                "brooms_used": 8,
                "shoes_used": 8,
                "helmets_used": 8,
                "bibs_used": 8,
            },
            "invalid_broomball_half_minutes",
        ),
        ({"extra_time_minutes": 11}, "invalid_broomball_extra_time_minutes"),
        ({"extra_time_minutes": 7}, "invalid_broomball_extra_time_minutes"),
        ({"extra_time_minutes": 5}, "broomball_extra_time_needs_tournament"),
        ({"penalty_shootout": 1}, "invalid_broomball_penalty_shootout"),
        ({"ice_resurfaced": 1}, "invalid_broomball_ice_resurfaced"),
        ({"penalty_shootout": True}, "broomball_shootout_needs_tournament"),
        (
            {
                "purpose": "tournament",
                "second_referee": "Sue Second",
                "penalty_shootout": True,
            },
            "broomball_shootout_needs_extra_time",
        ),
        ({"ice_resurfaced": False}, "broomball_match_needs_resurfaced_ice"),
        ({"goals_used": 0}, "invalid_broomball_goals_used"),
        ({"goals_used": 3}, "invalid_broomball_goals_used"),
        ({"goals_used": 1}, "invalid_broomball_goals_used"),
        ({"wind_knots": 61}, "invalid_broomball_wind_knots"),
        ({"balls_used": 0}, "invalid_broomball_balls_used"),
        ({"balls_used": 13}, "invalid_broomball_balls_used"),
        ({"balls_used": 1}, "broomball_match_needs_balls"),
        ({"keeper_kits_used": 5}, "invalid_broomball_keeper_kits_used"),
        ({"keeper_kits_used": 1}, "broomball_match_needs_keeper_kits"),
        (
            {
                "format": "goalkeeper-practice",
                "purpose": "practice",
                "referee": "",
                "players": 4,
                "goals_used": 1,
                "half_minutes": 12,
                "balls_used": 1,
                "brooms_used": 4,
                "shoes_used": 4,
                "helmets_used": 4,
                "bibs_used": 4,
                "keeper_kits_used": 3,
            },
            "invalid_broomball_keeper_kits_used",
        ),
        ({"brooms_used": 13}, "invalid_broomball_brooms_used"),
        ({"shoes_used": 13}, "invalid_broomball_shoes_used"),
        ({"helmets_used": 13}, "invalid_broomball_helmets_used"),
        ({"bibs_used": 13}, "invalid_broomball_bibs_used"),
        ({"brooms_used": 11}, "broomball_match_needs_brooms"),
        ({"shoes_used": 11}, "broomball_match_needs_shoes"),
        ({"helmets_used": 11}, "broomball_match_needs_helmets"),
        (
            {
                "purpose": "practice",
                "referee": "",
                "youngest_age": 17,
                "helmets_used": 11,
            },
            "broomball_junior_needs_helmets",
        ),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            book(seeded, "2027-03-01T17:00", "2027-03-01T19:00", **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code, kwargs
    assert broomball.list_bookings(seeded) == []


def test_rink_gates_and_window(seeded: sqlite3.Connection) -> None:
    make_rink(seeded)
    make_small_rink(seeded)
    make_training_rink(seeded)
    for kwargs, code in [
        ({"rink_id": 3}, "broomball_six_needs_full_rink"),
        (
            {
                "rink_id": 1,
                "format": "four-a-side",
                "players": 8,
                "half_minutes": 15,
                "brooms_used": 8,
                "shoes_used": 8,
                "helmets_used": 8,
                "bibs_used": 8,
            },
            "broomball_four_needs_small_rink",
        ),
        (
            {
                "rink_id": 3,
                "format": "goalkeeper-practice",
                "purpose": "practice",
                "referee": "",
                "players": 4,
                "goals_used": 2,
                "half_minutes": 12,
                "balls_used": 1,
                "brooms_used": 4,
                "shoes_used": 4,
                "helmets_used": 4,
                "bibs_used": 4,
                "keeper_kits_used": 1,
                "ice_resurfaced": False,
            },
            "invalid_broomball_goals_used",
        ),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            book(seeded, "2027-03-01T17:00", "2027-03-01T19:00", **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code
    # Goals gate: four-a-side asks for both goals on the
    # one-goal training rink.
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T17:00",
            "2027-03-01T19:00",
            rink_id=3,
            format="four-a-side",
            players=8,
            half_minutes=15,
            brooms_used=8,
            shoes_used=8,
            helmets_used=8,
            bibs_used=8,
        )
    assert exc.value.code == "broomball_goals_beyond_rink"
    # Fittings gates, one at a time.
    for field, kwargs in [
        ("scoreboard", {"scoreboard": False, "penalty_box": False}),
        ("goal_nets", {"goal_nets": False}),
        (
            "boards",
            {
                "rink_size": "training",
                "capacity": 18,
                "length_cm": 3000,
                "width_cm": 1500,
                "boards": False,
                "broom_sets": 18,
                "shoe_pairs": 18,
                "helmet_sets": 18,
                "bib_sets": 18,
            },
        ),
    ]:
        rink = make_rink(seeded, code=f"BB-{field}", **kwargs)  # type: ignore[arg-type]
        extra: dict[str, object] = {}
        if field == "boards":
            extra = {
                "format": "four-a-side",
                "players": 8,
                "half_minutes": 15,
                "brooms_used": 8,
                "shoes_used": 8,
                "helmets_used": 8,
                "bibs_used": 8,
            }
        with pytest.raises(MoorwiseError) as exc:
            book(
                seeded,
                "2027-03-01T17:00",
                "2027-03-01T19:00",
                rink_id=int(rink["id"]),  # type: ignore[arg-type]
                **extra,  # type: ignore[arg-type]
            )
        assert exc.value.code == f"broomball_match_needs_{field}"
    # Penalty box gate: tournament only.
    rink = make_rink(seeded, code="BB-penalty", penalty_box=False)
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T17:00",
            "2027-03-01T19:00",
            rink_id=int(rink["id"]),  # type: ignore[arg-type]
            purpose="tournament",
            second_referee="Sue Second",
        )
    assert exc.value.code == "broomball_tournament_needs_penalty_box"
    # Resurfacer gate.
    rink = make_rink(seeded, code="BB-ice", resurfacer=False)
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T19:00", rink_id=int(rink["id"]))  # type: ignore[arg-type]
    assert exc.value.code == "broomball_resurfaced_needs_resurfacer"
    # Inventory gates, one item at a time.
    for field, kwargs in [
        ("balls", {"balls_available": 1}),
        ("brooms", {"broom_sets": 11}),
        ("shoes", {"shoe_pairs": 11}),
        ("helmets", {"helmet_sets": 11}),
        ("bibs", {"bib_sets": 11}),
        ("keeper_kits", {"keeper_kits": 1}),
    ]:
        rink = make_rink(seeded, code=f"BB-inv-{field}", **kwargs)  # type: ignore[arg-type]
        with pytest.raises(MoorwiseError) as exc:
            book(seeded, "2027-03-01T17:00", "2027-03-01T19:00", rink_id=int(rink["id"]))  # type: ignore[arg-type]
        assert exc.value.code == f"broomball_{field}_exceed_rink"
    # Outdoor gates: wind indoors, wind over the limit, and
    # an unlit outdoor rink closing at 19:00.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T19:00", wind_knots=5)
    assert exc.value.code == "broomball_indoor_wind"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T19:00", rink_id=2, wind_knots=26)
    assert exc.value.code == "broomball_wind_too_strong"
    dark = make_rink(
        seeded,
        code="BB-dark",
        kind="outdoor",
        rink_size="small",
        surface="natural-ice",
        capacity=24,
        length_cm=4500,
        width_cm=2200,
        ceiling_cm=0,
        floodlit=False,
        broom_sets=24,
        shoe_pairs=24,
        helmet_sets=24,
        bib_sets=24,
    )
    dark_id = int(dark["id"])  # type: ignore[arg-type]
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T18:00", "2027-03-01T19:30", rink_id=dark_id, wind_knots=25)
    assert exc.value.code == "broomball_rink_not_floodlit"
    # Window gates: too short for the game clock plus breaks,
    # overlap refused, adjacency allowed, over four hours.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T17:55")
    assert exc.value.code == "broomball_window_too_short"
    first = book(seeded, "2027-03-01T17:00", "2027-03-01T17:56")
    assert first["id"] == 1
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:30", "2027-03-01T19:00")
    assert exc.value.code == "broomball_rink_occupied"
    adjacent = book(seeded, "2027-03-01T17:56", "2027-03-01T18:52")
    assert adjacent["id"] == 2
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-02T17:00",
            "2027-03-02T21:01",
            purpose="practice",
            referee="",
            balls_used=1,
            keeper_kits_used=0,
            ice_resurfaced=False,
        )
    assert exc.value.code == "broomball_booking_too_long"
    exact = book(
        seeded,
        "2027-03-02T17:00",
        "2027-03-02T21:00",
        purpose="practice",
        referee="",
        balls_used=1,
        keeper_kits_used=0,
        ice_resurfaced=False,
    )
    assert exact["id"] == 3


def test_invoice_deposit_and_report(seeded: sqlite3.Connection) -> None:
    make_rink(seeded)
    booking = book(
        seeded,
        "2027-03-01T17:00",
        "2027-03-01T18:30",
        purpose="tournament",
        level="advanced",
        coach="Sam Coach",
        second_referee="Sue Second",
        extra_time_minutes=10,
        penalty_shootout=True,
    )
    assert booking["ball_cents"] == 250
    assert booking["broom_cents"] == 600
    assert booking["keeper_kit_cents"] == 1200
    broomball.transition_booking(seeded, ACTOR, 1, "completed")
    invoice = broomball.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    # 1.5h bills 2 started hours at 5000, 2 balls at 250,
    # 12 brooms at 600, 12 shoes at 700, 12 helmets at 400,
    # 12 bibs at 150, 2 goalkeeper kits at 1200.
    assert invoice["total_cents"] == (10000 + 500 + 7200 + 8400 + 4800 + 1800 + 2400)
    with pytest.raises(MoorwiseError) as exc:
        broomball.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    assert exc.value.code == "broomball_booking_already_invoiced"
    broomball.settle_deposit(seeded, ACTOR, 1, "forfeited")
    report = broomball.broomball_report(seeded)
    assert report["rinks"] == 1
    assert report["rinks_by_kind"] == {"indoor": 1, "outdoor": 0}
    assert report["rinks_by_rink_size"] == {"full": 1, "small": 0, "training": 0}
    assert report["rinks_by_surface"] == {
        "artificial-ice": 1,
        "natural-ice": 0,
        "synthetic-ice": 0,
    }
    assert report["scoreboard_rinks"] == 1
    assert report["goal_nets_rinks"] == 1
    assert report["boards_rinks"] == 1
    assert report["penalty_box_rinks"] == 1
    assert report["resurfacer_rinks"] == 1
    assert report["goals"] == 2
    assert report["spectator_seats"] == 2000
    assert report["changing_rooms"] == 8
    assert report["balls_available"] == 24
    assert report["broom_sets"] == 36
    assert report["shoe_pairs"] == 36
    assert report["helmet_sets"] == 36
    assert report["bib_sets"] == 36
    assert report["keeper_kits"] == 4
    assert report["players"] == 12
    assert report["balls_used"] == 2
    assert report["brooms_used"] == 12
    assert report["shoes_used"] == 12
    assert report["helmets_used"] == 12
    assert report["bibs_used"] == 12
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
        "men": 0,
        "women": 0,
        "mixed": 1,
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
    make_small_rink(seeded)
    book(seeded, "2027-03-01T17:00", "2027-03-01T19:00")
    broomball.transition_booking(seeded, ACTOR, 1, "cancelled")
    with pytest.raises(MoorwiseError) as exc:
        broomball.settle_deposit(seeded, ACTOR, 1, "forfeited")
    assert exc.value.code == "broomball_deposit_forfeit_needs_completed"
    broomball.settle_deposit(seeded, ACTOR, 1, "returned")
    with pytest.raises(MoorwiseError) as exc:
        broomball.settle_deposit(seeded, ACTOR, 1, "returned")
    assert exc.value.code == "broomball_deposit_already_settled"
    # The cancelled window is free again; a junior four-a-side
    # match on the outdoor small rink at the wind limit
    # invoices hour plus hire.
    booking = broomball.book_rink(
        seeded,
        ACTOR,
        rink_id=2,
        customer_id=1,
        starts_at="2027-03-01T17:00",
        ends_at="2027-03-01T18:00",
        players=8,
        format="four-a-side",
        purpose="match",
        division="junior",
        coach="Sam Coach",
        referee="Rae Referee",
        youngest_age=14,
        halves=2,
        half_minutes=15,
        ice_resurfaced=True,
        goals_used=2,
        wind_knots=25,
        balls_used=2,
        brooms_used=8,
        shoes_used=8,
        helmets_used=8,
        bibs_used=8,
        keeper_kits_used=2,
    )
    assert booking["id"] == 2
    broomball.transition_booking(seeded, ACTOR, 2, "completed")
    invoice = broomball.invoice_booking(seeded, ACTOR, booking_id=2, due_date="2027-03-15")
    assert invoice["total_cents"] == 5000 + 500 + 4800 + 5600 + 3200 + 1200 + 2400


def test_rink_status_guard(seeded: sqlite3.Connection) -> None:
    make_rink(seeded)
    book(seeded, "2999-03-01T17:00", "2999-03-01T19:00")
    with pytest.raises(MoorwiseError) as exc:
        broomball.set_rink_status(seeded, ACTOR, 1, "maintenance")
    assert exc.value.code == "broomball_rink_has_future_bookings"
    broomball.transition_booking(seeded, ACTOR, 1, "cancelled")
    assert broomball.set_rink_status(seeded, ACTOR, 1, "maintenance")["status"] == "maintenance"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2999-03-02T17:00", "2999-03-02T19:00")
    assert exc.value.code == "broomball_rink_not_available"
