"""Boundary tests for futsal, handball, dodgeball and pickleball."""

import sqlite3

import pytest

from harborlog import dodgeball, futsal, handball, pickleball
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def test_futsal_max_court_name_and_age_boundaries(
    seeded: sqlite3.Connection,
) -> None:
    court = futsal.create_court(
        seeded,
        ACTOR,
        code="FS1",
        name="Harbour futsal court",
        kind="indoor",
        court_size="international",
        surface="wood",
        capacity=24,
        length_cm=4200,
        width_cm=2500,
        ceiling_cm=1500,
        goals=2,
        spectator_seats=500,
        scoreboard=True,
        foul_board=True,
        balls_available=24,
        bib_sets=24,
        shoe_pairs=24,
        glove_pairs=8,
        hourly_cents=3500,
        deposit_cents=6000,
        ball_cents=250,
        bib_cents=150,
        shoe_cents=300,
        glove_cents=400,
    )
    assert court["capacity"] == 24
    for field, code in (
        ("coach", "invalid_futsal_coach"),
        ("referee", "invalid_futsal_referee"),
        ("second_referee", "invalid_futsal_second_referee"),
    ):
        for name in (123, "x" * 121):
            with pytest.raises(MoorwiseError) as caught:
                futsal.book_court(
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
    assert futsal.list_bookings(seeded) == []
    # Exactly 120 characters after trimming is allowed and stored
    # trimmed; zero youngest age means undeclared, not under-age.
    # A tournament with the longest extra time needs exactly the
    # stopped clock plus tournament breaks: 40 + 10 + 25 minutes.
    booking = futsal.book_court(
        seeded,
        ACTOR,
        court_id=1,
        customer_id=1,
        starts_at="2027-03-01T09:00",
        ends_at="2027-03-01T10:15",
        players=24,
        purpose="tournament",
        level="advanced",
        coach="  " + "x" * 120 + "  ",
        referee="  " + "y" * 120 + "  ",
        second_referee="  " + "z" * 120 + "  ",
        youngest_age=0,
        halves=2,
        half_minutes=20,
        extra_time_minutes=10,
        balls_used=12,
        bibs_used=24,
        shoes_used=24,
        gloves_used=4,
    )
    assert booking["coach"] == "x" * 120
    assert booking["referee"] == "y" * 120
    assert booking["second_referee"] == "z" * 120
    assert booking["youngest_age"] == 0
    booking = futsal.book_court(
        seeded,
        ACTOR,
        court_id=1,
        customer_id=1,
        starts_at="2027-03-01T10:15",
        ends_at="2027-03-01T11:15",
        players=10,
        purpose="practice",
        youngest_age=120,
        foul_limit=0,
    )
    assert booking["youngest_age"] == 120


def test_handball_max_court_name_and_age_boundaries(
    seeded: sqlite3.Connection,
) -> None:
    court = handball.create_court(
        seeded,
        ACTOR,
        code="HB1",
        name="Harbour handball court",
        kind="indoor",
        court_size="full",
        surface="wood",
        capacity=30,
        length_cm=4200,
        ceiling_cm=1500,
        goals=2,
        spectator_seats=500,
        scoreboard=True,
        suspension_clock=True,
        resin_allowed=True,
        balls_available=24,
        bib_sets=30,
        shoe_pairs=30,
        glove_pairs=30,
        hourly_cents=3000,
        deposit_cents=5000,
        ball_cents=250,
        bib_cents=150,
        shoe_cents=300,
        glove_cents=400,
    )
    assert court["capacity"] == 30
    for field, code in (
        ("coach", "invalid_handball_coach"),
        ("referee", "invalid_handball_referee"),
        ("timekeeper", "invalid_handball_timekeeper"),
    ):
        for name in (123, "x" * 121):
            with pytest.raises(MoorwiseError) as caught:
                handball.book_court(
                    seeded,
                    ACTOR,
                    court_id=1,
                    customer_id=1,
                    starts_at="2027-03-01T09:00",
                    ends_at="2027-03-01T10:00",
                    players=14,
                    **{field: name},  # type: ignore[arg-type]
                )
            assert caught.value.code == code
    assert handball.list_bookings(seeded) == []
    # A full-capacity tournament at the longest period length
    # needs exactly the game clock plus tournament breaks:
    # 60 + 25 minutes, and uses the full bib and shoe stock.
    booking = handball.book_court(
        seeded,
        ACTOR,
        court_id=1,
        customer_id=1,
        starts_at="2027-03-01T09:00",
        ends_at="2027-03-01T10:25",
        players=30,
        purpose="tournament",
        level="advanced",
        coach="  " + "x" * 120 + "  ",
        referee="  " + "y" * 120 + "  ",
        timekeeper="  " + "z" * 120 + "  ",
        youngest_age=0,
        periods=2,
        period_minutes=30,
        defense="3-2-1",
        resin_used=True,
        balls_used=12,
        bibs_used=30,
        shoes_used=30,
        gloves_used=2,
    )
    assert booking["coach"] == "x" * 120
    assert booking["referee"] == "y" * 120
    assert booking["timekeeper"] == "z" * 120
    assert booking["youngest_age"] == 0
    booking = handball.book_court(
        seeded,
        ACTOR,
        court_id=1,
        customer_id=1,
        starts_at="2027-03-01T10:25",
        ends_at="2027-03-01T11:25",
        players=14,
        purpose="practice",
        youngest_age=120,
        defense="none",
    )
    assert booking["youngest_age"] == 120


def test_dodgeball_max_court_name_and_age_boundaries(
    seeded: sqlite3.Connection,
) -> None:
    court = dodgeball.create_court(
        seeded,
        ACTOR,
        code="DB1",
        name="Harbour dodgeball court",
        kind="indoor",
        surface="sprung-wood",
        ceiling_cm=1200,
        spectator_seats=300,
        balls_available=10,
        knee_pads=16,
        bib_sets=16,
        shoe_pairs=16,
        hourly_cents=3000,
        deposit_cents=4000,
        ball_cents=200,
        knee_pad_cents=150,
        bib_cents=100,
        shoe_cents=300,
    )
    assert court["capacity"] == 16
    for field, code in (
        ("coach", "invalid_dodgeball_coach"),
        ("referee", "invalid_dodgeball_referee"),
    ):
        for name in (123, "x" * 121):
            with pytest.raises(MoorwiseError) as caught:
                dodgeball.book_court(
                    seeded,
                    ACTOR,
                    court_id=1,
                    customer_id=1,
                    starts_at="2027-03-01T09:00",
                    ends_at="2027-03-01T10:00",
                    players=12,
                    **{field: name},  # type: ignore[arg-type]
                )
            assert caught.value.code == code
    assert dodgeball.list_bookings(seeded) == []
    # A best-of-seven tournament needs exactly the 60-minute
    # minimum window and puts the full ball stock in play.
    booking = dodgeball.book_court(
        seeded,
        ACTOR,
        court_id=1,
        customer_id=1,
        starts_at="2027-03-01T09:00",
        ends_at="2027-03-01T10:00",
        players=12,
        purpose="tournament",
        ball_type="rubber",
        best_of=7,
        level="advanced",
        coach="  " + "x" * 120 + "  ",
        referee="  " + "y" * 120 + "  ",
        youngest_age=0,
        balls_used=10,
        knee_pads_used=12,
        bibs_used=12,
        shoes_used=12,
    )
    assert booking["coach"] == "x" * 120
    assert booking["referee"] == "y" * 120
    assert booking["youngest_age"] == 0
    # Eights fills the court and uses every knee pad, bib and
    # shoe pair the court holds.
    booking = dodgeball.book_court(
        seeded,
        ACTOR,
        court_id=1,
        customer_id=1,
        starts_at="2027-03-01T10:00",
        ends_at="2027-03-01T11:00",
        players=16,
        format="eights",
        purpose="practice",
        ball_type="cloth",
        best_of=3,
        youngest_age=120,
        balls_used=5,
        knee_pads_used=16,
        bibs_used=16,
        shoes_used=16,
    )
    assert booking["youngest_age"] == 120


def test_pickleball_max_court_name_and_age_boundaries(
    seeded: sqlite3.Connection,
) -> None:
    court = pickleball.create_court(
        seeded,
        ACTOR,
        code="PB1",
        name="Harbour pickleball court",
        kind="indoor",
        surface="synthetic",
        ceiling_cm=1200,
        spectator_seats=200,
        net_type="permanent",
        paddle_sets=4,
        shoe_pairs=4,
        balls_available=24,
        hourly_cents=2000,
        deposit_cents=3000,
        paddle_cents=400,
        ball_cents=150,
        shoe_cents=300,
    )
    assert court["capacity"] == 4
    for field, code in (
        ("coach", "invalid_pickleball_coach"),
        ("referee", "invalid_pickleball_referee"),
    ):
        for name in (123, "x" * 121):
            with pytest.raises(MoorwiseError) as caught:
                pickleball.book_court(
                    seeded,
                    ACTOR,
                    court_id=1,
                    customer_id=1,
                    starts_at="2027-03-01T09:00",
                    ends_at="2027-03-01T10:00",
                    players=4,
                    **{field: name},  # type: ignore[arg-type]
                )
            assert caught.value.code == code
    assert pickleball.list_bookings(seeded) == []
    # A best-of-five tournament needs exactly the 90-minute
    # minimum window and uses the full ball stock.
    booking = pickleball.book_court(
        seeded,
        ACTOR,
        court_id=1,
        customer_id=1,
        starts_at="2027-03-01T09:00",
        ends_at="2027-03-01T10:30",
        players=4,
        format="mixed-doubles",
        purpose="tournament",
        scoring="rally-11",
        best_of=5,
        level="advanced",
        coach="  " + "x" * 120 + "  ",
        referee="  " + "y" * 120 + "  ",
        youngest_age=0,
        paddles_used=4,
        balls_used=24,
        shoes_used=4,
    )
    assert booking["coach"] == "x" * 120
    assert booking["referee"] == "y" * 120
    assert booking["youngest_age"] == 0
    booking = pickleball.book_court(
        seeded,
        ACTOR,
        court_id=1,
        customer_id=1,
        starts_at="2027-03-01T10:30",
        ends_at="2027-03-01T11:30",
        players=2,
        format="singles",
        purpose="practice",
        scoring="rally-21",
        best_of=1,
        youngest_age=120,
        paddles_used=2,
        balls_used=1,
        shoes_used=2,
    )
    assert booking["youngest_age"] == 120
