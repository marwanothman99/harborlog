"""Boundary tests for lacrosse, field hockey, rugby and softball."""

import sqlite3

import pytest

from harborlog import field_hockey, lacrosse, rugby, softball
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def test_lacrosse_max_field_name_and_age_boundaries(
    seeded: sqlite3.Connection,
) -> None:
    field = lacrosse.create_field(
        seeded,
        ACTOR,
        code="LX1",
        name="Harbour lacrosse field",
        kind="outdoor",
        surface="turf",
        capacity=30,
        length_cm=11000,
        width_cm=6000,
        spectator_seats=1000,
        floodlit=True,
        scoreboard=True,
        shot_clock=True,
        balls_available=24,
        stick_sets=30,
        helmet_sets=30,
        glove_pairs=30,
        goalie_sets=2,
        hourly_cents=4000,
        deposit_cents=6000,
        ball_cents=150,
        stick_cents=500,
        helmet_cents=700,
        glove_cents=300,
        goalie_cents=900,
    )
    assert field["capacity"] == 30
    for field_name, code in (
        ("coach", "invalid_lacrosse_coach"),
        ("referee", "invalid_lacrosse_referee"),
    ):
        for name in (123, "x" * 121):
            with pytest.raises(MoorwiseError) as caught:
                lacrosse.book_field(
                    seeded,
                    ACTOR,
                    field_id=1,
                    customer_id=1,
                    starts_at="2027-03-01T09:00",
                    ends_at="2027-03-01T10:00",
                    players=20,
                    **{field_name: name},  # type: ignore[arg-type]
                )
            assert caught.value.code == code
    assert lacrosse.list_bookings(seeded) == []
    # Exactly 120 characters after trimming is allowed and stored
    # trimmed; zero youngest age means undeclared. A tournament at
    # the wind limit needs exactly four quarters plus breaks.
    booking = lacrosse.book_field(
        seeded,
        ACTOR,
        field_id=1,
        customer_id=1,
        starts_at="2027-03-01T09:00",
        ends_at="2027-03-01T10:20",
        players=20,
        purpose="tournament",
        level="advanced",
        coach="  " + "x" * 120 + "  ",
        referee="  " + "y" * 120 + "  ",
        youngest_age=0,
        periods=4,
        period_minutes=15,
        wind_knots=25,
        balls_used=24,
        sticks_used=20,
        helmets_used=20,
        gloves_used=20,
        goalie_sets_used=2,
    )
    assert booking["coach"] == "x" * 120
    assert booking["referee"] == "y" * 120
    assert booking["youngest_age"] == 0
    booking = lacrosse.book_field(
        seeded,
        ACTOR,
        field_id=1,
        customer_id=1,
        starts_at="2027-03-01T10:20",
        ends_at="2027-03-01T11:20",
        players=12,
        format="sixes",
        purpose="practice",
        division="mixed",
        contact="limited",
        youngest_age=120,
        balls_used=1,
        sticks_used=12,
    )
    assert booking["youngest_age"] == 120


def test_field_hockey_max_pitch_name_and_age_boundaries(
    seeded: sqlite3.Connection,
) -> None:
    pitch = field_hockey.create_pitch(
        seeded,
        ACTOR,
        code="FH1",
        name="Harbour field hockey pitch",
        kind="outdoor",
        pitch_size="full",
        surface="water-based",
        capacity=40,
        length_cm=9200,
        width_cm=5600,
        spectator_seats=1000,
        floodlit=True,
        scoreboard=True,
        video_umpire=True,
        watering_system=True,
        dugouts=4,
        balls_available=36,
        stick_sets=40,
        shin_guard_sets=40,
        bib_sets=40,
        keeper_kits=4,
        hourly_cents=4000,
        deposit_cents=8000,
        ball_cents=250,
        stick_cents=500,
        shin_guard_cents=200,
        bib_cents=150,
        keeper_kit_cents=1000,
    )
    assert pitch["capacity"] == 40
    for field_name, code in (
        ("coach", "invalid_field_hockey_coach"),
        ("umpire", "invalid_field_hockey_umpire"),
        ("second_umpire", "invalid_field_hockey_second_umpire"),
    ):
        for name in (123, "x" * 121):
            with pytest.raises(MoorwiseError) as caught:
                field_hockey.book_pitch(
                    seeded,
                    ACTOR,
                    pitch_id=1,
                    customer_id=1,
                    starts_at="2027-03-01T09:00",
                    ends_at="2027-03-01T10:00",
                    players=22,
                    **{field_name: name},  # type: ignore[arg-type]
                )
            assert caught.value.code == code
    assert field_hockey.list_bookings(seeded) == []
    # A tournament with the longest extra time needs exactly the
    # game clock plus extra time and tournament breaks.
    booking = field_hockey.book_pitch(
        seeded,
        ACTOR,
        pitch_id=1,
        customer_id=1,
        starts_at="2027-03-01T09:00",
        ends_at="2027-03-01T10:35",
        players=40,
        purpose="tournament",
        level="advanced",
        coach="  " + "x" * 120 + "  ",
        umpire="  " + "y" * 120 + "  ",
        second_umpire="  " + "z" * 120 + "  ",
        youngest_age=0,
        quarters=4,
        quarter_minutes=15,
        extra_time_minutes=10,
        pitch_watered=True,
        wind_knots=25,
        balls_used=18,
        sticks_used=40,
        shin_guards_used=40,
        bibs_used=40,
        keeper_kits_used=2,
    )
    assert booking["coach"] == "x" * 120
    assert booking["umpire"] == "y" * 120
    assert booking["second_umpire"] == "z" * 120
    assert booking["youngest_age"] == 0
    booking = field_hockey.book_pitch(
        seeded,
        ACTOR,
        pitch_id=1,
        customer_id=1,
        starts_at="2027-03-01T10:35",
        ends_at="2027-03-01T11:35",
        players=2,
        format="goalkeeper-practice",
        purpose="practice",
        youngest_age=120,
        goals_used=1,
        balls_used=1,
        keeper_kits_used=2,
    )
    assert booking["youngest_age"] == 120


