"""Boundary tests for ice hockey, broomball, ringette and roller hockey."""

import sqlite3

import pytest

from harborlog import broomball, ice_hockey, ringette, roller_hockey
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def test_ice_hockey_max_rink_name_and_age_boundaries(
    seeded: sqlite3.Connection,
) -> None:
    rink = ice_hockey.create_rink(
        seeded,
        ACTOR,
        code="IH1",
        name="Harbour ice hockey rink",
        kind="outdoor",
        rink_size="championship",
        surface="natural-ice",
        capacity=40,
        length_cm=6100,
        width_cm=3000,
        goals=2,
        spectator_seats=5000,
        changing_rooms=8,
        penalty_boxes=2,
        floodlit=True,
        scoreboard=True,
        goal_nets=True,
        boards=True,
        glass=True,
        resurfacer=True,
        pucks_available=48,
        stick_sets=40,
        helmet_sets=40,
        glove_sets=40,
        skate_pairs=40,
        pad_sets=40,
        keeper_kits=4,
        hourly_cents=6000,
        deposit_cents=12000,
        puck_cents=150,
        stick_cents=800,
        helmet_cents=500,
        glove_cents=400,
        skate_cents=700,
        pad_cents=600,
        keeper_kit_cents=1500,
    )
    assert rink["capacity"] == 40
    for field_name, code in (
        ("coach", "invalid_ice_hockey_coach"),
        ("referee", "invalid_ice_hockey_referee"),
        ("linesman", "invalid_ice_hockey_linesman"),
    ):
        for name in (123, "x" * 121):
            with pytest.raises(MoorwiseError) as caught:
                ice_hockey.book_rink(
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
    assert ice_hockey.list_bookings(seeded) == []
    # Exactly 120 characters after trimming is allowed and stored
    # trimmed; zero youngest age means undeclared. A tournament
    # with the longest overtime, a shootout and body checking at
    # the wind limit needs exactly the game clock plus overtime
    # and tournament breaks, with a stick and skates for every
    # player.
    booking = ice_hockey.book_rink(
        seeded,
        ACTOR,
        rink_id=1,
        customer_id=1,
        starts_at="2027-03-01T09:00",
        ends_at="2027-03-01T10:50",
        players=40,
        purpose="tournament",
        level="advanced",
        coach="  " + "x" * 120 + "  ",
        referee="  " + "y" * 120 + "  ",
        linesman="  " + "z" * 120 + "  ",
        youngest_age=0,
        periods=3,
        period_minutes=20,
        overtime_minutes=10,
        penalty_shootout=True,
        body_checking=True,
        ice_resurfaced=True,
        wind_knots=25,
        pucks_used=24,
        sticks_used=40,
        helmets_used=40,
        gloves_used=40,
        skates_used=40,
        pads_used=40,
        keeper_kits_used=4,
    )
    assert booking["coach"] == "x" * 120
    assert booking["referee"] == "y" * 120
    assert booking["linesman"] == "z" * 120
    assert booking["youngest_age"] == 0
    booking = ice_hockey.book_rink(
        seeded,
        ACTOR,
        rink_id=1,
        customer_id=1,
        starts_at="2027-03-01T10:50",
        ends_at="2027-03-01T11:50",
        players=1,
        format="goalie-practice",
        purpose="practice",
        youngest_age=120,
        periods=1,
        period_minutes=12,
        goals_used=1,
        pucks_used=1,
    )
    assert booking["youngest_age"] == 120


def test_broomball_max_rink_name_and_age_boundaries(
    seeded: sqlite3.Connection,
) -> None:
    rink = broomball.create_rink(
        seeded,
        ACTOR,
        code="BB1",
        name="Harbour broomball rink",
        kind="outdoor",
        rink_size="full",
        surface="natural-ice",
        capacity=36,
        length_cm=6100,
        width_cm=3000,
        goals=2,
        spectator_seats=2000,
        changing_rooms=8,
        floodlit=True,
        scoreboard=True,
        goal_nets=True,
        boards=True,
        penalty_box=True,
        resurfacer=True,
        balls_available=24,
        broom_sets=36,
        shoe_pairs=36,
        helmet_sets=36,
        bib_sets=36,
        keeper_kits=4,
        hourly_cents=5000,
        deposit_cents=10000,
        ball_cents=250,
        broom_cents=600,
        shoe_cents=700,
        helmet_cents=400,
        bib_cents=150,
        keeper_kit_cents=1200,
    )
    assert rink["capacity"] == 36
    for field_name, code in (
        ("coach", "invalid_broomball_coach"),
        ("referee", "invalid_broomball_referee"),
        ("second_referee", "invalid_broomball_second_referee"),
    ):
        for name in (123, "x" * 121):
            with pytest.raises(MoorwiseError) as caught:
                broomball.book_rink(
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
    assert broomball.list_bookings(seeded) == []
    # A tournament with the longest extra time and a shootout at
    # the wind limit needs exactly the game clock plus extra
    # time and tournament breaks, with a broom, shoes and a
    # helmet for every player.
    booking = broomball.book_rink(
        seeded,
        ACTOR,
        rink_id=1,
        customer_id=1,
        starts_at="2027-03-01T09:00",
        ends_at="2027-03-01T10:16",
        players=36,
        purpose="tournament",
        level="advanced",
        coach="  " + "x" * 120 + "  ",
        referee="  " + "y" * 120 + "  ",
        second_referee="  " + "z" * 120 + "  ",
        youngest_age=0,
        halves=2,
        half_minutes=18,
        extra_time_minutes=10,
        penalty_shootout=True,
        ice_resurfaced=True,
        wind_knots=25,
        balls_used=12,
        brooms_used=36,
        shoes_used=36,
        helmets_used=36,
        bibs_used=36,
        keeper_kits_used=4,
    )
    assert booking["coach"] == "x" * 120
    assert booking["referee"] == "y" * 120
    assert booking["second_referee"] == "z" * 120
    assert booking["youngest_age"] == 0
    booking = broomball.book_rink(
        seeded,
        ACTOR,
        rink_id=1,
        customer_id=1,
        starts_at="2027-03-01T10:16",
        ends_at="2027-03-01T11:16",
        players=1,
        format="goalkeeper-practice",
        purpose="practice",
        youngest_age=120,
        halves=1,
        half_minutes=12,
        goals_used=1,
        balls_used=1,
    )
    assert booking["youngest_age"] == 120


def test_ringette_max_rink_name_and_age_boundaries(
    seeded: sqlite3.Connection,
) -> None:
    rink = ringette.create_rink(
        seeded,
        ACTOR,
        code="RG1",
        name="Harbour ringette rink",
        kind="outdoor",
        rink_size="championship",
        surface="natural-ice",
        capacity=36,
        length_cm=6400,
        width_cm=2800,
        goals=2,
        spectator_seats=2000,
        changing_rooms=8,
        penalty_boxes=2,
        floodlit=True,
        scoreboard=True,
        shot_clock=True,
        goal_nets=True,
        boards=True,
        free_play_lines=True,
        resurfacer=True,
        rings_available=36,
        stick_sets=36,
        skate_pairs=36,
        helmet_sets=36,
        glove_sets=36,
        bib_sets=36,
        keeper_kits=4,
        hourly_cents=5000,
        deposit_cents=10000,
        ring_cents=200,
        stick_cents=600,
        skate_cents=700,
        helmet_cents=400,
        glove_cents=300,
        bib_cents=150,
        keeper_kit_cents=1200,
    )
    assert rink["capacity"] == 36
    for field_name, code in (
        ("coach", "invalid_ringette_coach"),
        ("referee", "invalid_ringette_referee"),
        ("second_referee", "invalid_ringette_second_referee"),
    ):
        for name in (123, "x" * 121):
            with pytest.raises(MoorwiseError) as caught:
                ringette.book_rink(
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
    assert ringette.list_bookings(seeded) == []
    # A tournament with the longest halves and extra time, a
    # shootout and a sin bin at the wind limit needs exactly
    # the game clock plus extra time and tournament breaks,
    # with a stick and skates for every player.
    booking = ringette.book_rink(
        seeded,
        ACTOR,
        rink_id=1,
        customer_id=1,
        starts_at="2027-03-01T09:00",
        ends_at="2027-03-01T10:30",
        players=36,
        purpose="tournament",
        level="advanced",
        coach="  " + "x" * 120 + "  ",
        referee="  " + "y" * 120 + "  ",
        second_referee="  " + "z" * 120 + "  ",
        youngest_age=0,
        halves=2,
        half_minutes=25,
        extra_time_minutes=10,
        penalty_shootout=True,
        shot_clock_seconds=30,
        free_play_lines=True,
        sin_bin=True,
        ice_resurfaced=True,
        wind_knots=25,
        rings_used=12,
        sticks_used=36,
        skates_used=36,
        helmets_used=36,
        gloves_used=36,
        bibs_used=36,
        keeper_kits_used=4,
    )
    assert booking["coach"] == "x" * 120
    assert booking["referee"] == "y" * 120
    assert booking["second_referee"] == "z" * 120
    assert booking["youngest_age"] == 0
    booking = ringette.book_rink(
        seeded,
        ACTOR,
        rink_id=1,
        customer_id=1,
        starts_at="2027-03-01T10:30",
        ends_at="2027-03-01T11:30",
        players=12,
        purpose="practice",
        youngest_age=120,
        halves=1,
        half_minutes=15,
        shot_clock_seconds=0,
        rings_used=1,
    )
    assert booking["youngest_age"] == 120


def test_roller_hockey_max_rink_name_and_age_boundaries(
    seeded: sqlite3.Connection,
) -> None:
    rink = roller_hockey.create_rink(
        seeded,
        ACTOR,
        code="RO1",
        name="Harbour roller hockey rink",
        kind="outdoor",
        rink_size="championship",
        surface="polished-concrete",
        capacity=30,
        length_cm=6000,
        width_cm=3000,
        goals=2,
        spectator_seats=2000,
        changing_rooms=8,
        floodlit=True,
        scoreboard=True,
        goal_nets=True,
        boards=True,
        penalty_box=True,
        pucks_available=36,
        stick_sets=30,
        skate_pairs=30,
        helmet_sets=30,
        glove_sets=30,
        shin_guard_sets=30,
        keeper_kits=4,
        hourly_cents=4000,
        deposit_cents=8000,
        puck_cents=250,
        stick_cents=500,
        skate_cents=600,
        helmet_cents=400,
        glove_cents=200,
        shin_guard_cents=300,
        keeper_kit_cents=1000,
    )
    assert rink["capacity"] == 30
    for field_name, code in (
        ("coach", "invalid_roller_hockey_coach"),
        ("referee", "invalid_roller_hockey_referee"),
        ("linesman", "invalid_roller_hockey_linesman"),
    ):
        for name in (123, "x" * 121):
            with pytest.raises(MoorwiseError) as caught:
                roller_hockey.book_rink(
                    seeded,
                    ACTOR,
                    rink_id=1,
                    customer_id=1,
                    starts_at="2027-03-01T09:00",
                    ends_at="2027-03-01T10:00",
                    players=10,
                    **{field_name: name},  # type: ignore[arg-type]
                )
            assert caught.value.code == code
    assert roller_hockey.list_bookings(seeded) == []
    # A tournament with body checking, extra time and a
    # shootout at the wind limit needs exactly the game clock
    # plus extra time and tournament breaks, with a stick,
    # skates, a helmet and shin guards for every player.
    booking = roller_hockey.book_rink(
        seeded,
        ACTOR,
        rink_id=1,
        customer_id=1,
        starts_at="2027-03-01T09:00",
        ends_at="2027-03-01T10:35",
        players=30,
        purpose="tournament",
        level="advanced",
        coach="  " + "x" * 120 + "  ",
        referee="  " + "y" * 120 + "  ",
        linesman="  " + "z" * 120 + "  ",
        youngest_age=0,
        periods=3,
        period_minutes=20,
        body_checking=True,
        extra_time_minutes=5,
        penalty_shootout=True,
        wind_knots=20,
        pucks_used=12,
        sticks_used=30,
        skates_used=30,
        helmets_used=30,
        gloves_used=30,
        shin_guards_used=30,
        keeper_kits_used=4,
    )
    assert booking["coach"] == "x" * 120
    assert booking["referee"] == "y" * 120
    assert booking["linesman"] == "z" * 120
    assert booking["youngest_age"] == 0
    booking = roller_hockey.book_rink(
        seeded,
        ACTOR,
        rink_id=1,
        customer_id=1,
        starts_at="2027-03-01T10:35",
        ends_at="2027-03-01T11:35",
        players=1,
        format="goalie-practice",
        purpose="practice",
        youngest_age=120,
        periods=1,
        period_minutes=12,
        goals_used=1,
        pucks_used=1,
    )
    assert booking["youngest_age"] == 120
