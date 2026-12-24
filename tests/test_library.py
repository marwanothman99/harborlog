import sqlite3
from datetime import datetime

import pytest

from harborlog import library
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def make_room(
    conn: sqlite3.Connection,
    code: str = "LIB1",
    kind: str = "silent",
    capacity: int = 12,
    desks: int = 8,
    outlets: int = 6,
    collection_items: int = 400,
) -> dict[str, object]:
    return library.create_room(
        conn,
        ACTOR,
        code=code,
        name="Harbour reading room",
        kind=kind,
        capacity=capacity,
        desks=desks,
        outlets=outlets,
        collection_items=collection_items,
        hourly_cents=900,
        deposit_cents=2000,
        printing_cents=15,
    )


def book(
    conn: sqlite3.Connection,
    starts: str,
    ends: str,
    readers: int = 4,
    room_id: int = 1,
    desks_used: int = 3,
    purpose: str = "study",
    outlets_used: int = 2,
    reserved_items: int = 5,
    printing_pages: int = 20,
) -> dict[str, object]:
    return library.book_room(
        conn,
        ACTOR,
        room_id=room_id,
        customer_id=1,
        starts_at=starts,
        ends_at=ends,
        readers=readers,
        desks_used=desks_used,
        purpose=purpose,
        outlets_used=outlets_used,
        reserved_items=reserved_items,
        printing_pages=printing_pages,
    )


def test_room_crud_kinds_and_duplicate_code(seeded: sqlite3.Connection) -> None:
    room = make_room(seeded)
    assert room["kind"] == "silent" and room["desks"] == 8 and room["outlets"] == 6
    assert room["collection_items"] == 400 and room["status"] == "available"
    make_room(seeded, code="LIB2", kind="group", capacity=20, desks=10, outlets=10)
    assert [row["code"] for row in library.list_rooms(seeded)] == ["LIB1", "LIB2"]
    assert [row["code"] for row in library.list_rooms(seeded, kind="group")] == ["LIB2"]
    assert library.get_room(seeded, 2)["capacity"] == 20
    with pytest.raises(MoorwiseError) as exc:
        make_room(seeded)
    assert exc.value.code == "duplicate_library_code"
    with pytest.raises(MoorwiseError) as exc:
        library.list_rooms(seeded, kind="vault")
    assert exc.value.code == "invalid_choice"


def test_room_shape_gates(seeded: sqlite3.Connection) -> None:
    with pytest.raises(MoorwiseError) as exc:
        make_room(seeded, code="BAD1", desks=13)
    assert exc.value.code == "invalid_library_desks"
    with pytest.raises(MoorwiseError) as exc:
        make_room(seeded, code="BAD2", desks=0)
    assert exc.value.code == "invalid_library_desks"
    with pytest.raises(MoorwiseError) as exc:
        make_room(seeded, code="BAD3", outlets=9)
    assert exc.value.code == "invalid_library_outlets"
    with pytest.raises(MoorwiseError) as exc:
        make_room(seeded, code="BAD4", desks=True)  # type: ignore[arg-type]
    assert exc.value.code == "invalid_library_desks"
    assert library.list_rooms(seeded) == []


def test_booking_gates_overlap_and_adjacency(seeded: sqlite3.Connection) -> None:
    make_room(seeded)
    made = book(seeded, "2027-03-01T09:00", "2027-03-01T11:30")
    assert made["guests"] == 4 and made["purpose"] == "study"
    assert made["hourly_cents"] == 900 and made["printing_cents"] == 15
    adjacent = book(
        seeded,
        "2027-03-01T11:30",
        "2027-03-01T12:30",
        readers=1,
        desks_used=1,
        outlets_used=1,
        reserved_items=0,
        printing_pages=0,
    )
    assert adjacent["status"] == "booked"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T11:00", "2027-03-01T12:00")
    assert exc.value.code == "library_room_occupied"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-02T09:00", "2027-03-02T10:00", readers=13, desks_used=8)
    assert exc.value.code == "guests_exceed_capacity"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-02T09:00", "2027-03-02T18:00")
    assert exc.value.code == "library_booking_too_long"
    exact = book(seeded, "2027-03-03T09:00", "2027-03-03T17:00", readers=2, desks_used=2)
    assert exact["status"] == "booked"


