"""Boundary tests for synchronized skating, ice dance, short track and figure skating."""

import sqlite3

import pytest

from harborlog import figure_skating, ice_dance, short_track, synchronized_skating
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def test_synchronized_skating_max_rink_name_and_age_boundaries(
    seeded: sqlite3.Connection,
) -> None:
    rink = synchronized_skating.create_rink(
        seeded,
        ACTOR,
        code="SY1",
        name="Harbour synchronized skating rink",
        kind="outdoor",
        rink_size="championship",
        surface="natural-ice",
        capacity=32,
        length_cm=6100,
        width_cm=3000,
        spectator_seats=3000,
        changing_rooms=8,
        floodlit=True,
        scoreboard=True,
        music_system=True,
        judges_stand=True,
        boards=True,
        resurfacer=True,
        skate_pairs=32,
        costume_sets=32,
        glove_sets=32,
        hourly_cents=5000,
        deposit_cents=10000,
        skate_cents=600,
        costume_cents=900,
        glove_cents=200,
    )
    assert rink["capacity"] == 32
    for field_name, code in (
        ("coach", "invalid_synchronized_skating_coach"),
        ("referee", "invalid_synchronized_skating_referee"),
        (
            "technical_controller",
            "invalid_synchronized_skating_technical_controller",
        ),
        ("music_operator", "invalid_synchronized_skating_music_operator"),
    ):
        for name in (123, "x" * 121):
            with pytest.raises(MoorwiseError) as caught:
                synchronized_skating.book_rink(
                    seeded,
                    ACTOR,
                    rink_id=1,
                    customer_id=1,
                    starts_at="2027-03-01T09:00",
                    ends_at="2027-03-01T10:00",
                    skaters=12,
                    **{field_name: name},  # type: ignore[arg-type]
                )
            assert caught.value.code == code
    assert synchronized_skating.list_bookings(seeded) == []
    # Exactly 120 characters after trimming is allowed and stored
    # trimmed; zero youngest age means undeclared. A championship
    # exhibition fielding the largest team the format allows,
    # with the most elements, lifts and program runs at the wind
    # limit, needs exactly the runs plus their resets and
    # championship breaks, with skates, a costume and gloves for
    # every skater.
    booking = synchronized_skating.book_rink(
        seeded,
        ACTOR,
        rink_id=1,
        customer_id=1,
        starts_at="2027-03-01T09:00",
        ends_at="2027-03-01T11:30",
        skaters=24,
        format="exhibition",
        purpose="championship",
        level="advanced",
        coach="  " + "x" * 120 + "  ",
        referee="  " + "y" * 120 + "  ",
        technical_controller="  " + "z" * 120 + "  ",
        music_operator="  " + "w" * 120 + "  ",
        youngest_age=0,
        elements=12,
        lifts=4,
        program_minutes=5,
        program_runs=12,
        music_declared=True,
        ice_resurfaced=True,
        wind_knots=15,
        skates_used=24,
        costumes_used=24,
        gloves_used=24,
    )
    assert booking["coach"] == "x" * 120
    assert booking["referee"] == "y" * 120
    assert booking["technical_controller"] == "z" * 120
    assert booking["music_operator"] == "w" * 120
    assert booking["youngest_age"] == 0
    booking = synchronized_skating.book_rink(
        seeded,
        ACTOR,
        rink_id=1,
        customer_id=1,
        starts_at="2027-03-01T11:30",
        ends_at="2027-03-01T12:30",
        skaters=4,
        format="elements-practice",
        purpose="practice",
        youngest_age=120,
        elements=1,
        program_minutes=1,
        program_runs=1,
    )
    assert booking["youngest_age"] == 120


