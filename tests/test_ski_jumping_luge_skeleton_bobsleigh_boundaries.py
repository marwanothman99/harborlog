"""Boundary tests for ski jumping, luge, skeleton and bobsleigh."""

import sqlite3

import pytest

from harborlog import bobsleigh, luge, skeleton, ski_jumping
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def test_ski_jumping_max_hill_name_and_age_boundaries(
    seeded: sqlite3.Connection,
) -> None:
    hill = ski_jumping.create_hill(
        seeded,
        ACTOR,
        code="SJ1",
        name="Harbour ski jumping hill",
        kind="snow",
        hill_size="flying",
        capacity=80,
        hill_size_m=240,
        k_point_m=200,
        inrun_length_m=140,
        outrun_length_m=130,
        spectator_seats=30000,
        changing_rooms=12,
        floodlit=True,
        judge_tower=True,
        wind_measurement=True,
        scoreboard=True,
        chairlift=True,
        snowmaking=True,
        inrun_refrigeration=True,
        ski_pairs=80,
        helmet_sets=80,
        suit_sets=80,
        glove_sets=80,
        boot_sets=80,
        hourly_cents=6000,
        deposit_cents=20000,
        ski_cents=900,
        helmet_cents=400,
        suit_cents=700,
        glove_cents=200,
        boot_cents=500,
    )
    assert hill["capacity"] == 80
    for field_name, code in (
        ("coach", "invalid_ski_jumping_coach"),
        ("referee", "invalid_ski_jumping_referee"),
        ("judge", "invalid_ski_jumping_judge"),
        ("technical_delegate", "invalid_ski_jumping_technical_delegate"),
    ):
        for name in (123, "x" * 121):
            with pytest.raises(MoorwiseError) as caught:
                ski_jumping.book_hill(
                    seeded,
                    ACTOR,
                    hill_id=1,
                    customer_id=1,
                    starts_at="2027-03-01T09:00",
                    ends_at="2027-03-01T10:00",
                    jumpers=2,
                    **{field_name: name},  # type: ignore[arg-type]
                )
            assert caught.value.code == code
    assert ski_jumping.list_bookings(seeded) == []
    # Exactly 120 characters after trimming is allowed and stored
    # trimmed; zero youngest age means undeclared. A championship
    # fielding the largest individual entry the format allows,
    # from the highest gate at the flying-hill wind limit, needs
    # exactly two rounds of jumps plus championship breaks, with
    # skis, a helmet, a suit, gloves and boots for every jumper.
    booking = ski_jumping.book_hill(
        seeded,
        ACTOR,
        hill_id=1,
        customer_id=1,
        starts_at="2027-03-01T09:00",
        ends_at="2027-03-01T13:30",
        jumpers=60,
        purpose="championship",
        level="advanced",
        coach="  " + "x" * 120 + "  ",
        referee="  " + "y" * 120 + "  ",
        judge="  " + "z" * 120 + "  ",
        technical_delegate="  " + "w" * 120 + "  ",
        youngest_age=0,
        rounds=2,
        gate_number=40,
        wind_compensation=True,
        inrun_prepared=True,
        wind_knots=12,
        skis_used=60,
        helmets_used=60,
        suits_used=60,
        gloves_used=60,
        boots_used=60,
    )
    assert booking["coach"] == "x" * 120
    assert booking["referee"] == "y" * 120
    assert booking["judge"] == "z" * 120
    assert booking["technical_delegate"] == "w" * 120
    assert booking["youngest_age"] == 0
    booking = ski_jumping.book_hill(
        seeded,
        ACTOR,
        hill_id=1,
        customer_id=1,
        starts_at="2027-03-01T13:30",
        ends_at="2027-03-01T14:30",
        jumpers=2,
        purpose="practice",
        youngest_age=120,
        rounds=1,
    )
    assert booking["youngest_age"] == 120


