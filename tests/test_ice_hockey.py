import sqlite3

import pytest

from harborlog import ice_hockey
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def make_rink(
    conn: sqlite3.Connection,
    code: str = "IH1",
    kind: str = "indoor",
    rink_size: str = "championship",
    surface: str = "artificial-ice",
    capacity: int = 40,
    length_cm: int = 6000,
    width_cm: int = 3000,
    ceiling_cm: int = 900,
    goals: int = 2,
    spectator_seats: int = 5000,
    changing_rooms: int = 4,
    penalty_boxes: int = 2,
    floodlit: bool = False,
    scoreboard: bool = True,
    goal_nets: bool = True,
    boards: bool = True,
    glass: bool = True,
    resurfacer: bool = True,
    pucks_available: int = 48,
    stick_sets: int = 40,
    helmet_sets: int = 40,
    glove_sets: int = 40,
    skate_pairs: int = 40,
    pad_sets: int = 40,
    keeper_kits: int = 4,
) -> dict[str, object]:
    return ice_hockey.create_rink(
        conn,
        ACTOR,
        code=code,
        name="Harbour ice hockey rink",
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
        goal_nets=goal_nets,
        boards=boards,
        glass=glass,
        resurfacer=resurfacer,
        pucks_available=pucks_available,
        stick_sets=stick_sets,
        helmet_sets=helmet_sets,
        glove_sets=glove_sets,
        skate_pairs=skate_pairs,
        pad_sets=pad_sets,
        keeper_kits=keeper_kits,
        hourly_cents=6000,
        deposit_cents=10000,
        puck_cents=150,
        stick_cents=800,
        helmet_cents=500,
        glove_cents=400,
        skate_cents=700,
        pad_cents=600,
        keeper_kit_cents=1500,
    )


def make_outdoor(conn: sqlite3.Connection, code: str = "IH2") -> dict[str, object]:
    return make_rink(
        conn,
        code=code,
        kind="outdoor",
        rink_size="standard",
        surface="natural-ice",
        capacity=32,
        length_cm=5000,
        width_cm=2400,
        ceiling_cm=0,
        spectator_seats=500,
        changing_rooms=2,
        floodlit=True,
        pucks_available=24,
        stick_sets=32,
        helmet_sets=32,
        glove_sets=32,
        skate_pairs=32,
        pad_sets=32,
        keeper_kits=2,
    )


def make_training(conn: sqlite3.Connection, code: str = "IH3", **over: object) -> dict[str, object]:
    args: dict[str, object] = {
        "kind": "outdoor",
        "rink_size": "training",
        "surface": "synthetic-ice",
        "capacity": 24,
        "length_cm": 4000,
        "width_cm": 2000,
        "ceiling_cm": 0,
        "goals": 1,
        "spectator_seats": 0,
        "changing_rooms": 0,
        "penalty_boxes": 0,
        "floodlit": False,
        "scoreboard": False,
        "goal_nets": False,
        "boards": False,
        "glass": False,
        "resurfacer": False,
        "pucks_available": 12,
        "stick_sets": 24,
        "helmet_sets": 24,
        "glove_sets": 24,
        "skate_pairs": 24,
        "pad_sets": 24,
        "keeper_kits": 2,
    }
    args.update(over)
    return make_rink(conn, code=code, **args)  # type: ignore[arg-type]


