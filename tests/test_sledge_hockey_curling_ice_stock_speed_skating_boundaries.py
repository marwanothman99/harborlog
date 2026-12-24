"""Boundary tests for sledge hockey, curling, ice stock and speed skating."""

import sqlite3

import pytest

from harborlog import curling, ice_stock, sledge_hockey, speed_skating
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def test_sledge_hockey_max_rink_name_and_age_boundaries(
    seeded: sqlite3.Connection,
) -> None:
    rink = sledge_hockey.create_rink(
        seeded,
        ACTOR,
        code="SH1",
        name="Harbour sledge hockey rink",
        kind="outdoor",
        rink_size="championship",
        surface="natural-ice",
        capacity=36,
        length_cm=6100,
        width_cm=3000,
        goals=2,
        spectator_seats=3000,
        changing_rooms=8,
        accessible_changing_rooms=8,
        penalty_boxes=2,
        floodlit=True,
        scoreboard=True,
        goal_nets=True,
        boards=True,
        glass=True,
        accessible_benches=True,
        resurfacer=True,
        pucks_available=36,
        sledge_sets=36,
        stick_pair_sets=36,
        helmet_sets=36,
        glove_sets=36,
        pad_sets=36,
        keeper_kits=4,
        hourly_cents=5000,
        deposit_cents=10000,
        puck_cents=150,
        sledge_cents=900,
        stick_pair_cents=600,
        helmet_cents=500,
        glove_cents=400,
        pad_cents=600,
        keeper_kit_cents=1500,
    )
    assert rink["capacity"] == 36
    for field_name, code in (
        ("coach", "invalid_sledge_hockey_coach"),
        ("referee", "invalid_sledge_hockey_referee"),
        ("linesman", "invalid_sledge_hockey_linesman"),
    ):
        for name in (123, "x" * 121):
            with pytest.raises(MoorwiseError) as caught:
                sledge_hockey.book_rink(
                    seeded,
                    ACTOR,
                    rink_id=1,
                    customer_id=1,
                    starts_at="2027-03-01T09:00",
                    ends_at="2027-03-01T10:00",
                    players=12,
                    **{field_name: name},  # type: ignore[arg-type]
                )
            assert caught.value.code == code
    assert sledge_hockey.list_bookings(seeded) == []
    # Exactly 120 characters after trimming is allowed and stored
    # trimmed; zero youngest age means undeclared. A tournament
    # with the longest overtime and a shootout at the wind limit
    # needs exactly the game clock plus overtime and tournament
    # breaks, with a sledge, two sticks and a helmet for every
    # player.
    booking = sledge_hockey.book_rink(
        seeded,
        ACTOR,
        rink_id=1,
        customer_id=1,
        starts_at="2027-03-01T09:00",
        ends_at="2027-03-01T10:25",
        players=36,
        purpose="tournament",
        level="advanced",
        coach="  " + "x" * 120 + "  ",
        referee="  " + "y" * 120 + "  ",
        linesman="  " + "z" * 120 + "  ",
        youngest_age=0,
        periods=3,
        period_minutes=15,
        overtime_minutes=10,
        penalty_shootout=True,
        ice_resurfaced=True,
        wind_knots=25,
        pucks_used=24,
        sledges_used=36,
        stick_pairs_used=36,
        helmets_used=36,
        gloves_used=36,
        pads_used=36,
        keeper_kits_used=4,
    )
    assert booking["coach"] == "x" * 120
    assert booking["referee"] == "y" * 120
    assert booking["linesman"] == "z" * 120
    assert booking["youngest_age"] == 0
    booking = sledge_hockey.book_rink(
        seeded,
        ACTOR,
        rink_id=1,
        customer_id=1,
        starts_at="2027-03-01T10:25",
        ends_at="2027-03-01T11:25",
        players=1,
        format="goalie-practice",
        purpose="practice",
        youngest_age=120,
        periods=1,
        period_minutes=10,
        goals_used=1,
        pucks_used=1,
    )
    assert booking["youngest_age"] == 120


