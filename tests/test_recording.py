import sqlite3

import pytest

from harborlog import recording
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def make_studio(
    conn: sqlite3.Connection,
    code: str = "REC1",
    kind: str = "live",
    capacity: int = 8,
    input_channels: int = 24,
    headphone_mixes: int = 6,
    isolation_booths: int = 2,
) -> dict[str, object]:
    return recording.create_studio(
        conn,
        ACTOR,
        code=code,
        name="Harbour recording",
        kind=kind,
        capacity=capacity,
        input_channels=input_channels,
        headphone_mixes=headphone_mixes,
        isolation_booths=isolation_booths,
        hourly_cents=4000,
        deposit_cents=10000,
        engineer_hourly_cents=2500,
        mix_cents=6000,
    )


def book(
    conn: sqlite3.Connection,
    starts: str,
    ends: str,
    musicians: int = 5,
    studio_id: int = 1,
    purpose: str = "tracking",
    channels_used: int = 12,
    mixes_used: int = 0,
    booths_used: int = 0,
    engineer: bool = False,
    tracks: int = 0,
) -> dict[str, object]:
    return recording.book_studio(
        conn,
        ACTOR,
        studio_id=studio_id,
        customer_id=1,
        starts_at=starts,
        ends_at=ends,
        musicians=musicians,
        purpose=purpose,
        channels_used=channels_used,
        mixes_used=mixes_used,
        booths_used=booths_used,
        engineer=engineer,
        tracks=tracks,
    )


def test_studio_crud_and_duplicate_code(seeded: sqlite3.Connection) -> None:
    studio = make_studio(seeded)
    assert studio["kind"] == "live"
    assert studio["input_channels"] == 24
    assert recording.get_studio(seeded, 1)["code"] == "REC1"
    make_studio(seeded, code="REC2", kind="production")
    assert [s["code"] for s in recording.list_studios(seeded, kind="production")] == ["REC2"]
    with pytest.raises(MoorwiseError) as exc:
        make_studio(seeded)
    assert exc.value.code == "duplicate_recording_code"