def test_luge_max_track_name_and_age_boundaries(
    seeded: sqlite3.Connection,
) -> None:
    track = luge.create_track(
        seeded,
        ACTOR,
        code="LU1",
        name="Harbour luge track",
        kind="refrigerated",
        track_size="championship",
        capacity=80,
        length_m=1400,
        curves=18,
        drop_m=140,
        start_ramps=3,
        spectator_seats=6000,
        changing_rooms=8,
        floodlit=True,
        start_handles=True,
        finish_outrun=True,
        timing_system=True,
        scoreboard=True,
        sleds=80,
        helmet_sets=80,
        glove_sets=80,
        suit_sets=80,
        boot_sets=80,
        hourly_cents=6000,
        deposit_cents=20000,
        sled_cents=1200,
        helmet_cents=400,
        glove_cents=250,
        suit_cents=700,
        boot_cents=300,
    )
    assert track["capacity"] == 80
    for field_name, code in (
        ("coach", "invalid_luge_coach"),
        ("referee", "invalid_luge_referee"),
        ("starter", "invalid_luge_starter"),
        ("technical_delegate", "invalid_luge_technical_delegate"),
    ):
        for name in (123, "x" * 121):
            with pytest.raises(MoorwiseError) as caught:
                luge.book_track(
                    seeded,
                    ACTOR,
                    track_id=1,
                    customer_id=1,
                    starts_at="2027-03-01T09:00",
                    ends_at="2027-03-01T10:00",
                    athletes=2,
                    **{field_name: name},  # type: ignore[arg-type]
                )
            assert caught.value.code == code
    assert luge.list_bookings(seeded) == []
    # A championship fielding the largest singles entry the
    # format allows, from the men's start at the wind limit,
    # needs exactly its two runs plus championship breaks, with
    # a sled, a helmet, gloves, a suit and booties for every
    # athlete.
    booking = luge.book_track(
        seeded,
        ACTOR,
        track_id=1,
        customer_id=1,
        starts_at="2027-03-01T09:00",
        ends_at="2027-03-01T09:50",
        athletes=40,
        purpose="championship",
        level="advanced",
        coach="  " + "x" * 120 + "  ",
        referee="  " + "y" * 120 + "  ",
        starter="  " + "z" * 120 + "  ",
        technical_delegate="  " + "w" * 120 + "  ",
        youngest_age=0,
        runs=2,
        start_position="mens",
        ice_prepared=True,
        wind_knots=15,
        sleds_used=40,
        helmets_used=40,
        gloves_used=40,
        suits_used=40,
        boots_used=40,
    )
    assert booking["coach"] == "x" * 120
    assert booking["referee"] == "y" * 120
    assert booking["starter"] == "z" * 120
    assert booking["technical_delegate"] == "w" * 120
    assert booking["youngest_age"] == 0
    booking = luge.book_track(
        seeded,
        ACTOR,
        track_id=1,
        customer_id=1,
        starts_at="2027-03-01T09:50",
        ends_at="2027-03-01T10:50",
        athletes=2,
        purpose="practice",
        youngest_age=120,
        runs=1,
    )
    assert booking["youngest_age"] == 120


def test_skeleton_max_track_name_and_age_boundaries(
    seeded: sqlite3.Connection,
) -> None:
    track = skeleton.create_track(
        seeded,
        ACTOR,
        code="SK1",
        name="Harbour skeleton track",
        kind="refrigerated",
        track_size="championship",
        capacity=64,
        length_m=1650,
        curves=21,
        drop_m=150,
        start_houses=3,
        spectator_seats=7000,
        changing_rooms=9,
        floodlit=True,
        start_grooves=True,
        braking_straight=True,
        timing_system=True,
        scoreboard=True,
        sleds=64,
        helmet_sets=64,
        glove_sets=64,
        suit_sets=64,
        shoe_sets=64,
        hourly_cents=6000,
        deposit_cents=20000,
        sled_cents=1100,
        helmet_cents=450,
        glove_cents=250,
        suit_cents=750,
        shoe_cents=350,
    )
    assert track["capacity"] == 64
    for field_name, code in (
        ("coach", "invalid_skeleton_coach"),
        ("referee", "invalid_skeleton_referee"),
        ("starter", "invalid_skeleton_starter"),
        ("jury_president", "invalid_skeleton_jury_president"),
    ):
        for name in (123, "x" * 121):
            with pytest.raises(MoorwiseError) as caught:
                skeleton.book_track(
                    seeded,
                    ACTOR,
                    track_id=1,
                    customer_id=1,
                    starts_at="2027-03-01T09:00",
                    ends_at="2027-03-01T10:00",
                    athletes=1,
                    **{field_name: name},  # type: ignore[arg-type]
                )
            assert caught.value.code == code
    assert skeleton.list_bookings(seeded) == []
    # A championship fielding the largest singles entry the
    # format allows, from the top start at the wind limit, needs
    # exactly its four runs plus championship breaks, with a
    # sled, a helmet, gloves, a suit and spike shoes for every
    # athlete.
    booking = skeleton.book_track(
        seeded,
        ACTOR,
        track_id=1,
        customer_id=1,
        starts_at="2027-03-01T09:00",
        ends_at="2027-03-01T10:14",
        athletes=32,
        purpose="championship",
        level="advanced",
        coach="  " + "x" * 120 + "  ",
        referee="  " + "y" * 120 + "  ",
        starter="  " + "z" * 120 + "  ",
        jury_president="  " + "w" * 120 + "  ",
        youngest_age=0,
        runs=4,
        start_position="top",
        ice_prepared=True,
        wind_knots=20,
        sleds_used=32,
        helmets_used=32,
        gloves_used=32,
        suits_used=32,
        shoes_used=32,
    )
    assert booking["coach"] == "x" * 120
    assert booking["referee"] == "y" * 120
    assert booking["starter"] == "z" * 120
    assert booking["jury_president"] == "w" * 120
    assert booking["youngest_age"] == 0
    booking = skeleton.book_track(
        seeded,
        ACTOR,
        track_id=1,
        customer_id=1,
        starts_at="2027-03-01T10:14",
        ends_at="2027-03-01T11:14",
        athletes=1,
        purpose="practice",
        youngest_age=120,
        runs=1,
    )
    assert booking["youngest_age"] == 120