def book(
    conn: sqlite3.Connection,
    starts: str,
    ends: str,
    players: int = 24,
    rink_id: int = 1,
    format: str = "six-a-side",
    purpose: str = "match",
    division: str = "men",
    level: str = "all-levels",
    coach: str = "",
    referee: str = "Rob Referee",
    linesman: str = "",
    youngest_age: int = 0,
    periods: int = 3,
    period_minutes: int = 20,
    overtime_minutes: int = 0,
    penalty_shootout: bool = False,
    body_checking: bool = True,
    ice_resurfaced: bool = True,
    goals_used: int = 2,
    wind_knots: int = 0,
    pucks_used: int = 6,
    sticks_used: int = 24,
    helmets_used: int = 24,
    gloves_used: int = 24,
    skates_used: int = 24,
    pads_used: int = 12,
    keeper_kits_used: int = 2,
) -> dict[str, object]:
    return ice_hockey.book_rink(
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
        overtime_minutes=overtime_minutes,
        penalty_shootout=penalty_shootout,
        body_checking=body_checking,
        ice_resurfaced=ice_resurfaced,
        goals_used=goals_used,
        wind_knots=wind_knots,
        pucks_used=pucks_used,
        sticks_used=sticks_used,
        helmets_used=helmets_used,
        gloves_used=gloves_used,
        skates_used=skates_used,
        pads_used=pads_used,
        keeper_kits_used=keeper_kits_used,
    )


def test_rink_crud_and_duplicate_code(seeded: sqlite3.Connection) -> None:
    rink = make_rink(seeded)
    assert rink["kind"] == "indoor"
    assert rink["rink_size"] == "championship"
    assert ice_hockey.get_rink(seeded, 1)["code"] == "IH1"
    make_outdoor(seeded)
    assert [r["code"] for r in ice_hockey.list_rinks(seeded, kind="outdoor")] == ["IH2"]
    with pytest.raises(MoorwiseError) as exc:
        make_rink(seeded)
    assert exc.value.code == "duplicate_ice_hockey_code"