def test_ice_dance_max_rink_name_and_age_boundaries(
    seeded: sqlite3.Connection,
) -> None:
    rink = ice_dance.create_rink(
        seeded,
        ACTOR,
        code="ID1",
        name="Harbour ice dance rink",
        kind="outdoor",
        rink_size="championship",
        surface="natural-ice",
        capacity=24,
        length_cm=6100,
        width_cm=3000,
        spectator_seats=3000,
        changing_rooms=8,
        floodlit=True,
        scoreboard=True,
        sound_system=True,
        judges_stand=True,
        kiss_and_cry=True,
        boards=True,
        resurfacer=True,
        skate_pairs=24,
        costume_sets=24,
        glove_sets=24,
        helmet_sets=24,
        hourly_cents=5000,
        deposit_cents=10000,
        skate_cents=700,
        costume_cents=900,
        glove_cents=200,
        helmet_cents=300,
    )
    assert rink["capacity"] == 24
    for field_name, code in (
        ("coach", "invalid_ice_dance_coach"),
        ("referee", "invalid_ice_dance_referee"),
        ("technical_controller", "invalid_ice_dance_technical_controller"),
        ("technical_specialist", "invalid_ice_dance_technical_specialist"),
    ):
        for name in (123, "x" * 121):
            with pytest.raises(MoorwiseError) as caught:
                ice_dance.book_rink(
                    seeded,
                    ACTOR,
                    rink_id=1,
                    customer_id=1,
                    starts_at="2027-03-01T09:00",
                    ends_at="2027-03-01T10:00",
                    dancers=2,
                    **{field_name: name},  # type: ignore[arg-type]
                )
            assert caught.value.code == code
    assert ice_dance.list_bookings(seeded) == []
    # A championship filling the rink with couples, skating the
    # most performances with the most lifts at the wind limit,
    # needs exactly the programs plus their changeovers and
    # championship breaks, with skates, a costume, gloves and a
    # helmet for every dancer.
    booking = ice_dance.book_rink(
        seeded,
        ACTOR,
        rink_id=1,
        customer_id=1,
        starts_at="2027-03-01T09:00",
        ends_at="2027-03-01T11:54",
        dancers=24,
        purpose="championship",
        level="advanced",
        coach="  " + "x" * 120 + "  ",
        referee="  " + "y" * 120 + "  ",
        technical_controller="  " + "z" * 120 + "  ",
        technical_specialist="  " + "w" * 120 + "  ",
        youngest_age=0,
        program_minutes=4,
        performances=24,
        lifts=3,
        music_declared=True,
        ice_resurfaced=True,
        wind_knots=15,
        skates_used=24,
        costumes_used=24,
        gloves_used=24,
        helmets_used=24,
    )
    assert booking["coach"] == "x" * 120
    assert booking["referee"] == "y" * 120
    assert booking["technical_controller"] == "z" * 120
    assert booking["technical_specialist"] == "w" * 120
    assert booking["youngest_age"] == 0
    booking = ice_dance.book_rink(
        seeded,
        ACTOR,
        rink_id=1,
        customer_id=1,
        starts_at="2027-03-01T11:54",
        ends_at="2027-03-01T12:54",
        dancers=1,
        format="technique-practice",
        purpose="practice",
        youngest_age=120,
        program_minutes=2,
        performances=1,
    )
    assert booking["youngest_age"] == 120


def test_short_track_max_rink_name_and_age_boundaries(
    seeded: sqlite3.Connection,
) -> None:
    rink = short_track.create_rink(
        seeded,
        ACTOR,
        code="ST1",
        name="Harbour short track rink",
        kind="outdoor",
        rink_size="championship",
        surface="natural-ice",
        capacity=36,
        length_cm=6100,
        width_cm=3000,
        track_m=111,
        spectator_seats=3000,
        changing_rooms=8,
        floodlit=True,
        scoreboard=True,
        timing_system=True,
        photo_finish=True,
        safety_mats=True,
        resurfacer=True,
        skate_pairs=36,
        helmet_sets=36,
        glove_sets=36,
        suit_sets=36,
        neck_guard_sets=36,
        timing_chips=72,
        hourly_cents=5000,
        deposit_cents=10000,
        skate_cents=600,
        helmet_cents=350,
        glove_cents=150,
        suit_cents=800,
        neck_guard_cents=100,
        chip_cents=120,
    )
    assert rink["capacity"] == 36
    for field_name, code in (
        ("coach", "invalid_short_track_coach"),
        ("referee", "invalid_short_track_referee"),
        ("starter", "invalid_short_track_starter"),
        ("timekeeper", "invalid_short_track_timekeeper"),
    ):
        for name in (123, "x" * 121):
            with pytest.raises(MoorwiseError) as caught:
                short_track.book_rink(
                    seeded,
                    ACTOR,
                    rink_id=1,
                    customer_id=1,
                    starts_at="2027-03-01T09:00",
                    ends_at="2027-03-01T10:00",
                    skaters=4,
                    **{field_name: name},  # type: ignore[arg-type]
                )
            assert caught.value.code == code
    assert short_track.list_bookings(seeded) == []
    # A championship filling the rink over the longest individual
    # distance in the most heats at the wind limit needs exactly
    # the racing clock plus championship breaks, with skates, a
    # helmet, gloves, a suit, a neck guard and a timing chip for
    # every skater.
    booking = short_track.book_rink(
        seeded,
        ACTOR,
        rink_id=1,
        customer_id=1,
        starts_at="2027-03-01T09:00",
        ends_at="2027-03-01T12:42",
        skaters=36,
        purpose="championship",
        level="advanced",
        coach="  " + "x" * 120 + "  ",
        referee="  " + "y" * 120 + "  ",
        starter="  " + "z" * 120 + "  ",
        timekeeper="  " + "w" * 120 + "  ",
        youngest_age=0,
        distance_m=3000,
        heats=24,
        ice_resurfaced=True,
        wind_knots=20,
        skates_used=36,
        helmets_used=36,
        gloves_used=36,
        suits_used=36,
        neck_guards_used=36,
        chips_used=36,
    )
    assert booking["coach"] == "x" * 120
    assert booking["referee"] == "y" * 120
    assert booking["starter"] == "z" * 120
    assert booking["timekeeper"] == "w" * 120
    assert booking["youngest_age"] == 0
    booking = short_track.book_rink(
        seeded,
        ACTOR,
        rink_id=1,
        customer_id=1,
        starts_at="2027-03-01T12:42",
        ends_at="2027-03-01T13:42",
        skaters=1,
        format="technique-practice",
        purpose="practice",
        youngest_age=120,
        distance_m=500,
        heats=1,
        skates_used=1,
        helmets_used=1,
        gloves_used=1,
        suits_used=1,
        neck_guards_used=1,
        chips_used=1,
    )
    assert booking["youngest_age"] == 120


