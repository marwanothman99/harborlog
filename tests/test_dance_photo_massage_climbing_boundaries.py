"""Boundary tests for dance, photo, massage and climbing."""

import sqlite3

import pytest

from harborlog import climbing, dance, massage, photo
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def test_dance_mirror_and_instructor_boundaries(seeded: sqlite3.Connection) -> None:
    studio = dance.create_studio(
        seeded,
        ACTOR,
        code="DAN1",
        name="Harbour dance studio",
        kind="ballet",
        capacity=12,
        floor="marley",
        barre_places=12,
        mirrors=40,
        hourly_cents=2500,
        deposit_cents=5000,
    )
    assert studio["mirrors"] == 40
    with pytest.raises(MoorwiseError) as caught:
        dance.book_studio(
            seeded,
            ACTOR,
            studio_id=1,
            customer_id=1,
            starts_at="2027-03-01T09:00",
            ends_at="2027-03-01T10:00",
            dancers=4,
            instructor=123,  # type: ignore[arg-type]
        )
    assert caught.value.code == "invalid_dance_instructor"
    assert dance.list_bookings(seeded) == []
    # Exactly 120 characters after trimming is allowed and stored trimmed.
    booking = dance.book_studio(
        seeded,
        ACTOR,
        studio_id=1,
        customer_id=1,
        starts_at="2027-03-01T09:00",
        ends_at="2027-03-01T10:00",
        dancers=4,
        instructor="  " + "x" * 120 + "  ",
    )
    assert booking["instructor"] == "x" * 120


def test_photo_inventory_and_retouch_boundaries(seeded: sqlite3.Connection) -> None:
    studio = photo.create_studio(
        seeded,
        ACTOR,
        code="PHO1",
        name="Harbour photo studio",
        kind="studio",
        capacity=6,
        backdrops=12,
        strobes=20,
        changing_rooms=6,
        hourly_cents=3500,
        deposit_cents=8000,
        photographer_hourly_cents=2000,
        retouch_cents=750,
    )
    assert studio["backdrops"] == 12
    assert studio["strobes"] == 20
    assert studio["changing_rooms"] == 6
    booking = photo.book_studio(
        seeded,
        ACTOR,
        studio_id=1,
        customer_id=1,
        starts_at="2027-03-01T10:00",
        ends_at="2027-03-01T11:00",
        subjects=6,
        backdrops_used=12,
        strobes_used=20,
        changing_rooms_used=6,
        photographer=True,
        retouches=100,
    )
    assert booking["retouches"] == 100


def test_massage_therapist_validation_and_trimming(seeded: sqlite3.Connection) -> None:
    massage.create_room(
        seeded,
        ACTOR,
        code="MAS1",
        name="Harbour massage room",
        kind="couples",
        capacity=4,
        tables=2,
        hourly_cents=6000,
        deposit_cents=5000,
    )
    for therapist in (123, "x" * 121):
        with pytest.raises(MoorwiseError) as caught:
            massage.book_room(
                seeded,
                ACTOR,
                room_id=1,
                customer_id=1,
                starts_at="2027-03-01T10:00",
                ends_at="2027-03-01T11:00",
                guests=2,
                therapist=therapist,  # type: ignore[arg-type]
                tables_used=2,
            )
        assert caught.value.code == "invalid_massage_therapist"
    assert massage.list_bookings(seeded) == []
    # Exactly 120 characters after trimming is allowed and stored trimmed.
    booking = massage.book_room(
        seeded,
        ACTOR,
        room_id=1,
        customer_id=1,
        starts_at="2027-03-01T10:00",
        ends_at="2027-03-01T11:00",
        guests=2,
        therapist="  " + "x" * 120 + "  ",
        tables_used=2,
    )
    assert booking["therapist"] == "x" * 120


def test_climbing_youngest_age_boundaries(seeded: sqlite3.Connection) -> None:
    climbing.create_wall(
        seeded,
        ACTOR,
        code="CLI1",
        name="Harbour climbing wall",
        kind="boulder",
        capacity=12,
        height_cm=400,
        routes=20,
        harness_sets=12,
        shoe_pairs=12,
        hourly_cents=4000,
        deposit_cents=6000,
    )
    # Zero means the youngest age was not declared, so it is not
    # treated as an under-age climber.
    booking = climbing.book_wall(
        seeded,
        ACTOR,
        wall_id=1,
        customer_id=1,
        starts_at="2027-03-01T17:00",
        ends_at="2027-03-01T18:00",
        climbers=4,
        youngest_age=0,
    )
    assert booking["youngest_age"] == 0
    booking = climbing.book_wall(
        seeded,
        ACTOR,
        wall_id=1,
        customer_id=1,
        starts_at="2027-03-01T18:00",
        ends_at="2027-03-01T19:00",
        climbers=4,
        youngest_age=120,
    )
    assert booking["youngest_age"] == 120