def test_curling_max_sheet_name_and_age_boundaries(
    seeded: sqlite3.Connection,
) -> None:
    sheet = curling.create_sheet(
        seeded,
        ACTOR,
        code="CU1",
        name="Harbour curling sheet",
        kind="outdoor",
        sheet_size="championship",
        surface="natural-ice",
        capacity=24,
        length_cm=4600,
        width_cm=520,
        houses=2,
        spectator_seats=2000,
        changing_rooms=8,
        floodlit=True,
        scoreboard=True,
        pebbler=True,
        hacks=True,
        stones_available=32,
        broom_sets=24,
        shoe_pairs=24,
        slider_sets=24,
        gripper_sets=24,
        stabilizer_sets=24,
        helmet_sets=24,
        hourly_cents=4000,
        deposit_cents=8000,
        stone_cents=200,
        broom_cents=300,
        shoe_cents=400,
        slider_cents=150,
        gripper_cents=100,
        stabilizer_cents=250,
        helmet_cents=300,
    )
    assert sheet["capacity"] == 24
    for field_name, code in (
        ("coach", "invalid_curling_coach"),
        ("referee", "invalid_curling_referee"),
        ("umpire", "invalid_curling_umpire"),
    ):
        for name in (123, "x" * 121):
            with pytest.raises(MoorwiseError) as caught:
                curling.book_sheet(
                    seeded,
                    ACTOR,
                    sheet_id=1,
                    customer_id=1,
                    starts_at="2027-03-01T09:00",
                    ends_at="2027-03-01T10:00",
                    players=8,
                    **{field_name: name},  # type: ignore[arg-type]
                )
            assert caught.value.code == code
    assert curling.list_bookings(seeded) == []
    # A ten-end tournament with an extra end and a draw shot at
    # the wind limit needs exactly the game clock plus the extra
    # end and tournament breaks, with a broom and curling shoes
    # for every player and the sixteen competitive stones.
    booking = curling.book_sheet(
        seeded,
        ACTOR,
        sheet_id=1,
        customer_id=1,
        starts_at="2027-03-01T09:00",
        ends_at="2027-03-01T12:48",
        players=24,
        purpose="tournament",
        level="advanced",
        coach="  " + "x" * 120 + "  ",
        referee="  " + "y" * 120 + "  ",
        umpire="  " + "z" * 120 + "  ",
        youngest_age=0,
        game_ends=10,
        end_minutes=18,
        extra_ends=1,
        draw_shot=True,
        ice_prepared=True,
        houses_used=2,
        wind_knots=20,
        stones_used=16,
        brooms_used=24,
        shoes_used=24,
        sliders_used=24,
        grippers_used=24,
        stabilizers_used=24,
        helmets_used=24,
    )
    assert booking["coach"] == "x" * 120
    assert booking["referee"] == "y" * 120
    assert booking["umpire"] == "z" * 120
    assert booking["youngest_age"] == 0
    booking = curling.book_sheet(
        seeded,
        ACTOR,
        sheet_id=1,
        customer_id=1,
        starts_at="2027-03-01T12:48",
        ends_at="2027-03-01T13:48",
        players=8,
        purpose="practice",
        youngest_age=120,
        game_ends=1,
        end_minutes=12,
        houses_used=2,
        stones_used=1,
    )
    assert booking["youngest_age"] == 120


def test_ice_stock_max_lane_name_and_age_boundaries(
    seeded: sqlite3.Connection,
) -> None:
    lane = ice_stock.create_lane(
        seeded,
        ACTOR,
        code="IS1",
        name="Harbour ice stock lane",
        kind="outdoor",
        lane_size="championship",
        surface="natural-ice",
        capacity=24,
        length_cm=3400,
        width_cm=400,
        targets=2,
        spectator_seats=1000,
        changing_rooms=8,
        floodlit=True,
        scoreboard=True,
        target_markings=True,
        boards=True,
        resurfacer=True,
        stocks_available=36,
        shoe_pairs=24,
        glove_sets=24,
        bib_sets=24,
        measuring_kits=4,
        hourly_cents=4000,
        deposit_cents=8000,
        stock_cents=500,
        shoe_cents=300,
        glove_cents=200,
        bib_cents=150,
        measuring_kit_cents=800,
    )
    assert lane["capacity"] == 24
    for field_name, code in (
        ("coach", "invalid_ice_stock_coach"),
        ("referee", "invalid_ice_stock_referee"),
        ("second_referee", "invalid_ice_stock_second_referee"),
    ):
        for name in (123, "x" * 121):
            with pytest.raises(MoorwiseError) as caught:
                ice_stock.book_lane(
                    seeded,
                    ACTOR,
                    lane_id=1,
                    customer_id=1,
                    starts_at="2027-03-01T09:00",
                    ends_at="2027-03-01T10:00",
                    players=8,
                    **{field_name: name},  # type: ignore[arg-type]
                )
            assert caught.value.code == code
    assert ice_stock.list_bookings(seeded) == []
    # A tournament with the longest ends and extra time and a
    # tiebreak end at the wind limit needs exactly the game
    # clock plus extra time and tournament breaks, with a stock
    # and ice shoes for every player.
    booking = ice_stock.book_lane(
        seeded,
        ACTOR,
        lane_id=1,
        customer_id=1,
        starts_at="2027-03-01T09:00",
        ends_at="2027-03-01T11:10",
        players=24,
        purpose="tournament",
        level="advanced",
        coach="  " + "x" * 120 + "  ",
        referee="  " + "y" * 120 + "  ",
        second_referee="  " + "z" * 120 + "  ",
        youngest_age=0,
        game_ends=6,
        end_minutes=15,
        extra_time_minutes=10,
        tiebreak_end=True,
        throwing_distance_cm=2450,
        lane_prepared=True,
        targets_used=2,
        wind_knots=20,
        stocks_used=24,
        shoes_used=24,
        gloves_used=24,
        bibs_used=24,
        measuring_kits_used=4,
    )
    assert booking["coach"] == "x" * 120
    assert booking["referee"] == "y" * 120
    assert booking["second_referee"] == "z" * 120
    assert booking["youngest_age"] == 0
    booking = ice_stock.book_lane(
        seeded,
        ACTOR,
        lane_id=1,
        customer_id=1,
        starts_at="2027-03-01T11:10",
        ends_at="2027-03-01T12:10",
        players=8,
        purpose="practice",
        youngest_age=120,
        game_ends=1,
        end_minutes=8,
        throwing_distance_cm=2450,
        targets_used=2,
        stocks_used=1,
        shoes_used=1,
        measuring_kits_used=1,
    )
    assert booking["youngest_age"] == 120


