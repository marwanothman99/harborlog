"""Boundary tests for cricket, baseball, netball and gaelic football."""

import sqlite3

import pytest

from harborlog import baseball, cricket, gaelic_football, netball
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def test_cricket_max_ground_name_and_age_boundaries(
    seeded: sqlite3.Connection,
) -> None:
    ground = cricket.create_ground(
        seeded,
        ACTOR,
        code="CK1",
        name="Harbour cricket ground",
        kind="oval",
        capacity=40,
        boundary_m=90,
        pitch_length_cm=2100,
        surface="grass",
        spectator_seats=2000,
        changing_rooms=8,
        floodlit=True,
        scoreboard=True,
        pitch_covers=True,
        sightscreens=2,
        nets=6,
        bat_sets=40,
        pad_sets=40,
        glove_pairs=40,
        helmet_sets=40,
        stump_sets=4,
        balls_available=36,
        hourly_cents=5000,
        deposit_cents=10000,
        bat_cents=400,
        pad_cents=300,
        glove_cents=250,
        helmet_cents=350,
        stump_cents=500,
        ball_cents=200,
    )
    assert ground["capacity"] == 40
    for field_name, code in (
        ("coach", "invalid_cricket_coach"),
        ("umpire", "invalid_cricket_umpire"),
        ("second_umpire", "invalid_cricket_second_umpire"),
        ("scorer", "invalid_cricket_scorer"),
    ):
        for name in (123, "x" * 121):
            with pytest.raises(MoorwiseError) as caught:
                cricket.book_ground(
                    seeded,
                    ACTOR,
                    ground_id=1,
                    customer_id=1,
                    starts_at="2027-03-01T09:00",
                    ends_at="2027-03-01T10:00",
                    players=22,
                    **{field_name: name},  # type: ignore[arg-type]
                )
            assert caught.value.code == code
    assert cricket.list_bookings(seeded) == []
    # Exactly 120 characters after trimming is allowed and stored
    # trimmed; zero youngest age means undeclared. A 20-over
    # tournament at the wind limit needs exactly two innings at
    # four minutes an over plus tournament breaks.
    booking = cricket.book_ground(
        seeded,
        ACTOR,
        ground_id=1,
        customer_id=1,
        starts_at="2027-03-01T09:00",
        ends_at="2027-03-01T12:10",
        players=40,
        purpose="tournament",
        level="advanced",
        coach="  " + "x" * 120 + "  ",
        umpire="  " + "y" * 120 + "  ",
        second_umpire="  " + "z" * 120 + "  ",
        scorer="  " + "w" * 120 + "  ",
        youngest_age=0,
        overs=20,
        innings=2,
        wind_knots=30,
        bats_used=40,
        pads_used=40,
        gloves_used=40,
        helmets_used=40,
        stumps_used=2,
        balls_used=36,
    )
    assert booking["coach"] == "x" * 120
    assert booking["umpire"] == "y" * 120
    assert booking["second_umpire"] == "z" * 120
    assert booking["scorer"] == "w" * 120
    assert booking["youngest_age"] == 0
    booking = cricket.book_ground(
        seeded,
        ACTOR,
        ground_id=1,
        customer_id=1,
        starts_at="2027-03-01T12:10",
        ends_at="2027-03-01T13:10",
        players=2,
        format="nets-practice",
        purpose="practice",
        youngest_age=120,
        overs=10,
        innings=1,
        nets_used=1,
        helmets_used=2,
        stumps_used=1,
        balls_used=1,
    )
    assert booking["youngest_age"] == 120


