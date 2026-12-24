"""Boundary tests for bandy, rink hockey, floorball and tchoukball."""

import sqlite3

import pytest

from harborlog import bandy, floorball, rink_hockey, tchoukball
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def test_bandy_max_rink_name_and_age_boundaries(
    seeded: sqlite3.Connection,
) -> None:
    rink = bandy.create_rink(
        seeded,
        ACTOR,
        code="BA1",
        name="Harbour bandy rink",
        kind="outdoor",
        surface="natural-ice",
        capacity=36,
        length_cm=11000,
        width_cm=6500,
        goals=2,
        spectator_seats=2000,
        changing_rooms=8,
        penalty_boxes=2,
        floodlit=True,
        scoreboard=True,
        goal_nets=True,
        boards=True,
        resurfacer=True,
        balls_available=36,
        stick_sets=36,
        helmet_sets=36,
        bib_sets=36,
        skate_pairs=36,
        keeper_kits=4,
        hourly_cents=5000,
        deposit_cents=10000,
        ball_cents=200,
        stick_cents=600,
        helmet_cents=400,
        bib_cents=150,
        skate_cents=700,
        keeper_kit_cents=1200,
    )
    assert rink["capacity"] == 36
    for field_name, code in (
        ("coach", "invalid_bandy_coach"),
        ("referee", "invalid_bandy_referee"),
        ("linesman", "invalid_bandy_linesman"),
    ):
        for name in (123, "x" * 121):
            with pytest.raises(MoorwiseError) as caught:
                bandy.book_rink(
                    seeded,
                    ACTOR,
                    rink_id=1,
                    customer_id=1,
                    starts_at="2027-03-01T09:00",
                    ends_at="2027-03-01T10:00",
                    players=22,
                    **{field_name: name},  # type: ignore[arg-type]
                )
            assert caught.value.code == code
    assert bandy.list_bookings(seeded) == []
    # Exactly 120 characters after trimming is allowed and stored
    # trimmed; zero youngest age means undeclared. A tournament
    # with the longest extra time, penalty strokes and a sin bin
    # at the wind limit needs exactly the game clock plus extra
    # time and tournament breaks, with a stick for every
    # outfield player and a helmet for everyone.
    booking = bandy.book_rink(
        seeded,
        ACTOR,
        rink_id=1,
        customer_id=1,
        starts_at="2027-03-01T09:00",
        ends_at="2027-03-01T11:20",
        players=36,
        purpose="tournament",
        level="advanced",
        coach="  " + "x" * 120 + "  ",
        referee="  " + "y" * 120 + "  ",
        linesman="  " + "z" * 120 + "  ",
        youngest_age=0,
        halves=2,
        half_minutes=45,
        extra_time_minutes=20,
        penalty_strokes=True,
        sin_bin=True,
        ice_resurfaced=True,
        wind_knots=25,
        balls_used=12,
        sticks_used=34,
        helmets_used=36,
        bibs_used=36,
        skates_used=36,
        keeper_kits_used=4,
    )
    assert booking["coach"] == "x" * 120
    assert booking["referee"] == "y" * 120
    assert booking["linesman"] == "z" * 120
    assert booking["youngest_age"] == 0
    booking = bandy.book_rink(
        seeded,
        ACTOR,
        rink_id=1,
        customer_id=1,
        starts_at="2027-03-01T11:20",
        ends_at="2027-03-01T12:20",
        players=1,
        format="skills-practice",
        purpose="practice",
        youngest_age=120,
        halves=1,
        half_minutes=20,
        goals_used=1,
        balls_used=1,
    )
    assert booking["youngest_age"] == 120