def test_rugby_max_pitch_name_and_age_boundaries(
    seeded: sqlite3.Connection,
) -> None:
    pitch = rugby.create_pitch(
        seeded,
        ACTOR,
        code="RG1",
        name="Harbour rugby pitch",
        kind="union",
        surface="grass",
        capacity=46,
        length_cm=10000,
        width_cm=7000,
        posts=2,
        changing_rooms=8,
        spectator_seats=2000,
        floodlit=True,
        scoreboard=True,
        padded_posts=True,
        balls_available=24,
        bib_sets=46,
        headguards=46,
        mouthguards=46,
        boot_pairs=46,
        hourly_cents=6000,
        deposit_cents=10000,
        ball_cents=300,
        bib_cents=150,
        headguard_cents=500,
        mouthguard_cents=200,
        boot_cents=800,
    )
    assert pitch["capacity"] == 46
    for field_name, code in (
        ("coach", "invalid_rugby_coach"),
        ("referee", "invalid_rugby_referee"),
        ("touch_judge", "invalid_rugby_touch_judge"),
    ):
        for name in (123, "x" * 121):
            with pytest.raises(MoorwiseError) as caught:
                rugby.book_pitch(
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
    assert rugby.list_bookings(seeded) == []
    # A tournament at the wind limit needs exactly two halves plus
    # tournament breaks, using the full party's equipment.
    booking = rugby.book_pitch(
        seeded,
        ACTOR,
        pitch_id=1,
        customer_id=1,
        starts_at="2027-03-01T09:00",
        ends_at="2027-03-01T10:45",
        players=46,
        purpose="tournament",
        level="advanced",
        coach="  " + "x" * 120 + "  ",
        referee="  " + "y" * 120 + "  ",
        touch_judge="  " + "z" * 120 + "  ",
        youngest_age=0,
        halves=2,
        half_minutes=40,
        wind_knots=30,
        balls_used=12,
        bibs_used=46,
        headguards_used=46,
        mouthguards_used=46,
        boots_used=46,
    )
    assert booking["coach"] == "x" * 120
    assert booking["referee"] == "y" * 120
    assert booking["touch_judge"] == "z" * 120
    assert booking["youngest_age"] == 0
    booking = rugby.book_pitch(
        seeded,
        ACTOR,
        pitch_id=1,
        customer_id=1,
        starts_at="2027-03-01T10:45",
        ends_at="2027-03-01T11:45",
        players=10,
        format="touch",
        purpose="practice",
        youngest_age=120,
        halves=2,
        half_minutes=20,
        scrums="none",
        lineouts_used=False,
        posts_used=0,
        balls_used=1,
    )
    assert booking["youngest_age"] == 120


def test_softball_max_diamond_name_and_age_boundaries(
    seeded: sqlite3.Connection,
) -> None:
    diamond = softball.create_diamond(
        seeded,
        ACTOR,
        code="SB1",
        name="Harbour softball diamond",
        kind="slow-pitch",
        capacity=36,
        base_distance_m=22,
        fence_distance_m=90,
        surface="grass",
        spectator_seats=1000,
        floodlit=True,
        scoreboard=True,
        backstop=True,
        dugouts=2,
        bat_sets=36,
        glove_pairs=36,
        helmet_sets=36,
        balls_available=36,
        hourly_cents=3000,
        deposit_cents=5000,
        bat_cents=400,
        glove_cents=300,
        helmet_cents=250,
        ball_cents=150,
    )
    assert diamond["capacity"] == 36
    for field_name, code in (
        ("coach", "invalid_softball_coach"),
        ("umpire", "invalid_softball_umpire"),
        ("scorekeeper", "invalid_softball_scorekeeper"),
    ):
        for name in (123, "x" * 121):
            with pytest.raises(MoorwiseError) as caught:
                softball.book_diamond(
                    seeded,
                    ACTOR,
                    diamond_id=1,
                    customer_id=1,
                    starts_at="2027-03-01T09:00",
                    ends_at="2027-03-01T10:00",
                    players=20,
                    **{field_name: name},  # type: ignore[arg-type]
                )
            assert caught.value.code == code
    assert softball.list_bookings(seeded) == []
    # A seven-inning tournament at the wind limit needs exactly
    # the innings plus tournament breaks.
    booking = softball.book_diamond(
        seeded,
        ACTOR,
        diamond_id=1,
        customer_id=1,
        starts_at="2027-03-01T09:00",
        ends_at="2027-03-01T11:10",
        players=36,
        purpose="tournament",
        level="advanced",
        coach="  " + "x" * 120 + "  ",
        umpire="  " + "y" * 120 + "  ",
        scorekeeper="  " + "z" * 120 + "  ",
        innings=7,
        youngest_age=0,
        wind_knots=25,
        bats_used=36,
        gloves_used=36,
        helmets_used=36,
        balls_used=36,
    )
    assert booking["coach"] == "x" * 120
    assert booking["umpire"] == "y" * 120
    assert booking["scorekeeper"] == "z" * 120
    assert booking["youngest_age"] == 0
    booking = softball.book_diamond(
        seeded,
        ACTOR,
        diamond_id=1,
        customer_id=1,
        starts_at="2027-03-01T11:10",
        ends_at="2027-03-01T12:10",
        players=2,
        format="batting-practice",
        purpose="practice",
        innings=5,
        youngest_age=120,
        balls_used=1,
    )
    assert booking["youngest_age"] == 120
