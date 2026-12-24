"""Boundary tests for Australian football, hurling, shinty and korfball."""

import sqlite3

import pytest

from harborlog import australian_football, hurling, korfball, shinty
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def test_australian_football_max_oval_name_and_age_boundaries(
    seeded: sqlite3.Connection,
) -> None:
    oval = australian_football.create_oval(
        seeded,
        ACTOR,
        code="AF1",
        name="Harbour australian football oval",
        kind="full",
        surface="grass",
        capacity=48,
        length_cm=18500,
        width_cm=15500,
        post_sets=2,
        changing_rooms=8,
        spectator_seats=5000,
        floodlit=True,
        scoreboard=True,
        padded_posts=True,
        siren=True,
        interchange_benches=2,
        balls_available=24,
        bib_sets=48,
        mouthguards=48,
        boot_pairs=48,
        headgear_sets=48,
        hourly_cents=5000,
        deposit_cents=10000,
        ball_cents=250,
        bib_cents=150,
        mouthguard_cents=200,
        boot_cents=700,
        headgear_cents=400,
    )
    assert oval["capacity"] == 48
    for field_name, code in (
        ("coach", "invalid_australian_football_coach"),
        ("field_umpire", "invalid_australian_football_field_umpire"),
        ("boundary_umpire", "invalid_australian_football_boundary_umpire"),
        ("goal_umpire", "invalid_australian_football_goal_umpire"),
        ("timekeeper", "invalid_australian_football_timekeeper"),
    ):
        for name in (123, "x" * 121):
            with pytest.raises(MoorwiseError) as caught:
                australian_football.book_oval(
                    seeded,
                    ACTOR,
                    oval_id=1,
                    customer_id=1,
                    starts_at="2027-03-01T09:00",
                    ends_at="2027-03-01T10:00",
                    players=36,
                    **{field_name: name},  # type: ignore[arg-type]
                )
            assert caught.value.code == code
    assert australian_football.list_bookings(seeded) == []
    # Exactly 120 characters after trimming is allowed and stored
    # trimmed; zero youngest age means undeclared. A tournament
    # with the longest extra time at the wind limit needs exactly
    # the game clock plus extra time and tournament breaks, with
    # a mouthguard for every player and a timed send-off.
    booking = australian_football.book_oval(
        seeded,
        ACTOR,
        oval_id=1,
        customer_id=1,
        starts_at="2027-03-01T09:00",
        ends_at="2027-03-01T11:00",
        players=48,
        purpose="tournament",
        level="advanced",
        coach="  " + "x" * 120 + "  ",
        field_umpire="  " + "y" * 120 + "  ",
        boundary_umpire="  " + "z" * 120 + "  ",
        goal_umpire="  " + "w" * 120 + "  ",
        timekeeper="  " + "v" * 120 + "  ",
        youngest_age=0,
        contact="full-contact",
        quarters=4,
        quarter_minutes=20,
        extra_time_minutes=10,
        send_off=True,
        wind_knots=30,
        balls_used=12,
        bibs_used=48,
        mouthguards_used=48,
        boots_used=48,
        headgear_used=48,
    )
    assert booking["coach"] == "x" * 120
    assert booking["field_umpire"] == "y" * 120
    assert booking["boundary_umpire"] == "z" * 120
    assert booking["goal_umpire"] == "w" * 120
    assert booking["timekeeper"] == "v" * 120
    assert booking["youngest_age"] == 0
    booking = australian_football.book_oval(
        seeded,
        ACTOR,
        oval_id=1,
        customer_id=1,
        starts_at="2027-03-01T11:00",
        ends_at="2027-03-01T12:00",
        players=18,
        format="9-a-side",
        purpose="practice",
        youngest_age=120,
        contact="non-contact",
        restart="throw-up",
        quarters=4,
        quarter_minutes=10,
        balls_used=1,
    )
    assert booking["youngest_age"] == 120


