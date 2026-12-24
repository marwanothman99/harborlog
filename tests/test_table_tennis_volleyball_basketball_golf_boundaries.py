"""Boundary tests for table tennis, volleyball, basketball and golf."""

import sqlite3

import pytest

from harborlog import basketball, golf, table_tennis, volleyball
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def test_table_tennis_max_hall_name_and_age_boundaries(
    seeded: sqlite3.Connection,
) -> None:
    hall = table_tennis.create_hall(
        seeded,
        ACTOR,
        code="TT1",
        name="Harbour table tennis hall",
        kind="indoor",
        floor="sprung-wood",
        tables=12,
        spectator_seats=300,
        air_conditioned=True,
        bat_sets=48,
        shoe_pairs=48,
        balls_available=72,
        robots=12,
        hourly_cents=3000,
        deposit_cents=4000,
        bat_cents=400,
        ball_cents=120,
        shoe_cents=300,
        robot_cents=900,
    )
    assert hall["capacity"] == 48
    for field, code in (
        ("coach", "invalid_table_tennis_coach"),
        ("umpire", "invalid_table_tennis_umpire"),
    ):
        for name in (123, "x" * 121):
            with pytest.raises(MoorwiseError) as caught:
                table_tennis.book_hall(
                    seeded,
                    ACTOR,
                    hall_id=1,
                    customer_id=1,
                    starts_at="2027-03-01T09:00",
                    ends_at="2027-03-01T10:00",
                    players=2,
                    **{field: name},  # type: ignore[arg-type]
                )
            assert caught.value.code == code
    assert table_tennis.list_bookings(seeded) == []
    # Exactly 120 characters after trimming is allowed and stored
    # trimmed; zero youngest age means undeclared, not under-age.
    # A best-of-seven tournament on every table needs exactly
    # the 90-minute minimum window.
    booking = table_tennis.book_hall(
        seeded,
        ACTOR,
        hall_id=1,
        customer_id=1,
        starts_at="2027-03-01T09:00",
        ends_at="2027-03-01T10:30",
        players=48,
        tables_used=12,
        format="doubles",
        purpose="tournament",
        best_of=7,
        level="advanced",
        coach="  " + "x" * 120 + "  ",
        umpire="  " + "y" * 120 + "  ",
        youngest_age=0,
        bats_used=48,
        balls_used=72,
        shoes_used=48,
    )
    assert booking["coach"] == "x" * 120
    assert booking["umpire"] == "y" * 120
    assert booking["youngest_age"] == 0
    booking = table_tennis.book_hall(
        seeded,
        ACTOR,
        hall_id=1,
        customer_id=1,
        starts_at="2027-03-01T10:30",
        ends_at="2027-03-01T11:30",
        players=2,
        purpose="practice",
        youngest_age=120,
        balls_used=1,
        robots_used=1,
    )
    assert booking["youngest_age"] == 120


def test_volleyball_max_court_coach_and_age_boundaries(
    seeded: sqlite3.Connection,
) -> None:
    court = volleyball.create_court(
        seeded,
        ACTOR,
        code="VB1",
        name="Harbour volleyball court",
        kind="indoor",
        surface="sprung-wood",
        net_height_cm=243,
        ceiling_cm=1500,
        spectator_seats=500,
        balls_available=12,
        knee_pads=12,
        shoe_pairs=12,
        hourly_cents=3000,
        deposit_cents=4000,
        ball_cents=250,
        knee_pad_cents=200,
        shoe_cents=300,
    )
    assert court["ceiling_cm"] == 1500
    for coach in (123, "x" * 121):
        with pytest.raises(MoorwiseError) as caught:
            volleyball.book_court(
                seeded,
                ACTOR,
                court_id=1,
                customer_id=1,
                starts_at="2027-03-01T09:00",
                ends_at="2027-03-01T10:00",
                players=12,
                coach=coach,  # type: ignore[arg-type]
            )
        assert caught.value.code == "invalid_volleyball_coach"
    assert volleyball.list_bookings(seeded) == []
    # A best-of-five sixes tournament needs exactly the
    # 90-minute minimum window and uses the full inventory.
    booking = volleyball.book_court(
        seeded,
        ACTOR,
        court_id=1,
        customer_id=1,
        starts_at="2027-03-01T09:00",
        ends_at="2027-03-01T10:30",
        players=12,
        format="sixes",
        purpose="tournament",
        scoring="rally-25",
        best_of=5,
        division="men",
        coach="  " + "x" * 120 + "  ",
        youngest_age=0,
        balls_used=12,
        knee_pads_used=12,
        shoes_used=12,
    )
    assert booking["coach"] == "x" * 120
    assert booking["youngest_age"] == 0
    booking = volleyball.book_court(
        seeded,
        ACTOR,
        court_id=1,
        customer_id=1,
        starts_at="2027-03-01T10:30",
        ends_at="2027-03-01T11:30",
        players=12,
        youngest_age=120,
    )
    assert booking["youngest_age"] == 120