def test_rink_validation(seeded: sqlite3.Connection) -> None:
    outdoor = {
        "kind": "outdoor",
        "rink_size": "standard",
        "surface": "natural-ice",
        "capacity": 32,
        "length_cm": 5000,
        "width_cm": 2400,
        "ceiling_cm": 0,
        "floodlit": True,
        "stick_sets": 32,
        "helmet_sets": 32,
        "glove_sets": 32,
        "skate_pairs": 32,
        "pad_sets": 32,
    }
    training = {
        "kind": "outdoor",
        "rink_size": "training",
        "surface": "synthetic-ice",
        "capacity": 24,
        "length_cm": 4000,
        "width_cm": 2000,
        "ceiling_cm": 0,
        "boards": False,
        "glass": False,
        "stick_sets": 24,
        "helmet_sets": 24,
        "glove_sets": 24,
        "skate_pairs": 24,
        "pad_sets": 24,
    }
    for kwargs, code in [
        ({"kind": "beach"}, "invalid_choice"),
        ({"rink_size": "olympic"}, "invalid_choice"),
        ({"surface": "grass"}, "invalid_choice"),
        ({"surface": "natural-ice"}, "ice_hockey_natural_ice_needs_outdoor"),
        ({"surface": "synthetic-ice"}, "ice_hockey_synthetic_ice_needs_small_rink"),
        ({"capacity": 23}, "invalid_ice_hockey_capacity"),
        ({"capacity": 41}, "invalid_ice_hockey_capacity"),
        ({"capacity": True}, "invalid_ice_hockey_capacity"),
        ({**outdoor, "capacity": 33}, "invalid_ice_hockey_capacity"),
        ({**training, "capacity": 9}, "invalid_ice_hockey_capacity"),
        ({"length_cm": 5599}, "invalid_ice_hockey_length_cm"),
        ({"length_cm": 6101}, "invalid_ice_hockey_length_cm"),
        ({**outdoor, "length_cm": 5501}, "invalid_ice_hockey_length_cm"),
        ({**training, "length_cm": 4401}, "invalid_ice_hockey_length_cm"),
        ({"width_cm": 2599}, "invalid_ice_hockey_width_cm"),
        ({"width_cm": 3001}, "invalid_ice_hockey_width_cm"),
        ({**outdoor, "width_cm": 2501}, "invalid_ice_hockey_width_cm"),
        ({**training, "width_cm": 2101}, "invalid_ice_hockey_width_cm"),
        ({"goals": 0}, "invalid_ice_hockey_goals"),
        ({"goals": 3}, "invalid_ice_hockey_goals"),
        ({"goals": 1}, "invalid_ice_hockey_goals"),
        ({**outdoor, "goals": 1}, "invalid_ice_hockey_goals"),
        ({**outdoor, "ceiling_cm": 100}, "invalid_ice_hockey_ceiling_cm"),
        ({"ceiling_cm": 599}, "invalid_ice_hockey_ceiling_cm"),
        ({"ceiling_cm": 1501}, "invalid_ice_hockey_ceiling_cm"),
        ({"spectator_seats": 5001}, "invalid_ice_hockey_spectator_seats"),
        ({"changing_rooms": 9}, "invalid_ice_hockey_changing_rooms"),
        ({"penalty_boxes": 3}, "invalid_ice_hockey_penalty_boxes"),
        ({"pucks_available": 49}, "invalid_ice_hockey_pucks_available"),
        ({"keeper_kits": 5}, "invalid_ice_hockey_keeper_kits"),
        ({"floodlit": True}, "ice_hockey_indoor_not_floodlit"),
        ({"scoreboard": 1}, "invalid_ice_hockey_scoreboard"),
        ({"glass": "yes"}, "invalid_ice_hockey_glass"),
        ({"boards": False, "glass": False}, "ice_hockey_rink_needs_boards"),
        ({**outdoor, "boards": False, "glass": False}, "ice_hockey_rink_needs_boards"),
        ({**training, "glass": True}, "ice_hockey_glass_needs_boards"),
        ({"stick_sets": 41}, "invalid_ice_hockey_stick_sets"),
        ({"helmet_sets": -1}, "invalid_ice_hockey_helmet_sets"),
        ({"glove_sets": 41}, "invalid_ice_hockey_glove_sets"),
        ({"skate_pairs": 41}, "invalid_ice_hockey_skate_pairs"),
        ({"pad_sets": 41}, "invalid_ice_hockey_pad_sets"),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            make_rink(seeded, **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code, kwargs
    assert ice_hockey.list_rinks(seeded) == []


def test_booking_gates(seeded: sqlite3.Connection) -> None:
    make_rink(seeded)
    make_outdoor(seeded)
    make_training(seeded)
    start, end = "2027-03-01T17:00", "2027-03-01T19:00"
    for kwargs, code in [
        ({"format": "five-a-side"}, "invalid_choice"),
        ({"purpose": "friendly"}, "invalid_choice"),
        ({"division": "seniors"}, "invalid_choice"),
        ({"level": "elite"}, "invalid_choice"),
        ({"coach": 3}, "invalid_ice_hockey_coach"),
        ({"body_checking": 1}, "invalid_ice_hockey_body_checking"),
        (
            {"format": "goalie-practice", "players": 4, "goals_used": 1},
            "ice_hockey_goalie_practice_not_competitive",
        ),
        (
            {"purpose": "coaching", "referee": "", "body_checking": False},
            "ice_hockey_coaching_needs_coach",
        ),
        ({"level": "advanced"}, "ice_hockey_advanced_needs_coach"),
        ({"referee": ""}, "ice_hockey_match_needs_referee"),
        ({"purpose": "tournament", "overtime_minutes": 5}, "ice_hockey_tournament_needs_linesman"),
        (
            {"purpose": "tournament", "linesman": "rob referee", "overtime_minutes": 5},
            "ice_hockey_linesman_is_referee",
        ),
        (
            {
                "purpose": "tournament",
                "linesman": "Lou Linesman",
                "level": "beginner",
                "overtime_minutes": 5,
            },
            "ice_hockey_beginner_tournament",
        ),
        ({"players": 11}, "invalid_ice_hockey_players"),
        (
            {"format": "three-on-three", "rink_id": 2, "players": 5, "period_minutes": 15},
            "invalid_ice_hockey_players",
        ),
        (
            {"format": "three-on-three", "rink_id": 2, "players": 19, "period_minutes": 15},
            "invalid_ice_hockey_players",
        ),
        ({"players": True}, "invalid_ice_hockey_players"),
        ({"youngest_age": 5, "coach": "Cal Coach", "body_checking": False}, "ice_hockey_too_young"),
        ({"youngest_age": 121}, "invalid_ice_hockey_youngest_age"),
        (
            {"youngest_age": 10, "period_minutes": 12, "body_checking": False},
            "ice_hockey_junior_needs_coach",
        ),
        (
            {
                "division": "junior",
                "youngest_age": 18,
                "period_minutes": 15,
                "body_checking": False,
            },
            "ice_hockey_junior_division_age",
        ),
        ({"division": "masters", "youngest_age": 34}, "ice_hockey_masters_division_age"),
        ({"periods": 2}, "invalid_ice_hockey_periods"),
        ({"periods": 4}, "invalid_ice_hockey_periods"),
        ({"period_minutes": 25}, "invalid_ice_hockey_period_minutes"),
        ({"period_minutes": 18}, "invalid_ice_hockey_period_minutes"),
        ({"period_minutes": 15}, "invalid_ice_hockey_period_minutes"),
        (
            {"format": "three-on-three", "rink_id": 2, "players": 12},
            "invalid_ice_hockey_period_minutes",
        ),
        (
            {
                "format": "three-on-three",
                "rink_id": 2,
                "players": 12,
                "youngest_age": 10,
                "coach": "Cal Coach",
                "period_minutes": 15,
                "body_checking": False,
            },
            "invalid_ice_hockey_period_minutes",
        ),
        (
            {"division": "junior", "youngest_age": 16, "body_checking": False},
            "invalid_ice_hockey_period_minutes",
        ),
        ({"overtime_minutes": 7}, "invalid_ice_hockey_overtime_minutes"),
        ({"overtime_minutes": 5}, "ice_hockey_overtime_needs_tournament"),
        ({"penalty_shootout": True}, "ice_hockey_shootout_needs_tournament"),
        (
            {"purpose": "tournament", "linesman": "Lou Linesman", "penalty_shootout": True},
            "ice_hockey_shootout_needs_overtime",
        ),
        (
            {"purpose": "practice", "referee": "", "ice_resurfaced": False},
            "ice_hockey_checking_competitive",
        ),
        ({"division": "women"}, "ice_hockey_checking_division"),
        (
            {"division": "junior", "youngest_age": 16, "period_minutes": 15},
            "ice_hockey_checking_division",
        ),
        ({"youngest_age": 17}, "ice_hockey_checking_age"),
        ({"ice_resurfaced": False}, "ice_hockey_match_needs_resurfaced_ice"),
        ({"goals_used": 1}, "invalid_ice_hockey_goals_used"),
        (
            {
                "format": "goalie-practice",
                "purpose": "practice",
                "referee": "",
                "players": 4,
                "body_checking": False,
                "ice_resurfaced": False,
            },
            "invalid_ice_hockey_goals_used",
        ),
        ({"goals_used": 3}, "invalid_ice_hockey_goals_used"),
        ({"wind_knots": 61}, "invalid_ice_hockey_wind_knots"),
        ({"pucks_used": 0}, "invalid_ice_hockey_pucks_used"),
        ({"pucks_used": 25}, "invalid_ice_hockey_pucks_used"),
        ({"pucks_used": 2}, "ice_hockey_match_needs_pucks"),
        ({"keeper_kits_used": 5}, "invalid_ice_hockey_keeper_kits_used"),
        ({"keeper_kits_used": 1}, "ice_hockey_match_needs_keeper_kits"),
        (
            {
                "format": "goalie-practice",
                "purpose": "practice",
                "referee": "",
                "players": 4,
                "goals_used": 1,
                "body_checking": False,
                "ice_resurfaced": False,
                "keeper_kits_used": 3,
            },
            "invalid_ice_hockey_keeper_kits_used",
        ),
        ({"sticks_used": 25}, "invalid_ice_hockey_sticks_used"),
        ({"sticks_used": 23}, "ice_hockey_match_needs_sticks"),
        ({"skates_used": 23}, "ice_hockey_match_needs_skates"),
        ({"helmets_used": 23}, "ice_hockey_match_needs_helmets"),
        (
            {
                "format": "goalie-practice",
                "purpose": "practice",
                "referee": "",
                "players": 4,
                "goals_used": 1,
                "sticks_used": 4,
                "helmets_used": 3,
                "gloves_used": 0,
                "skates_used": 0,
                "pads_used": 0,
                "youngest_age": 16,
                "body_checking": False,
                "ice_resurfaced": False,
            },
            "ice_hockey_junior_needs_helmets",
        ),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            book(seeded, start, end, **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code, kwargs
    assert ice_hockey.list_bookings(seeded) == []

    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T12:00", "2027-03-01T17:30")
    assert exc.value.code == "ice_hockey_booking_too_long"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, start, "2027-03-01T18:00")
    assert exc.value.code == "ice_hockey_window_too_short"


def test_booking_rink_gates(seeded: sqlite3.Connection) -> None:
    make_rink(seeded)
    make_outdoor(seeded)
    make_training(seeded)
    start, end = "2027-03-01T17:00", "2027-03-01T19:00"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, start, end, rink_id=3)
    assert exc.value.code == "ice_hockey_format_needs_full_ice"
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            start,
            end,
            format="three-on-three",
            players=12,
            sticks_used=12,
            helmets_used=12,
            gloves_used=12,
            skates_used=12,
            pads_used=12,
            period_minutes=15,
        )
    assert exc.value.code == "ice_hockey_three_on_three_needs_small_ice"
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            start,
            end,
            rink_id=3,
            format="three-on-three",
            players=12,
            sticks_used=12,
            helmets_used=12,
            gloves_used=12,
            skates_used=12,
            pads_used=12,
            period_minutes=15,
            body_checking=False,
        )
    assert exc.value.code == "ice_hockey_goals_beyond_rink"
    make_training(seeded, code="IH4", goals=1)
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            start,
            "2027-03-01T18:00",
            rink_id=4,
            format="goalie-practice",
            purpose="practice",
            referee="",
            players=4,
            goals_used=1,
            sticks_used=4,
            helmets_used=4,
            gloves_used=0,
            skates_used=0,
            pads_used=0,
            keeper_kits_used=0,
            body_checking=False,
            ice_resurfaced=False,
            pucks_used=13,
        )
    assert exc.value.code == "ice_hockey_pucks_exceed_rink"
    # Bare rinks: no scoreboard, nets, resurfacer, glass or box.
    make_rink(
        seeded,
        code="IH5",
        spectator_seats=0,
        penalty_boxes=0,
        scoreboard=False,
        goal_nets=False,
        glass=False,
        resurfacer=False,
    )
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, start, end, rink_id=5)
    assert exc.value.code == "ice_hockey_match_needs_scoreboard"
    make_rink(
        seeded,
        code="IH6",
        spectator_seats=0,
        penalty_boxes=0,
        goal_nets=False,
        glass=False,
        resurfacer=False,
    )
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, start, end, rink_id=6)
    assert exc.value.code == "ice_hockey_match_needs_goal_nets"
    make_rink(seeded, code="IH7", spectator_seats=0, penalty_boxes=0, glass=False, resurfacer=False)
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, start, end, rink_id=7)
    assert exc.value.code == "ice_hockey_resurfaced_needs_resurfacer"
    make_training(
        seeded,
        code="IH8",
        goals=2,
        scoreboard=True,
        goal_nets=True,
        resurfacer=True,
        boards=False,
        glass=False,
    )
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            start,
            end,
            rink_id=8,
            format="three-on-three",
            players=12,
            sticks_used=12,
            helmets_used=12,
            gloves_used=12,
            skates_used=12,
            pads_used=12,
            period_minutes=15,
        )
    assert exc.value.code == "ice_hockey_checking_needs_boards"
    make_rink(seeded, code="IH9", spectator_seats=0, penalty_boxes=0, glass=False)
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, start, end, rink_id=9)
    assert exc.value.code == "ice_hockey_checking_needs_glass"
    make_rink(seeded, code="IH10", spectator_seats=0, penalty_boxes=0)
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, start, end, rink_id=10)
    assert exc.value.code == "ice_hockey_checking_needs_penalty_box"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, start, end, wind_knots=5)
    assert exc.value.code == "ice_hockey_indoor_wind"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, start, end, rink_id=2, wind_knots=26)
    assert exc.value.code == "ice_hockey_wind_too_strong"
    make_training(
        seeded,
        code="IH11",
        goals=2,
        scoreboard=True,
        goal_nets=True,
        boards=True,
        glass=True,
        resurfacer=True,
        penalty_boxes=1,
    )
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T18:00",
            "2027-03-01T19:30",
            rink_id=11,
            format="three-on-three",
            players=12,
            sticks_used=12,
            helmets_used=12,
            gloves_used=12,
            skates_used=12,
            pads_used=12,
            period_minutes=15,
        )
    assert exc.value.code == "ice_hockey_rink_not_floodlit"
    make_rink(seeded, code="IH12", spectator_seats=0, pucks_available=2)
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, start, end, rink_id=12)
    assert exc.value.code == "ice_hockey_pucks_exceed_rink"
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            start,
            end,
            players=41,
            sticks_used=40,
            helmets_used=40,
            gloves_used=40,
            skates_used=40,
            pads_used=0,
            purpose="practice",
            referee="",
            body_checking=False,
            ice_resurfaced=False,
        )
    assert exc.value.code == "ice_hockey_rink_too_small"
    assert ice_hockey.list_bookings(seeded) == []

    first = book(seeded, start, end, rink_id=2, wind_knots=25)
    assert first["wind_knots"] == 25
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T18:00", "2027-03-01T20:00", rink_id=2)
    assert exc.value.code == "ice_hockey_rink_occupied"
    second = book(seeded, end, "2027-03-01T21:00", rink_id=2)
    assert second["id"] == 2