def test_figure_skating_max_rink_name_and_age_boundaries(
    seeded: sqlite3.Connection,
) -> None:
    rink = figure_skating.create_rink(
        seeded,
        ACTOR,
        code="FS1",
        name="Harbour figure skating rink",
        kind="outdoor",
        rink_size="championship",
        surface="natural-ice",
        capacity=40,
        length_cm=6100,
        width_cm=3000,
        spectator_seats=5000,
        changing_rooms=8,
        floodlit=True,
        boards=True,
        scoreboard=True,
        music_system=True,
        judging_stand=True,
        resurfacer=True,
        skate_pairs=40,
        helmet_sets=40,
        glove_sets=40,
        costume_sets=40,
        hourly_cents=5000,
        deposit_cents=10000,
        skate_cents=700,
        helmet_cents=300,
        glove_cents=200,
        costume_cents=900,
    )
    assert rink["capacity"] == 40
    for field_name, code in (
        ("coach", "invalid_figure_skating_coach"),
        ("referee", "invalid_figure_skating_referee"),
        ("judge", "invalid_figure_skating_judge"),
        ("technical_specialist", "invalid_figure_skating_technical_specialist"),
    ):
        for name in (123, "x" * 121):
            with pytest.raises(MoorwiseError) as caught:
                figure_skating.book_rink(
                    seeded,
                    ACTOR,
                    rink_id=1,
                    customer_id=1,
                    starts_at="2027-03-01T09:00",
                    ends_at="2027-03-01T10:00",
                    skaters=1,
                    **{field_name: name},  # type: ignore[arg-type]
                )
            assert caught.value.code == code
    assert figure_skating.list_bookings(seeded) == []
    # A championship fielding the largest singles entry the
    # format allows, skating the most routines at the wind
    # limit, needs exactly the routines plus championship
    # breaks, with skates, a helmet, gloves and a costume for
    # every skater.
    booking = figure_skating.book_rink(
        seeded,
        ACTOR,
        rink_id=1,
        customer_id=1,
        starts_at="2027-03-01T09:00",
        ends_at="2027-03-01T11:06",
        skaters=24,
        purpose="championship",
        level="advanced",
        coach="  " + "x" * 120 + "  ",
        referee="  " + "y" * 120 + "  ",
        judge="  " + "z" * 120 + "  ",
        technical_specialist="  " + "w" * 120 + "  ",
        youngest_age=0,
        routines=24,
        program_minutes=4,
        ice_resurfaced=True,
        music_cleared=True,
        wind_knots=15,
        skates_used=24,
        helmets_used=24,
        gloves_used=24,
        costumes_used=24,
    )
    assert booking["coach"] == "x" * 120
    assert booking["referee"] == "y" * 120
    assert booking["judge"] == "z" * 120
    assert booking["technical_specialist"] == "w" * 120
    assert booking["youngest_age"] == 0
    booking = figure_skating.book_rink(
        seeded,
        ACTOR,
        rink_id=1,
        customer_id=1,
        starts_at="2027-03-01T11:06",
        ends_at="2027-03-01T12:06",
        skaters=1,
        purpose="practice",
        youngest_age=120,
        segment="exhibition",
        routines=1,
        program_minutes=2,
    )
    assert booking["youngest_age"] == 120
