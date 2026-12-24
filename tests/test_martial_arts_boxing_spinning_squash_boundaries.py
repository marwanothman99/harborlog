"""Boundary tests for martial arts, boxing, spinning and squash."""

import sqlite3

import pytest

from harborlog import boxing, martial_arts, spinning, squash
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def test_martial_arts_mat_instructor_and_age_boundaries(
    seeded: sqlite3.Connection,
) -> None:
    studio = martial_arts.create_studio(
        seeded,
        ACTOR,
        code="DOJO1",
        name="Harbour martial arts studio",
        kind="mixed",
        capacity=16,
        mat_area_sqm=500,
        heavy_bags=16,
        glove_pairs=16,
        shin_guard_sets=16,
        allows_sparring=True,
        hourly_cents=3500,
        deposit_cents=5000,
    )
    assert studio["mat_area_sqm"] == 500
    for instructor in (123, "x" * 121):
        with pytest.raises(MoorwiseError) as caught:
            martial_arts.book_studio(
                seeded,
                ACTOR,
                studio_id=1,
                customer_id=1,
                starts_at="2027-03-01T09:00",
                ends_at="2027-03-01T10:00",
                students=8,
                instructor=instructor,  # type: ignore[arg-type]
            )
        assert caught.value.code == "invalid_martial_arts_instructor"
    assert martial_arts.list_bookings(seeded) == []
    # Exactly 120 characters after trimming is allowed and stored
    # trimmed; zero youngest age means undeclared, not under-age.
    booking = martial_arts.book_studio(
        seeded,
        ACTOR,
        studio_id=1,
        customer_id=1,
        starts_at="2027-03-01T09:00",
        ends_at="2027-03-01T10:00",
        students=8,
        instructor="  " + "x" * 120 + "  ",
        youngest_age=0,
    )
    assert booking["instructor"] == "x" * 120
    assert booking["youngest_age"] == 0
    booking = martial_arts.book_studio(
        seeded,
        ACTOR,
        studio_id=1,
        customer_id=1,
        starts_at="2027-03-01T10:00",
        ends_at="2027-03-01T11:00",
        students=8,
        youngest_age=120,
    )
    assert booking["youngest_age"] == 120


def test_boxing_coach_and_age_boundaries(seeded: sqlite3.Connection) -> None:
    boxing.create_ring(
        seeded,
        ACTOR,
        code="RING1",
        name="Harbour boxing ring",
        kind="competition",
        capacity=12,
        size_cm=610,
        ropes=4,
        glove_pairs=12,
        headgear_sets=12,
        hourly_cents=3500,
        deposit_cents=5000,
    )
    for coach in (123, "x" * 121):
        with pytest.raises(MoorwiseError) as caught:
            boxing.book_ring(
                seeded,
                ACTOR,
                ring_id=1,
                customer_id=1,
                starts_at="2027-03-01T17:00",
                ends_at="2027-03-01T18:00",
                boxers=6,
                coach=coach,  # type: ignore[arg-type]
            )
        assert caught.value.code == "invalid_boxing_coach"
    assert boxing.list_bookings(seeded) == []
    # Exactly 120 characters after trimming is allowed and stored
    # trimmed; zero youngest age means undeclared, not under-age.
    booking = boxing.book_ring(
        seeded,
        ACTOR,
        ring_id=1,
        customer_id=1,
        starts_at="2027-03-01T17:00",
        ends_at="2027-03-01T18:00",
        boxers=6,
        coach="  " + "x" * 120 + "  ",
        youngest_age=0,
    )
    assert booking["coach"] == "x" * 120
    assert booking["youngest_age"] == 0
    booking = boxing.book_ring(
        seeded,
        ACTOR,
        ring_id=1,
        customer_id=1,
        starts_at="2027-03-01T18:00",
        ends_at="2027-03-01T19:00",
        boxers=6,
        youngest_age=120,
    )
    assert booking["youngest_age"] == 120


def test_spinning_inventory_and_instructor_boundaries(
    seeded: sqlite3.Connection,
) -> None:
    studio = spinning.create_studio(
        seeded,
        ACTOR,
        code="SPIN1",
        name="Harbour spinning studio",
        kind="mixed",
        capacity=12,
        bikes=12,
        screens=12,
        fans=12,
        heart_monitors=12,
        shoe_pairs=12,
        hourly_cents=2800,
        deposit_cents=4000,
    )
    assert studio["bikes"] == 12
    assert studio["screens"] == 12
    for instructor in (123, "x" * 121):
        with pytest.raises(MoorwiseError) as caught:
            spinning.book_studio(
                seeded,
                ACTOR,
                studio_id=1,
                customer_id=1,
                starts_at="2027-03-01T07:00",
                ends_at="2027-03-01T08:00",
                riders=12,
                bikes_used=12,
                instructor=instructor,  # type: ignore[arg-type]
            )
        assert caught.value.code == "invalid_spinning_instructor"
    assert spinning.list_bookings(seeded) == []
    # Exactly 120 characters after trimming is allowed and stored
    # trimmed, with every bike, monitor and shoe pair in use.
    booking = spinning.book_studio(
        seeded,
        ACTOR,
        studio_id=1,
        customer_id=1,
        starts_at="2027-03-01T07:00",
        ends_at="2027-03-01T08:00",
        riders=12,
        bikes_used=12,
        monitors_used=12,
        shoes_used=12,
        instructor="  " + "x" * 120 + "  ",
    )
    assert booking["instructor"] == "x" * 120
    assert booking["monitors_used"] == 12


def test_squash_court_and_coach_boundaries(seeded: sqlite3.Connection) -> None:
    court = squash.create_court(
        seeded,
        ACTOR,
        code="SQ1",
        name="Harbour squash court",
        kind="doubles",
        width_cm=850,
        back_wall="glass",
        spectator_seats=100,
        air_conditioned=True,
        racket_sets=4,
        eyewear_sets=4,
        balls_available=12,
        hourly_cents=3000,
        deposit_cents=4000,
    )
    assert court["spectator_seats"] == 100
    assert court["balls_available"] == 12
    for coach in (123, "x" * 121):
        with pytest.raises(MoorwiseError) as caught:
            squash.book_court(
                seeded,
                ACTOR,
                court_id=1,
                customer_id=1,
                starts_at="2027-03-01T12:00",
                ends_at="2027-03-01T13:00",
                players=4,
                format="doubles",
                purpose="coaching",
                coach=coach,  # type: ignore[arg-type]
                rackets_used=4,
                balls_used=12,
                eyewear_used=4,
            )
        assert caught.value.code == "invalid_squash_coach"
    assert squash.list_bookings(seeded) == []
    # Exactly 120 characters after trimming is allowed and stored
    # trimmed; zero youngest age means undeclared, so no junior
    # eyewear rule fires, and the full ball stock may be used.
    booking = squash.book_court(
        seeded,
        ACTOR,
        court_id=1,
        customer_id=1,
        starts_at="2027-03-01T12:00",
        ends_at="2027-03-01T13:00",
        players=4,
        format="doubles",
        purpose="coaching",
        coach="  " + "x" * 120 + "  ",
        youngest_age=0,
        rackets_used=4,
        balls_used=12,
        eyewear_used=4,
    )
    assert booking["coach"] == "x" * 120
    assert booking["balls_used"] == 12
    booking = squash.book_court(
        seeded,
        ACTOR,
        court_id=1,
        customer_id=1,
        starts_at="2027-03-01T13:00",
        ends_at="2027-03-01T14:00",
        players=4,
        format="doubles",
        youngest_age=120,
    )
    assert booking["youngest_age"] == 120