def test_desk_outlet_collection_and_meeting_gates(seeded: sqlite3.Connection) -> None:
    make_room(seeded)
    make_room(seeded, code="LIB2", kind="group", capacity=20, desks=10, outlets=10)
    cases = [
        ({"desks_used": 5}, "invalid_library_desks_used"),
        ({"outlets_used": 4}, "invalid_library_outlets_used"),
        ({"reserved_items": 51}, "invalid_library_reserved_items"),
        ({"printing_pages": 501}, "invalid_library_printing_pages"),
        ({"purpose": "meeting"}, "library_meeting_needs_group_room"),
        ({"readers": 10, "desks_used": 9}, "library_desks_exceed_room"),
        ({"readers": 8, "desks_used": 8, "outlets_used": 7}, "library_outlets_exceed_room"),
        ({"reserved_items": 50}, "library_reserved_items_exceed_collection"),
    ]
    # collection is 400, so shrink the last case through a small room instead
    make_room(
        seeded, code="LIB3", kind="children", capacity=6, desks=4, outlets=2, collection_items=10
    )
    for overrides, code in cases[:-1]:
        with pytest.raises(MoorwiseError) as exc:
            book(seeded, "2027-03-01T09:00", "2027-03-01T10:00", **overrides)  # type: ignore[arg-type]
        assert exc.value.code == code, overrides
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T09:00",
            "2027-03-01T10:00",
            room_id=3,
            readers=2,
            desks_used=2,
            reserved_items=11,
        )
    assert exc.value.code == "library_reserved_items_exceed_collection"
    meeting = book(seeded, "2027-03-01T09:00", "2027-03-01T10:00", room_id=2, purpose="meeting")
    assert meeting["purpose"] == "meeting"
    assert len(library.list_bookings(seeded)) == 1


def test_invoice_once_printing_line_deposit_and_report(seeded: sqlite3.Connection) -> None:
    make_room(seeded)
    book(seeded, "2027-03-01T09:00", "2027-03-01T11:30")
    with pytest.raises(MoorwiseError) as exc:
        library.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    assert exc.value.code == "library_booking_not_completed"
    library.transition_booking(seeded, ACTOR, 1, "completed")
    invoice = library.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    # 2.5 hours -> 3 started hours x 900 + 20 pages x 15 = 3000
    assert invoice["total_cents"] == 3000
    lines = invoice["lines"]
    assert isinstance(lines, list) and len(lines) == 2
    assert lines[1]["description"] == "Printing"
    with pytest.raises(MoorwiseError) as exc:
        library.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    assert exc.value.code == "library_booking_already_invoiced"
    settled = library.settle_deposit(seeded, ACTOR, 1, "forfeited")
    assert settled["deposit_status"] == "forfeited"
    report = library.library_report(seeded)
    assert report["rooms"] == 1
    assert report["rooms_by_kind"] == {"silent": 1, "group": 0, "children": 0}
    assert report["desks"] == 8 and report["collection_items"] == 400
    assert report["readers"] == 4 and report["printing_pages"] == 20
    assert report["bookings_by_purpose"]["study"] == 1  # type: ignore[index]
    assert report["deposits_forfeited_cents"] == 2000
    assert report["revenue_by_month"] == [{"month": "2027-03", "revenue_cents": 3000}]


def test_cancelled_deposit_rules_and_no_printing_line(seeded: sqlite3.Connection) -> None:
    make_room(seeded)
    book(seeded, "2027-03-01T09:00", "2027-03-01T10:00", printing_pages=0)
    library.transition_booking(seeded, ACTOR, 1, "cancelled")
    with pytest.raises(MoorwiseError) as exc:
        library.settle_deposit(seeded, ACTOR, 1, "forfeited")
    assert exc.value.code == "library_deposit_forfeit_needs_completed"
    assert library.settle_deposit(seeded, ACTOR, 1, "returned")["deposit_status"] == "returned"
    with pytest.raises(MoorwiseError) as exc:
        library.settle_deposit(seeded, ACTOR, 1, "returned")
    assert exc.value.code == "library_deposit_already_settled"
    book(seeded, "2027-03-01T09:00", "2027-03-01T10:00", printing_pages=0)
    library.transition_booking(seeded, ACTOR, 2, "completed")
    invoice = library.invoice_booking(seeded, ACTOR, booking_id=2, due_date="2027-03-15")
    assert invoice["total_cents"] == 900
    assert len(invoice["lines"]) == 1  # type: ignore[arg-type]


def test_room_status_guard(seeded: sqlite3.Connection) -> None:
    make_room(seeded)
    book(seeded, "2999-03-01T09:00", "2999-03-01T10:00")
    with pytest.raises(MoorwiseError) as exc:
        library.set_room_status(seeded, ACTOR, 1, "maintenance", now=datetime(2999, 3, 1, 8, 0))
    assert exc.value.code == "library_room_has_future_bookings"
    library.transition_booking(seeded, ACTOR, 1, "cancelled")
    room = library.set_room_status(seeded, ACTOR, 1, "maintenance", now=datetime(2999, 3, 1, 8, 0))
    assert room["status"] == "maintenance"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2999-03-02T09:00", "2999-03-02T10:00")
    assert exc.value.code == "library_room_not_available"
