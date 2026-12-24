import sqlite3

import pytest

from harborlog import photo
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def make_studio(
    conn: sqlite3.Connection,
    code: str = "PHO1",
    kind: str = "studio",
    capacity: int = 10,
    backdrops: int = 4,
    strobes: int = 6,
    changing_rooms: int = 2,
) -> dict[str, object]:
    return photo.create_studio(
        conn,
        ACTOR,
        code=code,
        name="Harbour photo studio",
        kind=kind,
        capacity=capacity,
        backdrops=backdrops,
        strobes=strobes,
        changing_rooms=changing_rooms,
        hourly_cents=3500,
        deposit_cents=8000,
        photographer_hourly_cents=2000,
        retouch_cents=750,
    )


def book(
    conn: sqlite3.Connection,
    starts: str,
    ends: str,
    subjects: int = 4,
    studio_id: int = 1,
    purpose: str = "portrait",
    backdrops_used: int = 0,
    strobes_used: int = 0,
    changing_rooms_used: int = 0,
    photographer: bool = False,
    retouches: int = 0,
) -> dict[str, object]:
    return photo.book_studio(
        conn,
        ACTOR,
        studio_id=studio_id,
        customer_id=1,
        starts_at=starts,
        ends_at=ends,
        subjects=subjects,
        purpose=purpose,
        backdrops_used=backdrops_used,
        strobes_used=strobes_used,
        changing_rooms_used=changing_rooms_used,
        photographer=photographer,
        retouches=retouches,
    )


def test_studio_crud_and_duplicate_code(seeded: sqlite3.Connection) -> None:
    studio = make_studio(seeded)
    assert studio["kind"] == "studio"
    assert studio["backdrops"] == 4
    assert photo.get_studio(seeded, 1)["code"] == "PHO1"
    make_studio(seeded, code="PHO2", kind="product")
    assert [s["code"] for s in photo.list_studios(seeded, kind="product")] == ["PHO2"]
    with pytest.raises(MoorwiseError) as exc:
        make_studio(seeded)
    assert exc.value.code == "duplicate_photo_code"