def test_speed_skating_max_oval_name_and_age_boundaries(
    seeded: sqlite3.Connection,
) -> None:
    oval = speed_skating.create_oval(
        seeded,
        ACTOR,
        code="SS1",
        name="Harbour speed skating oval",
        kind="outdoor",
        oval_size="championship",
        surface="natural-ice",
        capacity=48,
        length_cm=16000,
        width_cm=7000,
        lanes=3,
        spectator_seats=5000,
        changing_rooms=8,
        floodlit=True,
        scoreboard=True,
        timing_system=True,
        photo_finish=True,
        safety_padding=True,
        resurfacer=True,
        skate_pairs=48,
        helmet_sets=48,
        glove_sets=48,
        suit_sets=48,
        timing_chips=96,
        hourly_cents=6000,
        deposit_cents=12000,
        skate_cents=700,
        helmet_cents=400,
        glove_cents=200,
        suit_cents=900,
        chip_cents=150,
    )
    assert oval["capacity"] == 48
    for field_name, code in (
        ("coach", "invalid_speed_skating_coach"),
        ("referee", "invalid_speed_skating_referee"),
        ("timekeeper", "invalid_speed_skating_timekeeper"),
        ("starter", "invalid_speed_skating_starter"),
    ):
        for name in (123, "x" * 121):
            with pytest.raises(MoorwiseError) as caught:
                speed_skating.book_oval(
                    seeded,
                    ACTOR,
                    oval_id=1,
                    customer_id=1,
                    starts_at="2027-03-01T09:00",
                    ends_at="2027-03-01T10:00",
                    skaters=2,
                    **{field_name: name},  # type: ignore[arg-type]
                )
            assert caught.value.code == code
    assert speed_skating.list_bookings(seeded) == []
    # A championship fielding every skater in pairs over the
    # longest distance that fits the five-hour hire at the wind
    # limit needs exactly the racing clock plus championship
    # breaks, with skates, a helmet, gloves, a suit and a timing
    # chip for every skater.
    booking = speed_skating.book_oval(
        seeded,
        ACTOR,
        oval_id=1,
        customer_id=1,
        starts_at="2027-03-01T09:00",
        ends_at="2027-03-01T13:06",
        skaters=48,
        purpose="championship",
        level="advanced",
        coach="  " + "x" * 120 + "  ",
        referee="  " + "y" * 120 + "  ",
        timekeeper="  " + "z" * 120 + "  ",
        starter="  " + "w" * 120 + "  ",
        youngest_age=0,
        distance_m=5000,
        heats=24,
        lanes_used=2,
        ice_resurfaced=True,
        wind_knots=20,
        skates_used=48,
        helmets_used=48,
        gloves_used=48,
        suits_used=48,
        chips_used=48,
    )
    assert booking["coach"] == "x" * 120
    assert booking["referee"] == "y" * 120
    assert booking["timekeeper"] == "z" * 120
    assert booking["starter"] == "w" * 120
    assert booking["youngest_age"] == 0
    booking = speed_skating.book_oval(
        seeded,
        ACTOR,
        oval_id=1,
        customer_id=1,
        starts_at="2027-03-01T13:06",
        ends_at="2027-03-01T14:06",
        skaters=1,
        format="technique-practice",
        purpose="practice",
        youngest_age=120,
        distance_m=500,
        heats=1,
        lanes_used=3,
        skates_used=1,
        helmets_used=1,
        gloves_used=1,
        suits_used=1,
        chips_used=1,
    )
    assert booking["youngest_age"] == 120