def test_invoice_deposit_and_report(seeded: sqlite3.Connection) -> None:
    make_rink(seeded)
    booking = book(seeded, "2027-03-01T17:00", "2027-03-01T19:00")
    assert booking["puck_cents"] == 150
    assert booking["stick_cents"] == 800
    assert booking["skate_cents"] == 700
    assert booking["keeper_kit_cents"] == 1500
    ice_hockey.transition_booking(seeded, ACTOR, 1, "completed")
    invoice = ice_hockey.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    # 2h at 6000, 6 pucks at 150, 24 sticks at 800, 24 helmets
    # at 500, 24 gloves at 400, 24 skates at 700, 12 pads at
    # 600, 2 keeper kits at 1500.
    assert invoice["total_cents"] == (12000 + 900 + 19200 + 12000 + 9600 + 16800 + 7200 + 3000)
    with pytest.raises(MoorwiseError) as exc:
        ice_hockey.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    assert exc.value.code == "ice_hockey_booking_already_invoiced"
    ice_hockey.settle_deposit(seeded, ACTOR, 1, "forfeited")
    report = ice_hockey.ice_hockey_report(seeded)
    assert report["rinks"] == 1
    assert report["rinks_by_kind"] == {"indoor": 1, "outdoor": 0}
    assert report["rinks_by_rink_size"] == {
        "championship": 1,
        "standard": 0,
        "training": 0,
    }
    assert report["rinks_by_surface"] == {
        "artificial-ice": 1,
        "natural-ice": 0,
        "synthetic-ice": 0,
    }
    assert report["floodlit_rinks"] == 0
    assert report["scoreboard_rinks"] == 1
    assert report["goal_nets_rinks"] == 1
    assert report["boards_rinks"] == 1
    assert report["glass_rinks"] == 1
    assert report["resurfacer_rinks"] == 1
    assert report["goals"] == 2
    assert report["spectator_seats"] == 5000
    assert report["changing_rooms"] == 4
    assert report["penalty_boxes"] == 2
    assert report["pucks_available"] == 48
    assert report["stick_sets"] == 40
    assert report["helmet_sets"] == 40
    assert report["glove_sets"] == 40
    assert report["skate_pairs"] == 40
    assert report["pad_sets"] == 40
    assert report["keeper_kits"] == 4
    assert report["players"] == 24
    assert report["pucks_used"] == 6
    assert report["sticks_used"] == 24
    assert report["helmets_used"] == 24
    assert report["gloves_used"] == 24
    assert report["skates_used"] == 24
    assert report["pads_used"] == 12
    assert report["keeper_kits_used"] == 2
    assert report["bookings_by_format"] == {
        "six-a-side": 1,
        "three-on-three": 0,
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
    assert report["deposits_forfeited_cents"] == 10000


def test_cancelled_deposit_rules(seeded: sqlite3.Connection) -> None:
    make_rink(seeded)
    book(seeded, "2027-03-01T17:00", "2027-03-01T19:00")
    ice_hockey.transition_booking(seeded, ACTOR, 1, "cancelled")
    with pytest.raises(MoorwiseError) as exc:
        ice_hockey.settle_deposit(seeded, ACTOR, 1, "forfeited")
    assert exc.value.code == "ice_hockey_deposit_forfeit_needs_completed"
    ice_hockey.settle_deposit(seeded, ACTOR, 1, "returned")
    with pytest.raises(MoorwiseError) as exc:
        ice_hockey.settle_deposit(seeded, ACTOR, 1, "returned")
    assert exc.value.code == "ice_hockey_deposit_already_settled"
    booking = ice_hockey.book_rink(
        seeded,
        ACTOR,
        rink_id=1,
        customer_id=1,
        starts_at="2027-03-01T17:00",
        ends_at="2027-03-01T18:00",
        players=2,
        format="goalie-practice",
        purpose="practice",
        goals_used=1,
        pucks_used=1,
    )
    assert booking["id"] == 2
    ice_hockey.transition_booking(seeded, ACTOR, 2, "completed")
    invoice = ice_hockey.invoice_booking(seeded, ACTOR, booking_id=2, due_date="2027-03-15")
    assert invoice["total_cents"] == 6000 + 150


def test_tournament_and_three_on_three(seeded: sqlite3.Connection) -> None:
    make_rink(seeded)
    make_training(
        seeded,
        goals=2,
        floodlit=True,
        scoreboard=True,
        goal_nets=True,
        boards=True,
        glass=True,
        resurfacer=True,
        penalty_boxes=1,
    )
    # A tournament with overtime and a shootout in exactly
    # the minimum window: 3x20 + 10 + 40 breaks.
    tourney = book(
        seeded,
        "2027-03-01T17:00",
        "2027-03-01T19:10",
        purpose="tournament",
        level="advanced",
        coach="Cal Coach",
        linesman="Lou Linesman",
        overtime_minutes=10,
        penalty_shootout=True,
    )
    assert tourney["penalty_shootout"] == 1
    small = book(
        seeded,
        "2027-03-01T17:00",
        "2027-03-01T18:45",
        rink_id=2,
        format="three-on-three",
        division="junior",
        coach="Cal Coach",
        youngest_age=12,
        players=12,
        sticks_used=12,
        helmets_used=12,
        gloves_used=12,
        skates_used=12,
        pads_used=12,
        period_minutes=15,
        body_checking=False,
        wind_knots=25,
    )
    assert small["format"] == "three-on-three"


def test_rink_status_guard(seeded: sqlite3.Connection) -> None:
    make_rink(seeded)
    book(seeded, "2999-03-01T17:00", "2999-03-01T19:00")
    with pytest.raises(MoorwiseError) as exc:
        ice_hockey.set_rink_status(seeded, ACTOR, 1, "maintenance")
    assert exc.value.code == "ice_hockey_rink_has_future_bookings"
    ice_hockey.transition_booking(seeded, ACTOR, 1, "cancelled")
    assert ice_hockey.set_rink_status(seeded, ACTOR, 1, "maintenance")["status"] == "maintenance"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2999-03-02T17:00", "2999-03-02T19:00")
    assert exc.value.code == "ice_hockey_rink_not_available"