def test_studio_validation(seeded: sqlite3.Connection) -> None:
    for kwargs, code in [
        ({"kind": "booth"}, "invalid_choice"),
        ({"input_channels": 0}, "invalid_recording_input_channels"),
        ({"input_channels": 65}, "invalid_recording_input_channels"),
        ({"input_channels": True}, "invalid_recording_input_channels"),
        ({"headphone_mixes": 17}, "invalid_recording_headphone_mixes"),
        ({"capacity": 4, "headphone_mixes": 6}, "recording_mixes_exceed_capacity"),
        ({"isolation_booths": 9}, "invalid_recording_isolation_booths"),
        ({"capacity": 0}, "not_positive"),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            make_studio(seeded, **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code


def test_booking_gates(seeded: sqlite3.Connection) -> None:
    make_studio(seeded)
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T10:00", "2027-03-01T12:00", musicians=9)
    assert exc.value.code == "recording_studio_too_small"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T10:00", "2027-03-01T12:00", channels_used=25)
    assert exc.value.code == "recording_not_enough_channels"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T10:00", "2027-03-01T12:00", mixes_used=6)
    assert exc.value.code == "recording_mixes_exceed_musicians"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T10:00", "2027-03-01T12:00", musicians=8, mixes_used=7)
    assert exc.value.code == "recording_not_enough_mixes"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T10:00", "2027-03-01T12:00", booths_used=3)
    assert exc.value.code == "recording_not_enough_booths"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T10:00", "2027-03-01T12:00", musicians=2, booths_used=3)
    assert exc.value.code == "recording_booths_exceed_musicians"
    # Exactly at capacity, channel, mix and booth counts is allowed.
    booking = book(
        seeded,
        "2027-03-01T10:00",
        "2027-03-01T12:00",
        musicians=8,
        channels_used=24,
        mixes_used=6,
        booths_used=2,
    )
    assert booking["guests"] == 8
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T11:00", "2027-03-01T13:00")
    assert exc.value.code == "recording_studio_occupied"
    # Adjacent window does not clash.
    book(seeded, "2027-03-01T12:00", "2027-03-01T13:00")
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-02T08:00", "2027-03-02T20:01")
    assert exc.value.code == "recording_booking_too_long"
    # Exactly twelve hours is allowed.
    book(seeded, "2027-03-02T08:00", "2027-03-02T20:00")


def test_purpose_gates(seeded: sqlite3.Connection) -> None:
    make_studio(seeded)
    make_studio(seeded, code="REC2", kind="production")
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T10:00",
            "2027-03-01T12:00",
            purpose="mastering",
            engineer=True,
            tracks=2,
        )
    assert exc.value.code == "recording_mastering_needs_production_studio"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T10:00", "2027-03-01T12:00", purpose="mixing", tracks=2)
    assert exc.value.code == "recording_mix_needs_engineer"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T10:00", "2027-03-01T12:00", purpose="mixing", engineer=True)
    assert exc.value.code == "recording_mix_needs_tracks"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T10:00", "2027-03-01T12:00", tracks=1)
    assert exc.value.code == "recording_tracks_need_mix_session"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T10:00", "2027-03-01T12:00", purpose="rehearsal")
    assert exc.value.code == "invalid_choice"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T10:00", "2027-03-01T12:00", engineer=1)  # type: ignore[arg-type]
    assert exc.value.code == "invalid_recording_engineer"
    # Nothing was written for the refused sessions.
    assert recording.list_bookings(seeded) == []
    # Mastering in the production studio, with engineer and tracks, books.
    mastering = book(
        seeded,
        "2027-03-01T10:00",
        "2027-03-01T12:00",
        studio_id=2,
        purpose="mastering",
        engineer=True,
        tracks=2,
    )
    assert mastering["studio_id"] == 2
    assert mastering["engineer"] == 1


def test_invoice_deposit_and_report(seeded: sqlite3.Connection) -> None:
    make_studio(seeded, kind="production")
    booking = book(
        seeded,
        "2027-03-01T10:00",
        "2027-03-01T12:30",
        purpose="mixing",
        engineer=True,
        tracks=2,
    )
    assert booking["engineer_hourly_cents"] == 2500
    assert booking["mix_cents"] == 6000
    recording.transition_booking(seeded, ACTOR, 1, "completed")
    invoice = recording.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    # 2.5h bills 3 started hours: studio 3x4000 + engineer 3x2500
    # + 2 finished tracks at 6000.
    assert invoice["total_cents"] == 31500
    with pytest.raises(MoorwiseError) as exc:
        recording.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    assert exc.value.code == "recording_booking_already_invoiced"
    recording.settle_deposit(seeded, ACTOR, 1, "forfeited")
    report = recording.recording_report(seeded)
    assert report["studios"] == 1
    assert report["studios_by_kind"] == {
        "live": 0,
        "vocal": 0,
        "podcast": 0,
        "production": 1,
    }
    assert report["input_channels"] == 24
    assert report["isolation_booths"] == 2
    assert report["musicians"] == 5
    assert report["channels_used"] == 12
    assert report["tracks_finished"] == 2
    assert report["engineer_sessions"] == 1
    assert report["bookings_by_purpose"] == {
        "tracking": 0,
        "overdub": 0,
        "mixing": 1,
        "mastering": 0,
        "podcast": 0,
    }
    assert report["deposits_forfeited_cents"] == 10000


def test_cancelled_deposit_rules(seeded: sqlite3.Connection) -> None:
    make_studio(seeded)
    book(seeded, "2027-03-01T10:00", "2027-03-01T12:00")
    recording.transition_booking(seeded, ACTOR, 1, "cancelled")
    with pytest.raises(MoorwiseError) as exc:
        recording.settle_deposit(seeded, ACTOR, 1, "forfeited")
    assert exc.value.code == "recording_deposit_forfeit_needs_completed"
    recording.settle_deposit(seeded, ACTOR, 1, "returned")
    with pytest.raises(MoorwiseError) as exc:
        recording.settle_deposit(seeded, ACTOR, 1, "returned")
    assert exc.value.code == "recording_deposit_already_settled"
    # The cancelled window is free again, and a plain tracking
    # session invoices as a single hourly line.
    book(seeded, "2027-03-01T10:00", "2027-03-01T12:00")
    recording.transition_booking(seeded, ACTOR, 2, "completed")
    invoice = recording.invoice_booking(seeded, ACTOR, booking_id=2, due_date="2027-03-15")
    assert invoice["total_cents"] == 8000


def test_studio_status_guard(seeded: sqlite3.Connection) -> None:
    make_studio(seeded)
    book(seeded, "2999-03-01T10:00", "2999-03-01T12:00")
    with pytest.raises(MoorwiseError) as exc:
        recording.set_studio_status(seeded, ACTOR, 1, "maintenance")
    assert exc.value.code == "recording_studio_has_future_bookings"
    recording.transition_booking(seeded, ACTOR, 1, "cancelled")
    assert recording.set_studio_status(seeded, ACTOR, 1, "maintenance")["status"] == "maintenance"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2999-03-02T10:00", "2999-03-02T12:00")
    assert exc.value.code == "recording_studio_not_available"
