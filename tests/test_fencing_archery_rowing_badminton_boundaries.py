"""Boundary tests for fencing, archery, rowing and badminton."""

import sqlite3

import pytest

from harborlog import archery, badminton, fencing, rowing
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def test_fencing_max_hall_coach_and_age_boundaries(
    seeded: sqlite3.Connection,
) -> None:
    hall = fencing.create_hall(
        seeded,
        ACTOR,
        code="FE1",
        name="Harbour fencing hall",
        kind="mixed",
        capacity=24,
        pistes=12,
        floor="metal",
        electric=True,
        scoring_boxes=12,
        mask_sets=24,
        jacket_sets=24,
        weapon_sets=24,
        hourly_cents=3200,
        deposit_cents=6000,
        mask_cents=300,
        jacket_cents=500,
        weapon_cents=700,
    )
    assert hall["pistes"] == 12
    for coach in (123, "x" * 121):
        with pytest.raises(MoorwiseError) as caught:
            fencing.book_hall(
                seeded,
                ACTOR,
                hall_id=1,
                customer_id=1,
                starts_at="2027-03-01T09:00",
                ends_at="2027-03-01T10:00",
                fencers=8,
                coach=coach,  # type: ignore[arg-type]
            )
        assert caught.value.code == "invalid_fencing_coach"
    assert fencing.list_bookings(seeded) == []
    # Exactly 120 characters after trimming is allowed and stored
    # trimmed; zero youngest age means undeclared, not under-age.
    booking = fencing.book_hall(
        seeded,
        ACTOR,
        hall_id=1,
        customer_id=1,
        starts_at="2027-03-01T09:00",
        ends_at="2027-03-01T10:00",
        fencers=8,
        weapon="sabre",
        format="tournament",
        coach="  " + "x" * 120 + "  ",
        youngest_age=0,
        pistes_used=4,
        scoring_boxes_used=4,
        masks_used=8,
        jackets_used=8,
        weapons_used=8,
    )
    assert booking["coach"] == "x" * 120
    assert booking["youngest_age"] == 0
    booking = fencing.book_hall(
        seeded,
        ACTOR,
        hall_id=1,
        customer_id=1,
        starts_at="2027-03-01T10:00",
        ends_at="2027-03-01T11:00",
        fencers=2,
        coach="Sam Coach",
        youngest_age=120,
        pistes_used=1,
    )
    assert booking["youngest_age"] == 120


def test_archery_max_range_instructor_and_age_boundaries(
    seeded: sqlite3.Connection,
) -> None:
    range_row = archery.create_range(
        seeded,
        ACTOR,
        code="AR1",
        name="Harbour archery range",
        kind="outdoor",
        capacity=24,
        lanes=24,
        max_distance_m=90,
        target_faces=48,
        bow_sets=24,
        arm_guard_sets=24,
        floodlit=True,
        hourly_cents=3000,
        deposit_cents=5000,
        bow_cents=600,
        arm_guard_cents=200,
        face_cents=300,
    )
    assert range_row["max_distance_m"] == 90
    for instructor in (123, "x" * 121):
        with pytest.raises(MoorwiseError) as caught:
            archery.book_range(
                seeded,
                ACTOR,
                range_id=1,
                customer_id=1,
                starts_at="2027-03-01T09:00",
                ends_at="2027-03-01T10:00",
                archers=4,
                instructor=instructor,  # type: ignore[arg-type]
            )
        assert caught.value.code == "invalid_archery_instructor"
    assert archery.list_bookings(seeded) == []
    booking = archery.book_range(
        seeded,
        ACTOR,
        range_id=1,
        customer_id=1,
        starts_at="2027-03-01T09:00",
        ends_at="2027-03-01T10:00",
        archers=4,
        purpose="coaching",
        instructor="  " + "x" * 120 + "  ",
        distance_m=90,
        lanes_used=4,
        bows_used=4,
        arm_guards_used=4,
        faces_used=4,
        youngest_age=0,
    )
    assert booking["instructor"] == "x" * 120
    assert booking["youngest_age"] == 0
    booking = archery.book_range(
        seeded,
        ACTOR,
        range_id=1,
        customer_id=1,
        starts_at="2027-03-01T10:00",
        ends_at="2027-03-01T11:00",
        archers=2,
        distance_m=90,
        lanes_used=2,
        youngest_age=120,
    )
    assert booking["youngest_age"] == 120


