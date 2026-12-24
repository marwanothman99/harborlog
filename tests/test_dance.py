import sqlite3

import pytest

from harborlog import dance
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def make_studio(
    conn: sqlite3.Connection,
    code: str = "DAN1",
    kind: str = "ballet",
    capacity: int = 16,
    floor: str = "sprung",
    barre_places: int = 12,
    mirrors: int = 6,
) -> dict[str, object]:
    return dance.create_studio(
        conn,
        ACTOR,
        code=code,
        name="Harbour dance studio",
        kind=kind,
        capacity=capacity,
        floor=floor,
        barre_places=barre_places,
        mirrors=mirrors,
        hourly_cents=2500,
        deposit_cents=4000,
        shoe_cents=300,
    )


def book(
    conn: sqlite3.Connection,
    starts: str,
    ends: str,
    dancers: int = 6,
    studio_id: int = 1,
    style: str = "pointe",
    level: str = "advanced",
    instructor: str = "Alex Rivers",
    barre_used: int = 6,
    shoes_used: int = 4,
) -> dict[str, object]:
    return dance.book_studio(
        conn,
        ACTOR,
        studio_id=studio_id,
        customer_id=1,
        starts_at=starts,
        ends_at=ends,
        dancers=dancers,
        style=style,
        level=level,
        instructor=instructor,
        barre_used=barre_used,
        shoes_used=shoes_used,
    )


def test_studio_crud(seeded: sqlite3.Connection) -> None:
    studio = make_studio(seeded)
    assert studio["code"] == "DAN1"
    assert dance.get_studio(seeded, 1)["kind"] == "ballet"
    make_studio(seeded, code="DAN2", kind="ballroom", floor="parquet", barre_places=0)
    assert [row["code"] for row in dance.list_studios(seeded, kind="ballet")] == ["DAN1"]
    assert len(dance.list_studios(seeded)) == 2
    with pytest.raises(MoorwiseError) as exc:
        make_studio(seeded)
    assert exc.value.code == "duplicate_dance_code"


def test_studio_validation(seeded: sqlite3.Connection) -> None:
    cases = [
        ({"kind": "tap"}, "invalid_choice"),
        ({"floor": "concrete"}, "invalid_choice"),
        ({"barre_places": 17}, "invalid_dance_barre_places"),
        ({"barre_places": True}, "invalid_dance_barre_places"),
        ({"mirrors": 41}, "invalid_dance_mirrors"),
        ({"barre_places": 0}, "dance_ballet_studio_needs_barre"),
        ({"floor": "parquet"}, "dance_ballet_needs_sprung_or_marley"),
        (
            {"kind": "ballroom", "floor": "marley", "barre_places": 0},
            "dance_ballroom_needs_parquet",
        ),
        ({"kind": "street", "floor": "parquet"}, "dance_street_needs_sprung_or_marley"),
    ]
    for overrides, code in cases:
        with pytest.raises(MoorwiseError) as exc:
            make_studio(seeded, **overrides)  # type: ignore[arg-type]
        assert exc.value.code == code
    assert dance.list_studios(seeded) == []


def test_booking_gates(seeded: sqlite3.Connection) -> None:
    make_studio(seeded)
    make_studio(seeded, code="DAN2", kind="ballroom", floor="parquet", barre_places=0)
    cases = [
        ({"dancers": 17, "barre_used": 17}, "guests_exceed_capacity"),
        ({"barre_used": 7}, "invalid_dance_barre_used"),
        ({"shoes_used": 7}, "invalid_dance_shoes_used"),
        ({"style": "tap"}, "invalid_choice"),
        ({"level": "expert"}, "invalid_choice"),
        ({"instructor": "x" * 121}, "invalid_dance_instructor"),
        ({"level": "intermediate"}, "dance_pointe_needs_advanced"),
        ({"instructor": ""}, "dance_advanced_needs_instructor"),
        ({"barre_used": 5}, "dance_pointe_needs_each_dancer_at_barre"),
        ({"style": "ballroom", "level": "beginner", "barre_used": 0}, "dance_style_mismatch"),
        (
            {"dancers": 14, "barre_used": 14, "style": "ballet"},
            "dance_barre_exceeds_studio",
        ),
    ]
    for overrides, code in cases:
        with pytest.raises(MoorwiseError) as exc:
            book(seeded, "2027-03-01T07:00", "2027-03-01T08:00", **overrides)  # type: ignore[arg-type]
        assert exc.value.code == code, overrides
    assert dance.list_bookings(seeded) == []


