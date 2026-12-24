import sqlite3

import pytest

from harborlog import yoga
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def make_studio(
    conn: sqlite3.Connection,
    code: str = "YOG1",
    kind: str = "indoor",
    capacity: int = 16,
    mats: int = 12,
    props: int = 8,
    heated: bool = True,
    temperature_c: int = 36,
) -> dict[str, object]:
    return yoga.create_studio(
        conn,
        ACTOR,
        code=code,
        name="Harbour yoga studio",
        kind=kind,
        capacity=capacity,
        mats=mats,
        props=props,
        heated=heated,
        temperature_c=temperature_c,
        hourly_cents=2500,
        deposit_cents=4000,
        mat_cents=300,
    )


def book(
    conn: sqlite3.Connection,
    starts: str,
    ends: str,
    participants: int = 10,
    studio_id: int = 1,
    style: str = "hot",
    mats_used: int = 0,
    props_used: int = 0,
) -> dict[str, object]:
    return yoga.book_studio(
        conn,
        ACTOR,
        studio_id=studio_id,
        customer_id=1,
        starts_at=starts,
        ends_at=ends,
        participants=participants,
        style=style,
        level="intermediate",
        instructor="Alex Rivers",
        mats_used=mats_used,
        props_used=props_used,
    )


def test_studio_crud_and_duplicate_code(seeded: sqlite3.Connection) -> None:
    studio = make_studio(seeded)
    assert studio["kind"] == "indoor"
    assert studio["heated"] == 1
    assert studio["temperature_c"] == 36
    assert yoga.get_studio(seeded, 1)["code"] == "YOG1"
    make_studio(seeded, code="YOG2", kind="rooftop", heated=False, temperature_c=21)
    assert [s["code"] for s in yoga.list_studios(seeded, kind="rooftop")] == ["YOG2"]
    with pytest.raises(MoorwiseError) as exc:
        make_studio(seeded)
    assert exc.value.code == "duplicate_yoga_code"


def test_studio_validation(seeded: sqlite3.Connection) -> None:
    for kwargs, code in [
        ({"kind": "beach"}, "invalid_choice"),
        ({"mats": -1}, "invalid_yoga_mats"),
        ({"mats": 201}, "invalid_yoga_mats"),
        ({"mats": True}, "invalid_yoga_mats"),
        ({"props": 17}, "invalid_yoga_props"),
        ({"heated": 1}, "invalid_yoga_heated"),
        # A heated studio below the heated range is refused whole.
        ({"temperature_c": 29}, "invalid_yoga_temperature_c"),
        ({"temperature_c": 43}, "invalid_yoga_temperature_c"),
        # An unheated studio at a heated temperature is refused too.
        ({"heated": False, "temperature_c": 30}, "invalid_yoga_temperature_c"),
        ({"capacity": 0}, "not_positive"),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            make_studio(seeded, **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code
    # Range boundaries are allowed on both sides.
    make_studio(seeded, code="YOG1", temperature_c=30)
    make_studio(seeded, code="YOG2", heated=False, temperature_c=29)


def test_booking_gates(seeded: sqlite3.Connection) -> None:
    make_studio(seeded)
    make_studio(seeded, code="YOG2", kind="outdoor", heated=False, temperature_c=21)
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T07:00", "2027-03-01T08:00", participants=17)
    assert exc.value.code == "guests_exceed_capacity"
    # Hot yoga in the unheated studio is refused, nothing written.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T07:00", "2027-03-01T08:00", studio_id=2)
    assert exc.value.code == "yoga_hot_needs_heated_studio"
    assert yoga.list_bookings(seeded) == []
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T07:00", "2027-03-01T08:00", participants=13, mats_used=13)
    assert exc.value.code == "yoga_mats_exceed_studio"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T07:00", "2027-03-01T08:00", participants=9, props_used=9)
    assert exc.value.code == "yoga_props_exceed_studio"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T07:00", "2027-03-01T08:00", participants=4, mats_used=5)
    assert exc.value.code == "invalid_yoga_mats_used"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T07:00", "2027-03-01T08:00", style="aerial")
    assert exc.value.code == "invalid_choice"
    # Exactly at capacity, mats and props is allowed.
    booking = book(
        seeded, "2027-03-01T07:00", "2027-03-01T08:00", participants=16, mats_used=12, props_used=8
    )
    assert booking["guests"] == 16
    assert booking["style"] == "hot"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T07:30", "2027-03-01T08:30")
    assert exc.value.code == "yoga_studio_occupied"
    # Adjacent window does not clash.
    book(seeded, "2027-03-01T08:00", "2027-03-01T09:00")
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-02T07:00", "2027-03-02T10:01")
    assert exc.value.code == "yoga_booking_too_long"
    # Exactly three hours is allowed.
    book(seeded, "2027-03-02T07:00", "2027-03-02T10:00")


def test_invoice_deposit_and_report(seeded: sqlite3.Connection) -> None:
    make_studio(seeded)
    booking = book(seeded, "2027-03-01T07:00", "2027-03-01T08:30", mats_used=6, props_used=4)
    assert booking["mat_cents"] == 300
    yoga.transition_booking(seeded, ACTOR, 1, "completed")
    invoice = yoga.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    # 1.5h bills 2 started hours at 2500 plus 6 mats at 300.
    assert invoice["total_cents"] == 6800
    with pytest.raises(MoorwiseError) as exc:
        yoga.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    assert exc.value.code == "yoga_booking_already_invoiced"
    yoga.settle_deposit(seeded, ACTOR, 1, "forfeited")
    report = yoga.yoga_report(seeded)
    assert report["studios"] == 1
    assert report["studios_by_kind"] == {"indoor": 1, "outdoor": 0, "rooftop": 0}
    assert report["heated_studios"] == 1
    assert report["mats"] == 12
    assert report["participants"] == 10
    assert report["mats_used"] == 6
    assert report["props_used"] == 4
    assert report["bookings_by_style"]["hot"] == 1  # type: ignore[index]
    assert report["bookings_by_level"]["intermediate"] == 1  # type: ignore[index]
    assert report["deposits_forfeited_cents"] == 4000


def test_cancelled_deposit_rules(seeded: sqlite3.Connection) -> None:
    make_studio(seeded)
    book(seeded, "2027-03-01T07:00", "2027-03-01T08:00")
    yoga.transition_booking(seeded, ACTOR, 1, "cancelled")
    with pytest.raises(MoorwiseError) as exc:
        yoga.settle_deposit(seeded, ACTOR, 1, "forfeited")
    assert exc.value.code == "yoga_deposit_forfeit_needs_completed"
    yoga.settle_deposit(seeded, ACTOR, 1, "returned")
    with pytest.raises(MoorwiseError) as exc:
        yoga.settle_deposit(seeded, ACTOR, 1, "returned")
    assert exc.value.code == "yoga_deposit_already_settled"
    # The cancelled window is free again.
    book(seeded, "2027-03-01T07:00", "2027-03-01T08:00")


def test_studio_status_guard(seeded: sqlite3.Connection) -> None:
    make_studio(seeded)
    book(seeded, "2999-03-01T07:00", "2999-03-01T08:00")
    with pytest.raises(MoorwiseError) as exc:
        yoga.set_studio_status(seeded, ACTOR, 1, "maintenance")
    assert exc.value.code == "yoga_studio_has_future_bookings"
    yoga.transition_booking(seeded, ACTOR, 1, "cancelled")
    assert yoga.set_studio_status(seeded, ACTOR, 1, "maintenance")["status"] == "maintenance"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2999-03-02T07:00", "2999-03-02T08:00")
    assert exc.value.code == "yoga_studio_not_available"