def test_studio_validation(seeded: sqlite3.Connection) -> None:
    for kwargs, code in [
        ({"kind": "booth"}, "invalid_choice"),
        ({"backdrops": 13}, "invalid_photo_backdrops"),
        ({"strobes": 21}, "invalid_photo_strobes"),
        ({"changing_rooms": 7}, "invalid_photo_changing_rooms"),
        ({"capacity": 1, "changing_rooms": 2}, "photo_changing_rooms_exceed_capacity"),
        ({"kind": "product", "backdrops": 0}, "photo_product_studio_needs_backdrop"),
        ({"kind": "darkroom", "strobes": 1}, "photo_darkroom_has_strobes"),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            make_studio(seeded, **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code
    assert photo.list_studios(seeded) == []


def test_booking_gates(seeded: sqlite3.Connection) -> None:
    make_studio(seeded)
    for kwargs, code in [
        ({"subjects": 11}, "photo_studio_too_small"),
        ({"backdrops_used": 5}, "photo_not_enough_backdrops"),
        ({"strobes_used": 7}, "photo_not_enough_strobes"),
        ({"subjects": 4, "changing_rooms_used": 3}, "photo_not_enough_changing_rooms"),
        ({"subjects": 2, "changing_rooms_used": 3}, "photo_changing_rooms_exceed_subjects"),
        ({"purpose": "product"}, "photo_product_needs_product_studio"),
        ({"purpose": "fashion"}, "photo_fashion_needs_changing_room"),
        ({"retouches": 2}, "photo_retouch_needs_photographer"),
        ({"retouches": 101, "photographer": True}, "invalid_photo_retouches"),
        ({"photographer": 1}, "invalid_photo_photographer"),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            book(seeded, "2027-03-01T10:00", "2027-03-01T12:00", **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code
    assert photo.list_bookings(seeded) == []


def test_overlap_adjacency_and_too_long(seeded: sqlite3.Connection) -> None:
    make_studio(seeded)
    book(seeded, "2027-03-01T10:00", "2027-03-01T12:00")
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T11:00", "2027-03-01T13:00")
    assert exc.value.code == "photo_studio_occupied"
    adjacent = book(seeded, "2027-03-01T12:00", "2027-03-01T22:00")
    assert adjacent["status"] == "booked"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-02T08:00", "2027-03-02T18:01")
    assert exc.value.code == "photo_booking_too_long"


def test_invoice_once_exact_total_and_report(seeded: sqlite3.Connection) -> None:
    make_studio(seeded, kind="product")
    booking = book(
        seeded,
        "2027-03-01T10:00",
        "2027-03-01T12:30",
        purpose="product",
        backdrops_used=2,
        strobes_used=3,
        photographer=True,
        retouches=4,
    )
    photo.transition_booking(seeded, ACTOR, int(booking["id"]), "completed")  # type: ignore[arg-type]
    invoice = photo.invoice_booking(
        seeded,
        ACTOR,
        booking_id=int(booking["id"]),
        due_date="2027-03-15",  # type: ignore[arg-type]
    )
    # 3 started hours: 3*3500 studio + 3*2000 photographer + 4*750 retouches.
    assert invoice["total_cents"] == 19500
    assert len(invoice["lines"]) == 3  # type: ignore[arg-type]
    with pytest.raises(MoorwiseError) as exc:
        photo.invoice_booking(
            seeded,
            ACTOR,
            booking_id=int(booking["id"]),
            due_date="2027-03-15",  # type: ignore[arg-type]
        )
    assert exc.value.code == "photo_booking_already_invoiced"
    settled = photo.settle_deposit(seeded, ACTOR, int(booking["id"]), "forfeited")  # type: ignore[arg-type]
    assert settled["deposit_status"] == "forfeited"
    with pytest.raises(MoorwiseError) as exc:
        photo.settle_deposit(seeded, ACTOR, int(booking["id"]), "returned")  # type: ignore[arg-type]
    assert exc.value.code == "photo_deposit_already_settled"
    report = photo.photo_report(seeded)
    assert report["studios"] == 1
    assert report["subjects"] == 4
    assert report["retouched_images"] == 4
    assert report["photographer_sessions"] == 1
    assert report["deposits_forfeited_cents"] == 8000


def test_cancelled_deposit_and_single_line_invoice(seeded: sqlite3.Connection) -> None:
    make_studio(seeded)
    cancelled = book(seeded, "2027-03-01T10:00", "2027-03-01T11:00")
    photo.transition_booking(seeded, ACTOR, int(cancelled["id"]), "cancelled")  # type: ignore[arg-type]
    with pytest.raises(MoorwiseError) as exc:
        photo.settle_deposit(seeded, ACTOR, int(cancelled["id"]), "forfeited")  # type: ignore[arg-type]
    assert exc.value.code == "photo_deposit_forfeit_needs_completed"
    returned = photo.settle_deposit(seeded, ACTOR, int(cancelled["id"]), "returned")  # type: ignore[arg-type]
    assert returned["deposit_status"] == "returned"
    plain = book(seeded, "2027-03-01T12:00", "2027-03-01T13:00")
    photo.transition_booking(seeded, ACTOR, int(plain["id"]), "completed")  # type: ignore[arg-type]
    invoice = photo.invoice_booking(
        seeded,
        ACTOR,
        booking_id=int(plain["id"]),
        due_date="2027-03-15",  # type: ignore[arg-type]
    )
    assert invoice["total_cents"] == 3500
    assert len(invoice["lines"]) == 1  # type: ignore[arg-type]


def test_studio_status_guard(seeded: sqlite3.Connection) -> None:
    make_studio(seeded)
    book(seeded, "2999-03-01T10:00", "2999-03-01T11:00")
    with pytest.raises(MoorwiseError) as exc:
        photo.set_studio_status(seeded, ACTOR, 1, "maintenance")
    assert exc.value.code == "photo_studio_has_future_bookings"