def test_baseball_max_diamond_name_and_age_boundaries(
    seeded: sqlite3.Connection,
) -> None:
    diamond = baseball.create_diamond(
        seeded,
        ACTOR,
        code="BB1",
        name="Harbour baseball diamond",
        kind="regulation",
        capacity=44,
        base_distance_m=28,
        mound_distance_m=19,
        fence_distance_m=125,
        surface="grass",
        spectator_seats=2000,
        floodlit=True,
        scoreboard=True,
        backstop=True,
        dugouts=2,
        bullpens=2,
        batting_cages=4,
        bat_sets=44,
        glove_pairs=44,
        helmet_sets=44,
        catcher_kits=4,
        pitching_machines=2,
        balls_available=48,
        hourly_cents=6000,
        deposit_cents=12000,
        bat_cents=400,
        glove_cents=300,
        helmet_cents=350,
        catcher_cents=900,
        ball_cents=150,
        machine_cents=2000,
    )
    assert diamond["capacity"] == 44
    for field_name, code in (
        ("coach", "invalid_baseball_coach"),
        ("umpire", "invalid_baseball_umpire"),
        ("base_umpire", "invalid_baseball_base_umpire"),
    ):
        for name in (123, "x" * 121):
            with pytest.raises(MoorwiseError) as caught:
                baseball.book_diamond(
                    seeded,
                    ACTOR,
                    diamond_id=1,
                    customer_id=1,
                    starts_at="2027-03-01T09:00",
                    ends_at="2027-03-01T10:00",
                    players=18,
                    **{field_name: name},  # type: ignore[arg-type]
                )
            assert caught.value.code == code
    assert baseball.list_bookings(seeded) == []
    # A nine-inning tournament at the wind limit needs exactly
    # the innings plus tournament breaks.
    booking = baseball.book_diamond(
        seeded,
        ACTOR,
        diamond_id=1,
        customer_id=1,
        starts_at="2027-03-01T09:00",
        ends_at="2027-03-01T12:30",
        players=44,
        purpose="tournament",
        level="advanced",
        coach="  " + "x" * 120 + "  ",
        umpire="  " + "y" * 120 + "  ",
        base_umpire="  " + "z" * 120 + "  ",
        innings=9,
        youngest_age=0,
        designated_hitter=True,
        mercy_rule_runs=15,
        wind_knots=25,
        bats_used=44,
        gloves_used=44,
        helmets_used=44,
        catcher_kits_used=4,
        balls_used=48,
    )
    assert booking["coach"] == "x" * 120
    assert booking["umpire"] == "y" * 120
    assert booking["base_umpire"] == "z" * 120
    assert booking["youngest_age"] == 0
    booking = baseball.book_diamond(
        seeded,
        ACTOR,
        diamond_id=1,
        customer_id=1,
        starts_at="2027-03-01T12:30",
        ends_at="2027-03-01T13:30",
        players=2,
        format="batting-practice",
        purpose="practice",
        youngest_age=120,
        balls_used=1,
        machines_used=2,
    )
    assert booking["youngest_age"] == 120