def test_rink_hockey_max_rink_name_and_age_boundaries(
    seeded: sqlite3.Connection,
) -> None:
    rink = rink_hockey.create_rink(
        seeded,
        ACTOR,
        code="RH1",
        name="Harbour rink hockey rink",
        kind="outdoor",
        rink_size="championship",
        surface="sport-court",
        capacity=30,
        length_cm=4400,
        width_cm=2200,
        goals=2,
        spectator_seats=2000,
        changing_rooms=8,
        floodlit=True,
        scoreboard=True,
        goal_nets=True,
        boards=True,
        penalty_box=True,
        balls_available=24,
        stick_sets=30,
        skate_pairs=30,
        helmet_sets=30,
        glove_sets=30,
        keeper_kits=4,
        hourly_cents=4000,
        deposit_cents=8000,
        ball_cents=250,
        stick_cents=500,
        skate_cents=600,
        helmet_cents=400,
        glove_cents=200,
        keeper_kit_cents=1000,
    )
    assert rink["capacity"] == 30
    for field_name, code in (
        ("coach", "invalid_rink_hockey_coach"),
        ("referee", "invalid_rink_hockey_referee"),
        ("second_referee", "invalid_rink_hockey_second_referee"),
    ):
        for name in (123, "x" * 121):
            with pytest.raises(MoorwiseError) as caught:
                rink_hockey.book_rink(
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
    assert rink_hockey.list_bookings(seeded) == []
    # A tournament with the longest extra time and a shootout at
    # the wind limit needs exactly the game clock plus extra
    # time and tournament breaks, with a stick and skates for
    # every player.
    booking = rink_hockey.book_rink(
        seeded,
        ACTOR,
        rink_id=1,
        customer_id=1,
        starts_at="2027-03-01T09:00",
        ends_at="2027-03-01T10:30",
        players=30,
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
        wind_knots=25,
        balls_used=12,
        sticks_used=30,
        skates_used=30,
        helmets_used=30,
        gloves_used=30,
        keeper_kits_used=4,
    )
    assert booking["coach"] == "x" * 120
    assert booking["referee"] == "y" * 120
    assert booking["second_referee"] == "z" * 120
    assert booking["youngest_age"] == 0
    booking = rink_hockey.book_rink(
        seeded,
        ACTOR,
        rink_id=1,
        customer_id=1,
        starts_at="2027-03-01T10:30",
        ends_at="2027-03-01T11:30",
        players=1,
        format="goalkeeper-practice",
        purpose="practice",
        youngest_age=120,
        halves=1,
        half_minutes=15,
        goals_used=1,
        balls_used=1,
    )
    assert booking["youngest_age"] == 120


def test_floorball_max_rink_name_and_age_boundaries(
    seeded: sqlite3.Connection,
) -> None:
    rink = floorball.create_rink(
        seeded,
        ACTOR,
        code="FB1",
        name="Harbour floorball rink",
        kind="full",
        surface="parquet",
        capacity=30,
        length_cm=4400,
        width_cm=2200,
        ceiling_cm=1500,
        goals=2,
        board_height_cm=50,
        spectator_seats=1000,
        scoreboard=True,
        penalty_benches=True,
        balls_available=36,
        stick_sets=30,
        bib_sets=30,
        keeper_kits=4,
        eyewear_sets=30,
        hourly_cents=4000,
        deposit_cents=8000,
        ball_cents=250,
        stick_cents=500,
        bib_cents=150,
        keeper_kit_cents=1000,
        eyewear_cents=200,
    )
    assert rink["capacity"] == 30
    for field_name, code in (
        ("coach", "invalid_floorball_coach"),
        ("referee", "invalid_floorball_referee"),
        ("second_referee", "invalid_floorball_second_referee"),
    ):
        for name in (123, "x" * 121):
            with pytest.raises(MoorwiseError) as caught:
                floorball.book_rink(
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
    assert floorball.list_bookings(seeded) == []
    # A tournament with the longest extra time and a shootout
    # needs exactly the game clock plus extra time and
    # tournament breaks, with sticks for every court player
    # and none for the goalkeepers.
    booking = floorball.book_rink(
        seeded,
        ACTOR,
        rink_id=1,
        customer_id=1,
        starts_at="2027-03-01T09:00",
        ends_at="2027-03-01T10:40",
        players=30,
        purpose="tournament",
        level="advanced",
        coach="  " + "x" * 120 + "  ",
        referee="  " + "y" * 120 + "  ",
        second_referee="  " + "z" * 120 + "  ",
        youngest_age=0,
        periods=3,
        period_minutes=20,
        extra_time_minutes=10,
        penalty_shootout=True,
        balls_used=12,
        sticks_used=28,
        bibs_used=30,
        keeper_kits_used=4,
        eyewear_used=30,
    )
    assert booking["coach"] == "x" * 120
    assert booking["referee"] == "y" * 120
    assert booking["second_referee"] == "z" * 120
    assert booking["youngest_age"] == 0
    booking = floorball.book_rink(
        seeded,
        ACTOR,
        rink_id=1,
        customer_id=1,
        starts_at="2027-03-01T10:40",
        ends_at="2027-03-01T11:40",
        players=1,
        format="skills-practice",
        purpose="practice",
        youngest_age=120,
        periods=1,
        period_minutes=10,
        goals_used=1,
        balls_used=1,
    )
    assert booking["youngest_age"] == 120


def test_tchoukball_max_court_name_and_age_boundaries(
    seeded: sqlite3.Connection,
) -> None:
    court = tchoukball.create_court(
        seeded,
        ACTOR,
        code="TB1",
        name="Harbour tchoukball court",
        kind="outdoor",
        court_size="full",
        surface="acrylic",
        capacity=28,
        length_cm=4200,
        width_cm=2200,
        rebound_frames=2,
        forbidden_zone_cm=300,
        spectator_seats=500,
        floodlit=True,
        scoreboard=True,
        landing_mats=True,
        balls_available=24,
        bib_sets=28,
        knee_pads=28,
        shoe_pairs=28,
        hourly_cents=4000,
        deposit_cents=8000,
        ball_cents=250,
        bib_cents=150,
        knee_pad_cents=200,
        shoe_cents=300,
    )
    assert court["capacity"] == 28
    for field_name, code in (
        ("coach", "invalid_tchoukball_coach"),
        ("referee", "invalid_tchoukball_referee"),
        ("second_referee", "invalid_tchoukball_second_referee"),
    ):
        for name in (123, "x" * 121):
            with pytest.raises(MoorwiseError) as caught:
                tchoukball.book_court(
                    seeded,
                    ACTOR,
                    court_id=1,
                    customer_id=1,
                    starts_at="2027-03-01T09:00",
                    ends_at="2027-03-01T10:00",
                    players=14,
                    **{field_name: name},  # type: ignore[arg-type]
                )
            assert caught.value.code == code
    assert tchoukball.list_bookings(seeded) == []
    # A tournament with extra time at the wind limit needs
    # exactly the game clock plus extra time and tournament
    # breaks, over the senior forbidden zone.
    booking = tchoukball.book_court(
        seeded,
        ACTOR,
        court_id=1,
        customer_id=1,
        starts_at="2027-03-01T09:00",
        ends_at="2027-03-01T10:20",
        players=28,
        purpose="tournament",
        level="advanced",
        coach="  " + "x" * 120 + "  ",
        referee="  " + "y" * 120 + "  ",
        second_referee="  " + "z" * 120 + "  ",
        youngest_age=0,
        periods=3,
        period_minutes=15,
        extra_time_minutes=5,
        max_passes=3,
        wind_knots=20,
        balls_used=12,
        bibs_used=28,
        knee_pads_used=28,
        shoes_used=28,
    )
    assert booking["coach"] == "x" * 120
    assert booking["referee"] == "y" * 120
    assert booking["second_referee"] == "z" * 120
    assert booking["youngest_age"] == 0
    booking = tchoukball.book_court(
        seeded,
        ACTOR,
        court_id=1,
        customer_id=1,
        starts_at="2027-03-01T10:20",
        ends_at="2027-03-01T11:20",
        players=1,
        format="frame-practice",
        purpose="practice",
        youngest_age=120,
        periods=1,
        period_minutes=10,
        frames_used=1,
        max_passes=1,
        balls_used=1,
    )
    assert booking["youngest_age"] == 120