def test_bobsleigh_max_track_name_and_age_boundaries(
    seeded: sqlite3.Connection,
) -> None:
    track = bobsleigh.create_track(
        seeded,
        ACTOR,
        code="BO1",
        name="Harbour bobsleigh track",
        kind="refrigerated",
        track_size="championship",
        capacity=96,
        length_m=1600,
        curves=20,
        drop_m=160,
        start_houses=3,
        spectator_seats=8000,
        changing_rooms=10,
        floodlit=True,
        braking_straight=True,
        timing_system=True,
        scoreboard=True,
        sleds=96,
        helmet_sets=96,
        glove_sets=96,
        suit_sets=96,
        spike_shoe_pairs=96,
        hourly_cents=7000,
        deposit_cents=30000,
        sled_cents=2500,
        helmet_cents=500,
        glove_cents=300,
        suit_cents=800,
        spike_shoe_cents=400,
    )
    assert track["capacity"] == 96
    for field_name, code in (
        ("coach", "invalid_bobsleigh_coach"),
        ("referee", "invalid_bobsleigh_referee"),
        ("starter", "invalid_bobsleigh_starter"),
        ("jury_president", "invalid_bobsleigh_jury_president"),
    ):
        for name in (123, "x" * 121):
            with pytest.raises(MoorwiseError) as caught:
                bobsleigh.book_track(
                    seeded,
                    ACTOR,
                    track_id=1,
                    customer_id=1,
                    starts_at="2027-03-01T09:00",
                    ends_at="2027-03-01T10:00",
                    athletes=4,
                    **{field_name: name},  # type: ignore[arg-type]
                )
            assert caught.value.code == code
    assert bobsleigh.list_bookings(seeded) == []
    # A championship fielding the largest four-man entry the
    # format allows, from the top start at the wind limit, needs
    # exactly its four runs plus championship breaks, racing a
    # sled per crew with a helmet, gloves, a suit and spike
    # shoes for every athlete.
    booking = bobsleigh.book_track(
        seeded,
        ACTOR,
        track_id=1,
        customer_id=1,
        starts_at="2027-03-01T09:00",
        ends_at="2027-03-01T10:18",
        athletes=32,
        purpose="championship",
        level="advanced",
        coach="  " + "x" * 120 + "  ",
        referee="  " + "y" * 120 + "  ",
        starter="  " + "z" * 120 + "  ",
        jury_president="  " + "w" * 120 + "  ",
        youngest_age=0,
        runs=4,
        start_position="top",
        ice_prepared=True,
        wind_knots=20,
        sleds_used=8,
        helmets_used=32,
        gloves_used=32,
        suits_used=32,
        spike_shoes_used=32,
    )
    assert booking["coach"] == "x" * 120
    assert booking["referee"] == "y" * 120
    assert booking["starter"] == "z" * 120
    assert booking["jury_president"] == "w" * 120
    assert booking["youngest_age"] == 0
    booking = bobsleigh.book_track(
        seeded,
        ACTOR,
        track_id=1,
        customer_id=1,
        starts_at="2027-03-01T10:18",
        ends_at="2027-03-01T11:18",
        athletes=4,
        purpose="practice",
        youngest_age=120,
        runs=1,
    )
    assert booking["youngest_age"] == 120