def test_overlap_and_duration(seeded: sqlite3.Connection) -> None:
    make_studio(seeded)
    book(seeded, "2027-03-01T07:00", "2027-03-01T08:30")
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T08:00", "2027-03-01T09:00")
    assert exc.value.code == "dance_studio_occupied"
    adjacent = book(seeded, "2027-03-01T08:30", "2027-03-01T09:30")
    assert adjacent["id"] == 2
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-02T07:00", "2027-03-02T10:01")
    assert exc.value.code == "dance_booking_too_long"
    exact = book(seeded, "2027-03-02T07:00", "2027-03-02T10:00")
    assert exact["id"] == 3


def test_invoice_and_report(seeded: sqlite3.Connection) -> None:
    make_studio(seeded)
    booking = book(seeded, "2027-03-01T07:00", "2027-03-01T08:30")
    with pytest.raises(MoorwiseError) as exc:
        dance.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    assert exc.value.code == "dance_booking_not_completed"
    dance.transition_booking(seeded, ACTOR, 1, "completed")
    invoice = dance.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    # 1.5h bills 2 started hours: 2 x 2500 + 4 shoes x 300 = 6200.
    assert invoice["total_cents"] == 6200
    assert len(invoice["lines"]) == 2  # type: ignore[arg-type]
    with pytest.raises(MoorwiseError) as exc:
        dance.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    assert exc.value.code == "dance_booking_already_invoiced"
    settled = dance.settle_deposit(seeded, ACTOR, 1, "forfeited")
    assert settled["deposit_status"] == "forfeited"
    with pytest.raises(MoorwiseError) as exc:
        dance.settle_deposit(seeded, ACTOR, 1, "returned")
    assert exc.value.code == "dance_deposit_already_settled"
    assert booking["deposit_cents"] == 4000
    report = dance.dance_report(seeded)
    assert report["studios"] == 1
    assert report["dancers"] == 6
    assert report["shoes_used"] == 4
    assert report["bookings_by_style"]["pointe"] == 1  # type: ignore[index]


def test_cancelled_deposit_and_no_shoes(seeded: sqlite3.Connection) -> None:
    make_studio(seeded, kind="contemporary", floor="marley", barre_places=0)
    book(
        seeded,
        "2027-03-01T07:00",
        "2027-03-01T08:00",
        style="contemporary",
        level="beginner",
        instructor="",
        barre_used=0,
        shoes_used=0,
    )
    book(
        seeded,
        "2027-03-01T09:00",
        "2027-03-01T10:00",
        style="contemporary",
        level="beginner",
        instructor="",
        barre_used=0,
        shoes_used=0,
    )
    dance.transition_booking(seeded, ACTOR, 2, "cancelled")
    with pytest.raises(MoorwiseError) as exc:
        dance.settle_deposit(seeded, ACTOR, 2, "forfeited")
    assert exc.value.code == "dance_deposit_forfeit_needs_completed"
    assert dance.settle_deposit(seeded, ACTOR, 2, "returned")["deposit_status"] == "returned"
    dance.transition_booking(seeded, ACTOR, 1, "completed")
    invoice = dance.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    assert invoice["total_cents"] == 2500
    assert len(invoice["lines"]) == 1  # type: ignore[arg-type]


def test_studio_status_guard(seeded: sqlite3.Connection) -> None:
    make_studio(seeded)
    book(seeded, "2999-03-01T07:00", "2999-03-01T08:00")
    with pytest.raises(MoorwiseError) as exc:
        dance.set_studio_status(seeded, ACTOR, 1, "maintenance")
    assert exc.value.code == "dance_studio_has_future_bookings"
    dance.transition_booking(seeded, ACTOR, 1, "cancelled")
    assert dance.set_studio_status(seeded, ACTOR, 1, "maintenance")["status"] == "maintenance"