def test_basketball_max_court_name_and_age_boundaries(
    seeded: sqlite3.Connection,
) -> None:
    court = basketball.create_court(
        seeded,
        ACTOR,
        code="BB1",
        name="Harbour basketball court",
        kind="indoor",
        court_size="full",
        surface="maple",
        capacity=30,
        length_cm=3000,
        ceiling_cm=1500,
        hoops=2,
        spectator_seats=500,
        scoreboard=True,
        shot_clock=True,
        balls_available=24,
        bib_sets=30,
        shoe_pairs=30,
        hourly_cents=3000,
        deposit_cents=5000,
        ball_cents=250,
        bib_cents=150,
        shoe_cents=300,
    )
    assert court["capacity"] == 30
    for field, code in (
        ("coach", "invalid_basketball_coach"),
        ("referee", "invalid_basketball_referee"),
    ):
        for name in (123, "x" * 121):
            with pytest.raises(MoorwiseError) as caught:
                basketball.book_court(
                    seeded,
                    ACTOR,
                    court_id=1,
                    customer_id=1,
                    starts_at="2027-03-01T09:00",
                    ends_at="2027-03-01T10:00",
                    players=10,
                    **{field: name},  # type: ignore[arg-type]
                )
            assert caught.value.code == code
    assert basketball.list_bookings(seeded) == []
    # A full-capacity tournament at the longest period length
    # uses every bib and shoe pair and the most balls allowed.
    booking = basketball.book_court(
        seeded,
        ACTOR,
        court_id=1,
        customer_id=1,
        starts_at="2027-03-01T09:00",
        ends_at="2027-03-01T10:30",
        players=30,
        format="5v5",
        purpose="tournament",
        level="advanced",
        coach="  " + "x" * 120 + "  ",
        referee="  " + "y" * 120 + "  ",
        youngest_age=0,
        periods=4,
        period_minutes=12,
        balls_used=12,
        bibs_used=30,
        shoes_used=30,
    )
    assert booking["coach"] == "x" * 120
    assert booking["referee"] == "y" * 120
    assert booking["youngest_age"] == 0
    booking = basketball.book_court(
        seeded,
        ACTOR,
        court_id=1,
        customer_id=1,
        starts_at="2027-03-01T10:30",
        ends_at="2027-03-01T11:30",
        players=10,
        youngest_age=120,
    )
    assert booking["youngest_age"] == 120


def test_golf_max_bay_coach_and_age_boundaries(
    seeded: sqlite3.Connection,
) -> None:
    bay = golf.create_bay(
        seeded,
        ACTOR,
        code="GF1",
        name="Harbour golf simulator bay",
        kind="tour",
        capacity=6,
        screen_width_cm=700,
        launch_monitors=2,
        spectator_seats=40,
        auto_tee=True,
        putting_green=True,
        left_handed_sets=6,
        right_handed_sets=6,
        shoe_pairs=6,
        ball_packs_available=48,
        hourly_cents=4000,
        deposit_cents=6000,
        club_cents=900,
        shoe_cents=350,
        ball_pack_cents=500,
    )
    assert bay["screen_width_cm"] == 700
    for coach in (123, "x" * 121):
        with pytest.raises(MoorwiseError) as caught:
            golf.book_bay(
                seeded,
                ACTOR,
                bay_id=1,
                customer_id=1,
                starts_at="2027-03-01T09:00",
                ends_at="2027-03-01T10:00",
                golfers=4,
                coach=coach,  # type: ignore[arg-type]
            )
        assert caught.value.code == "invalid_golf_coach"
    assert golf.list_bookings(seeded) == []
    # Eighteen holes at the steepest slope need exactly the
    # 90-minute minimum window; the full ball-pack stock goes.
    booking = golf.book_bay(
        seeded,
        ACTOR,
        bay_id=1,
        customer_id=1,
        starts_at="2027-03-01T09:00",
        ends_at="2027-03-01T10:30",
        golfers=6,
        format="scramble",
        purpose="competition",
        coach="  " + "x" * 120 + "  ",
        holes=18,
        tee="championship",
        slope_rating=155,
        youngest_age=0,
        left_handed_golfers=3,
        left_club_sets_used=3,
        right_club_sets_used=3,
        shoes_used=6,
        ball_packs_used=48,
        auto_tee_used=True,
        putting_green_used=True,
    )
    assert booking["coach"] == "x" * 120
    assert booking["youngest_age"] == 0
    booking = golf.book_bay(
        seeded,
        ACTOR,
        bay_id=1,
        customer_id=1,
        starts_at="2027-03-01T10:30",
        ends_at="2027-03-01T11:15",
        golfers=2,
        format="match-play",
        holes=9,
        slope_rating=55,
        youngest_age=120,
    )
    assert booking["youngest_age"] == 120
