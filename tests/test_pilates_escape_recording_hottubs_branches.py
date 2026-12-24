"""Branch tests for pilates, escape, recording and hot tubs."""

import sqlite3

import pytest

from harborlog import escape, hottubs, pilates, recording
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def test_pilates_instructor_validation_and_trimming(seeded: sqlite3.Connection) -> None:
    pilates.create_studio(
        seeded,
        ACTOR,
        code="PIL1",
        name="Harbour pilates studio",
        kind="mat",
        capacity=12,
        hourly_cents=3000,
        deposit_cents=5000,
    )
    for instructor in (123, "x" * 121):
        with pytest.raises(MoorwiseError) as caught:
            pilates.book_studio(
                seeded,
                ACTOR,
                studio_id=1,
                customer_id=1,
                starts_at="2027-03-01T09:00",
                ends_at="2027-03-01T10:00",
                participants=4,
                instructor=instructor,  # type: ignore[arg-type]
            )
        assert caught.value.code == "invalid_pilates_instructor"
    assert pilates.list_bookings(seeded) == []
    # Exactly 120 characters after trimming is allowed and stored trimmed.
    booking = pilates.book_studio(
        seeded,
        ACTOR,
        studio_id=1,
        customer_id=1,
        starts_at="2027-03-01T09:00",
        ends_at="2027-03-01T10:00",
        participants=4,
        instructor="  " + "x" * 120 + "  ",
    )
    assert booking["instructor"] == "x" * 120


def test_escape_actor_requested_must_be_boolean(seeded: sqlite3.Connection) -> None:
    escape.create_room(
        seeded,
        ACTOR,
        code="ESC1",
        name="Harbour escape",
        kind="mystery",
        capacity=6,
        difficulty=3,
        puzzles=24,
        duration_minutes=60,
        min_players=2,
        minimum_age=12,
        live_actor=True,
        hourly_cents=6000,
        deposit_cents=8000,
        actor_cents=2500,
    )
    for actor_requested in (1, "yes"):
        with pytest.raises(MoorwiseError) as caught:
            escape.book_room(
                seeded,
                ACTOR,
                room_id=1,
                customer_id=1,
                starts_at="2027-03-01T19:00",
                ends_at="2027-03-01T20:00",
                players=4,
                youngest_age=16,
                actor_requested=actor_requested,  # type: ignore[arg-type]
            )
        assert caught.value.code == "invalid_escape_actor_requested"
    assert escape.list_bookings(seeded) == []


def test_recording_track_count_bounds(seeded: sqlite3.Connection) -> None:
    recording.create_studio(
        seeded,
        ACTOR,
        code="REC1",
        name="Harbour recording",
        kind="production",
        capacity=8,
        input_channels=24,
        headphone_mixes=6,
        isolation_booths=2,
        hourly_cents=4000,
        deposit_cents=10000,
        engineer_hourly_cents=2500,
        mix_cents=6000,
    )
    with pytest.raises(MoorwiseError) as caught:
        recording.book_studio(
            seeded,
            ACTOR,
            studio_id=1,
            customer_id=1,
            starts_at="2027-03-01T10:00",
            ends_at="2027-03-01T12:00",
            musicians=5,
            purpose="mixing",
            engineer=True,
            tracks=51,
        )
    assert caught.value.code == "invalid_recording_tracks"
    assert recording.list_bookings(seeded) == []
    booking = recording.book_studio(
        seeded,
        ACTOR,
        studio_id=1,
        customer_id=1,
        starts_at="2027-03-01T10:00",
        ends_at="2027-03-01T12:00",
        musicians=5,
        purpose="mixing",
        engineer=True,
        tracks=50,
    )
    assert booking["tracks"] == 50


def test_hottub_temperature_lower_bound(seeded: sqlite3.Connection) -> None:
    hottubs.create_tub(
        seeded,
        ACTOR,
        code="TUB1",
        name="Harbour hot tub",
        kind="cedar",
        capacity=6,
        jet_seats=4,
        jets=24,
        volume_litres=1200,
        max_temperature_c=39,
        cover="hard",
        hourly_cents=3000,
        deposit_cents=5000,
        towel_cents=400,
    )
    with pytest.raises(MoorwiseError) as caught:
        hottubs.book_tub(
            seeded,
            ACTOR,
            tub_id=1,
            customer_id=1,
            starts_at="2027-03-01T17:00",
            ends_at="2027-03-01T18:00",
            guests=4,
            youngest_age=21,
            temperature_c=31,
        )
    assert caught.value.code == "invalid_hottub_temperature_c"
    assert hottubs.list_bookings(seeded) == []
    booking = hottubs.book_tub(
        seeded,
        ACTOR,
        tub_id=1,
        customer_id=1,
        starts_at="2027-03-01T17:00",
        ends_at="2027-03-01T18:00",
        guests=4,
        youngest_age=21,
        temperature_c=32,
    )
    assert booking["temperature_c"] == 32