def test_netball_max_court_name_and_age_boundaries(
    seeded: sqlite3.Connection,
) -> None:
    court = netball.create_court(
        seeded,
        ACTOR,
        code="NB1",
        name="Harbour netball court",
        kind="outdoor",
        court_size="full",
        surface="acrylic",
        capacity=28,
        length_cm=3100,
        width_cm=1600,
        goal_posts=2,
        ring_height_cm=305,
        spectator_seats=500,
        floodlit=True,
        scoreboard=True,
        post_padding=True,
        balls_available=24,
        bib_sets=28,
        shoe_pairs=28,
        hourly_cents=3000,
        deposit_cents=5000,
        ball_cents=200,
        bib_cents=150,
        shoe_cents=300,
    )
    assert court["capacity"] == 28
    for field_name, code in (
        ("coach", "invalid_netball_coach"),
        ("umpire", "invalid_netball_umpire"),
        ("second_umpire", "invalid_netball_second_umpire"),
    ):
        for name in (123, "x" * 121):
            with pytest.raises(MoorwiseError) as caught:
                netball.book_court(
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
    assert netball.list_bookings(seeded) == []
    # A tournament with extra time at the wind limit needs
    # exactly the game clock plus extra time and breaks.
    booking = netball.book_court(
        seeded,
        ACTOR,
        court_id=1,
        customer_id=1,
        starts_at="2027-03-01T09:00",
        ends_at="2027-03-01T10:35",
        players=28,
        purpose="tournament",
        level="advanced",
        coach="  " + "x" * 120 + "  ",
        umpire="  " + "y" * 120 + "  ",
        second_umpire="  " + "z" * 120 + "  ",
        youngest_age=0,
        quarters=4,
        quarter_minutes=15,
        extra_time_minutes=5,
        wind_knots=20,
        balls_used=12,
        bibs_used=28,
        shoes_used=28,
    )
    assert booking["coach"] == "x" * 120
    assert booking["umpire"] == "y" * 120
    assert booking["second_umpire"] == "z" * 120
    assert booking["youngest_age"] == 0
    booking = netball.book_court(
        seeded,
        ACTOR,
        court_id=1,
        customer_id=1,
        starts_at="2027-03-01T10:35",
        ends_at="2027-03-01T11:35",
        players=1,
        format="shooting-practice",
        purpose="practice",
        youngest_age=120,
        goals_used=1,
        balls_used=1,
    )
    assert booking["youngest_age"] == 120


def test_gaelic_football_max_pitch_name_and_age_boundaries(
    seeded: sqlite3.Connection,
) -> None:
    pitch = gaelic_football.create_pitch(
        seeded,
        ACTOR,
        code="GF1",
        name="Harbour gaelic football pitch",
        kind="full",
        surface="grass",
        capacity=44,
        length_cm=14500,
        width_cm=9000,
        goals=2,
        changing_rooms=8,
        spectator_seats=3000,
        floodlit=True,
        scoreboard=True,
        goal_nets=True,
        dugouts=4,
        balls_available=24,
        bib_sets=44,
        glove_sets=44,
        mouthguards=44,
        boot_pairs=44,
        hourly_cents=5000,
        deposit_cents=10000,
        ball_cents=250,
        bib_cents=150,
        glove_cents=300,
        mouthguard_cents=200,
        boot_cents=700,
    )
    assert pitch["capacity"] == 44
    for field_name, code in (
        ("coach", "invalid_gaelic_football_coach"),
        ("referee", "invalid_gaelic_football_referee"),
        ("linesman", "invalid_gaelic_football_linesman"),
        ("timekeeper", "invalid_gaelic_football_timekeeper"),
    ):
        for name in (123, "x" * 121):
            with pytest.raises(MoorwiseError) as caught:
                gaelic_football.book_pitch(
                    seeded,
                    ACTOR,
                    pitch_id=1,
                    customer_id=1,
                    starts_at="2027-03-01T09:00",
                    ends_at="2027-03-01T10:00",
                    players=30,
                    **{field_name: name},  # type: ignore[arg-type]
                )
            assert caught.value.code == code
    assert gaelic_football.list_bookings(seeded) == []
    # A tournament with the longest extra time at the wind
    # limit needs exactly the game clock plus extra time and
    # tournament breaks, with a mouthguard for every player.
    booking = gaelic_football.book_pitch(
        seeded,
        ACTOR,
        pitch_id=1,
        customer_id=1,
        starts_at="2027-03-01T09:00",
        ends_at="2027-03-01T10:55",
        players=44,
        purpose="tournament",
        level="advanced",
        coach="  " + "x" * 120 + "  ",
        referee="  " + "y" * 120 + "  ",
        linesman="  " + "z" * 120 + "  ",
        timekeeper="  " + "w" * 120 + "  ",
        youngest_age=0,
        halves=2,
        half_minutes=35,
        extra_time_minutes=20,
        advanced_mark=True,
        sin_bin=True,
        wind_knots=25,
        balls_used=12,
        bibs_used=44,
        gloves_used=44,
        mouthguards_used=44,
        boots_used=44,
    )
    assert booking["coach"] == "x" * 120
    assert booking["referee"] == "y" * 120
    assert booking["linesman"] == "z" * 120
    assert booking["timekeeper"] == "w" * 120
    assert booking["youngest_age"] == 0
    booking = gaelic_football.book_pitch(
        seeded,
        ACTOR,
        pitch_id=1,
        customer_id=1,
        starts_at="2027-03-01T10:55",
        ends_at="2027-03-01T11:55",
        players=14,
        format="7-a-side",
        purpose="practice",
        youngest_age=120,
        halves=2,
        half_minutes=15,
        balls_used=1,
    )
    assert booking["youngest_age"] == 120