def test_hurling_max_pitch_name_and_age_boundaries(
    seeded: sqlite3.Connection,
) -> None:
    pitch = hurling.create_pitch(
        seeded,
        ACTOR,
        code="HU1",
        name="Harbour hurling pitch",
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
        hurley_sets=44,
        helmet_sets=44,
        bib_sets=44,
        boot_pairs=44,
        hourly_cents=5000,
        deposit_cents=10000,
        ball_cents=250,
        hurley_cents=600,
        helmet_cents=500,
        bib_cents=150,
        boot_cents=700,
    )
    assert pitch["capacity"] == 44
    for field_name, code in (
        ("coach", "invalid_hurling_coach"),
        ("referee", "invalid_hurling_referee"),
        ("linesman", "invalid_hurling_linesman"),
        ("umpire", "invalid_hurling_umpire"),
        ("timekeeper", "invalid_hurling_timekeeper"),
    ):
        for name in (123, "x" * 121):
            with pytest.raises(MoorwiseError) as caught:
                hurling.book_pitch(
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
    assert hurling.list_bookings(seeded) == []
    # A tournament with the longest extra time and a penalty
    # competition at the wind limit needs exactly the game clock
    # plus extra time and tournament breaks, with a hurley and a
    # helmet for every player and a timed sin bin.
    booking = hurling.book_pitch(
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
        umpire="  " + "w" * 120 + "  ",
        timekeeper="  " + "v" * 120 + "  ",
        youngest_age=0,
        halves=2,
        half_minutes=35,
        extra_time_minutes=20,
        sin_bin=True,
        penalty_competition=True,
        wind_knots=25,
        balls_used=24,
        hurleys_used=44,
        helmets_used=44,
        bibs_used=44,
        boots_used=44,
    )
    assert booking["coach"] == "x" * 120
    assert booking["referee"] == "y" * 120
    assert booking["linesman"] == "z" * 120
    assert booking["umpire"] == "w" * 120
    assert booking["timekeeper"] == "v" * 120
    assert booking["youngest_age"] == 0
    booking = hurling.book_pitch(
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
        half_minutes=10,
        balls_used=1,
        helmets_used=14,
    )
    assert booking["youngest_age"] == 120


def test_shinty_max_pitch_name_and_age_boundaries(
    seeded: sqlite3.Connection,
) -> None:
    pitch = shinty.create_pitch(
        seeded,
        ACTOR,
        code="SH1",
        name="Harbour shinty pitch",
        kind="full",
        surface="grass",
        capacity=40,
        length_cm=15500,
        width_cm=7300,
        goals=2,
        spectator_seats=1000,
        changing_rooms=8,
        floodlit=True,
        scoreboard=True,
        goal_nets=True,
        balls_available=24,
        caman_sets=40,
        helmet_sets=40,
        bib_sets=40,
        boot_pairs=40,
        keeper_kits=4,
        hourly_cents=5000,
        deposit_cents=10000,
        ball_cents=250,
        caman_cents=600,
        helmet_cents=500,
        bib_cents=150,
        boot_cents=700,
        keeper_kit_cents=900,
    )
    assert pitch["capacity"] == 40
    for field_name, code in (
        ("coach", "invalid_shinty_coach"),
        ("referee", "invalid_shinty_referee"),
        ("goal_judge", "invalid_shinty_goal_judge"),
    ):
        for name in (123, "x" * 121):
            with pytest.raises(MoorwiseError) as caught:
                shinty.book_pitch(
                    seeded,
                    ACTOR,
                    pitch_id=1,
                    customer_id=1,
                    starts_at="2027-03-01T09:00",
                    ends_at="2027-03-01T10:00",
                    players=24,
                    **{field_name: name},  # type: ignore[arg-type]
                )
            assert caught.value.code == code
    assert shinty.list_bookings(seeded) == []
    # A tournament with the longest extra time at the wind limit
    # needs exactly the game clock plus extra time and tournament
    # breaks, with a caman for every player.
    booking = shinty.book_pitch(
        seeded,
        ACTOR,
        pitch_id=1,
        customer_id=1,
        starts_at="2027-03-01T09:00",
        ends_at="2027-03-01T11:20",
        players=40,
        purpose="tournament",
        level="advanced",
        coach="  " + "x" * 120 + "  ",
        referee="  " + "y" * 120 + "  ",
        goal_judge="  " + "z" * 120 + "  ",
        youngest_age=0,
        halves=2,
        half_minutes=45,
        extra_time_minutes=20,
        wind_knots=30,
        balls_used=12,
        camans_used=40,
        helmets_used=40,
        bibs_used=40,
        boots_used=40,
        keeper_kits_used=4,
    )
    assert booking["coach"] == "x" * 120
    assert booking["referee"] == "y" * 120
    assert booking["goal_judge"] == "z" * 120
    assert booking["youngest_age"] == 0
    booking = shinty.book_pitch(
        seeded,
        ACTOR,
        pitch_id=1,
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


def test_korfball_max_court_name_and_age_boundaries(
    seeded: sqlite3.Connection,
) -> None:
    court = korfball.create_court(
        seeded,
        ACTOR,
        code="KB1",
        name="Harbour korfball court",
        kind="outdoor",
        court_size="full",
        surface="acrylic",
        capacity=32,
        length_cm=4000,
        width_cm=2100,
        korfs=2,
        korf_height_cm=350,
        spectator_seats=500,
        floodlit=True,
        scoreboard=True,
        shot_clock=True,
        post_padding=True,
        balls_available=24,
        bib_sets=32,
        shoe_pairs=32,
        hourly_cents=3000,
        deposit_cents=5000,
        ball_cents=200,
        bib_cents=150,
        shoe_cents=300,
    )
    assert court["capacity"] == 32
    for field_name, code in (
        ("coach", "invalid_korfball_coach"),
        ("referee", "invalid_korfball_referee"),
        ("second_referee", "invalid_korfball_second_referee"),
    ):
        for name in (123, "x" * 121):
            with pytest.raises(MoorwiseError) as caught:
                korfball.book_court(
                    seeded,
                    ACTOR,
                    court_id=1,
                    customer_id=1,
                    starts_at="2027-03-01T09:00",
                    ends_at="2027-03-01T10:00",
                    players=16,
                    **{field_name: name},  # type: ignore[arg-type]
                )
            assert caught.value.code == code
    assert korfball.list_bookings(seeded) == []
    # A tournament with extra time and the shot clock at the wind
    # limit needs exactly the game clock plus extra time and
    # tournament breaks.
    booking = korfball.book_court(
        seeded,
        ACTOR,
        court_id=1,
        customer_id=1,
        starts_at="2027-03-01T09:00",
        ends_at="2027-03-01T10:35",
        players=32,
        purpose="tournament",
        level="advanced",
        coach="  " + "x" * 120 + "  ",
        referee="  " + "y" * 120 + "  ",
        second_referee="  " + "z" * 120 + "  ",
        youngest_age=0,
        halves=2,
        half_minutes=30,
        extra_time_minutes=5,
        shot_clock_seconds=25,
        wind_knots=20,
        balls_used=12,
        bibs_used=32,
        shoes_used=32,
    )
    assert booking["coach"] == "x" * 120
    assert booking["referee"] == "y" * 120
    assert booking["second_referee"] == "z" * 120
    assert booking["youngest_age"] == 0
    booking = korfball.book_court(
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
        halves=1,
        half_minutes=15,
        korfs_used=1,
        balls_used=1,
    )
    assert booking["youngest_age"] == 120