def test_rowing_max_studio_coach_and_age_boundaries(
    seeded: sqlite3.Connection,
) -> None:
    studio = rowing.create_studio(
        seeded,
        ACTOR,
        code="ROW1",
        name="Harbour rowing erg studio",
        kind="mixed",
        capacity=16,
        air_ergs=8,
        water_ergs=8,
        sliders=16,
        screens=12,
        heart_monitors=16,
        seat_pads=16,
        hourly_cents=3000,
        deposit_cents=4000,
        monitor_cents=300,
        seat_pad_cents=200,
    )
    assert studio["screens"] == 12
    for coach in (123, "x" * 121):
        with pytest.raises(MoorwiseError) as caught:
            rowing.book_studio(
                seeded,
                ACTOR,
                studio_id=1,
                customer_id=1,
                starts_at="2027-03-01T09:00",
                ends_at="2027-03-01T10:00",
                rowers=8,
                coach=coach,  # type: ignore[arg-type]
            )
        assert caught.value.code == "invalid_rowing_coach"
    assert rowing.list_bookings(seeded) == []
    booking = rowing.book_studio(
        seeded,
        ACTOR,
        studio_id=1,
        customer_id=1,
        starts_at="2027-03-01T09:00",
        ends_at="2027-03-01T10:00",
        rowers=8,
        format="race",
        coach="  " + "x" * 120 + "  ",
        youngest_age=0,
        target_rate_spm=32,
        target_split_seconds=105,
        ergs_used=8,
        sliders_used=8,
        monitors_used=8,
        seat_pads_used=8,
    )
    assert booking["coach"] == "x" * 120
    assert booking["youngest_age"] == 0
    booking = rowing.book_studio(
        seeded,
        ACTOR,
        studio_id=1,
        customer_id=1,
        starts_at="2027-03-01T10:00",
        ends_at="2027-03-01T11:00",
        rowers=2,
        format="steady",
        youngest_age=120,
        target_rate_spm=20,
        ergs_used=2,
    )
    assert booking["youngest_age"] == 120


def test_badminton_max_court_and_coach_boundaries(
    seeded: sqlite3.Connection,
) -> None:
    court = badminton.create_court(
        seeded,
        ACTOR,
        code="BD1",
        name="Harbour badminton court",
        kind="indoor",
        surface="sprung-wood",
        ceiling_cm=1500,
        spectator_seats=200,
        air_conditioned=True,
        racket_sets=4,
        shoe_pairs=4,
        shuttles_available=24,
        hourly_cents=2500,
        deposit_cents=4000,
        racket_cents=350,
        shuttle_cents=180,
        shoe_cents=300,
    )
    assert court["ceiling_cm"] == 1500
    for coach in (123, "x" * 121):
        with pytest.raises(MoorwiseError) as caught:
            badminton.book_court(
                seeded,
                ACTOR,
                court_id=1,
                customer_id=1,
                starts_at="2027-03-01T09:00",
                ends_at="2027-03-01T10:00",
                players=4,
                coach=coach,  # type: ignore[arg-type]
            )
        assert caught.value.code == "invalid_badminton_coach"
    assert badminton.list_bookings(seeded) == []
    booking = badminton.book_court(
        seeded,
        ACTOR,
        court_id=1,
        customer_id=1,
        starts_at="2027-03-01T09:00",
        ends_at="2027-03-01T10:00",
        players=4,
        format="mixed-doubles",
        purpose="coaching",
        coach="  " + "x" * 120 + "  ",
        shuttle_type="feather",
        rackets_used=4,
        shuttles_used=24,
        shoes_used=4,
    )
    assert booking["coach"] == "x" * 120
    assert booking["shuttles_used"] == 24
