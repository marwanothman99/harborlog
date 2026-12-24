import sqlite3

import pytest

from harborlog import massage
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def make_room(
    conn: sqlite3.Connection,
    code: str = "MAS1",
    kind: str = "couples",
    capacity: int = 4,
    tables: int = 2,
    showers: int = 2,
    heated_tables: bool = True,
    aromatherapy: bool = True,
    temperature_c: int = 24,
) -> dict[str, object]:
    return massage.create_room(
        conn,
        ACTOR,
        code=code,
        name="Harbour massage room",
        kind=kind,
        capacity=capacity,
        tables=tables,
        showers=showers,
        heated_tables=heated_tables,
        aromatherapy=aromatherapy,
        temperature_c=temperature_c,
        hourly_cents=6000,
        deposit_cents=5000,
        aromatherapy_cents=900,
    )


def book(
    conn: sqlite3.Connection,
    starts: str,
    ends: str,
    guests: int = 2,
    room_id: int = 1,
    treatment: str = "hot-stone",
    pressure: str = "medium",
    tables_used: int = 2,
    showers_used: int = 0,
    aromatherapy_packs: int = 0,
) -> dict[str, object]:
    return massage.book_room(
        conn,
        ACTOR,
        room_id=room_id,
        customer_id=1,
        starts_at=starts,
        ends_at=ends,
        guests=guests,
        treatment=treatment,
        pressure=pressure,
        therapist="Alex Rivers",
        tables_used=tables_used,
        showers_used=showers_used,
        aromatherapy_packs=aromatherapy_packs,
    )


def test_room_crud_and_duplicate_code(seeded: sqlite3.Connection) -> None:
    room = make_room(seeded)
    assert room["kind"] == "couples"
    assert room["heated_tables"] == 1
    assert room["aromatherapy"] == 1
    assert massage.get_room(seeded, 1)["code"] == "MAS1"
    make_room(
        seeded,
        code="MAS2",
        kind="single",
        capacity=2,
        tables=1,
        showers=1,
        heated_tables=False,
        aromatherapy=False,
    )
    assert [r["code"] for r in massage.list_rooms(seeded, kind="single")] == ["MAS2"]
    with pytest.raises(MoorwiseError) as exc:
        make_room(seeded)
    assert exc.value.code == "duplicate_massage_code"


def test_room_validation(seeded: sqlite3.Connection) -> None:
    for kwargs, code in [
        ({"kind": "garden"}, "invalid_choice"),
        ({"tables": 0}, "invalid_massage_tables"),
        ({"tables": 5}, "invalid_massage_tables"),
        ({"tables": True}, "invalid_massage_tables"),
        # A couples room carries exactly two tables.
        ({"tables": 1}, "massage_couples_room_tables"),
        ({"tables": 3}, "massage_couples_room_tables"),
        ({"kind": "single", "tables": 2}, "massage_single_room_tables"),
        ({"kind": "suite", "tables": 1}, "massage_suite_room_tables"),
        ({"showers": 5}, "invalid_massage_showers"),
        ({"heated_tables": 1}, "invalid_massage_heated_tables"),
        ({"aromatherapy": "yes"}, "invalid_massage_aromatherapy"),
        ({"temperature_c": 19}, "invalid_massage_temperature_c"),
        ({"temperature_c": 31}, "invalid_massage_temperature_c"),
        ({"capacity": 0}, "not_positive"),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            make_room(seeded, **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code
    # Range boundaries and a suite are allowed.
    make_room(seeded, code="MAS1", temperature_c=20)
    make_room(seeded, code="MAS2", kind="suite", tables=4, temperature_c=30)


def test_booking_gates(seeded: sqlite3.Connection) -> None:
    make_room(seeded)
    make_room(
        seeded,
        code="MAS2",
        kind="single",
        capacity=2,
        tables=1,
        showers=1,
        heated_tables=False,
        aromatherapy=False,
    )
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T10:00", "2027-03-01T11:00", guests=5, tables_used=2)
    assert exc.value.code == "guests_exceed_capacity"
    # Hot-stone work in the room without heated tables is refused,
    # nothing written.
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T10:00",
            "2027-03-01T11:00",
            guests=1,
            room_id=2,
            tables_used=1,
        )
    assert exc.value.code == "massage_hot_stone_needs_heated_tables"
    assert massage.list_bookings(seeded) == []
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T10:00",
            "2027-03-01T11:00",
            guests=1,
            room_id=2,
            treatment="swedish",
            tables_used=1,
            aromatherapy_packs=1,
        )
    assert exc.value.code == "massage_aromatherapy_not_offered"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T10:00", "2027-03-01T11:00", guests=3, tables_used=3)
    assert exc.value.code == "massage_tables_exceed_room"
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T10:00",
            "2027-03-01T11:00",
            guests=3,
            tables_used=2,
            showers_used=3,
        )
    assert exc.value.code == "massage_showers_exceed_room"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T10:00", "2027-03-01T11:00", guests=1, tables_used=2)
    assert exc.value.code == "invalid_massage_tables_used"
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T10:00",
            "2027-03-01T11:00",
            treatment="deep-tissue",
            pressure="medium",
        )
    assert exc.value.code == "massage_deep_tissue_needs_firm"
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T10:00",
            "2027-03-01T11:00",
            treatment="prenatal",
            pressure="firm",
        )
    assert exc.value.code == "massage_prenatal_pressure"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T10:00", "2027-03-01T11:00", treatment="shiatsu")
    assert exc.value.code == "invalid_choice"
    # Exactly at capacity, tables and showers is allowed.
    booking = book(
        seeded,
        "2027-03-01T10:00",
        "2027-03-01T11:00",
        guests=4,
        tables_used=2,
        showers_used=2,
        aromatherapy_packs=2,
    )
    assert booking["guests"] == 4
    assert booking["treatment"] == "hot-stone"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T10:30", "2027-03-01T11:30")
    assert exc.value.code == "massage_room_occupied"
    # Adjacent window does not clash.
    book(seeded, "2027-03-01T11:00", "2027-03-01T12:00")
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-02T10:00", "2027-03-02T13:01")
    assert exc.value.code == "massage_booking_too_long"
    # Exactly three hours is allowed.
    book(seeded, "2027-03-02T10:00", "2027-03-02T13:00")


def test_invoice_deposit_and_report(seeded: sqlite3.Connection) -> None:
    make_room(seeded)
    booking = book(
        seeded,
        "2027-03-01T10:00",
        "2027-03-01T11:30",
        showers_used=2,
        aromatherapy_packs=2,
    )
    assert booking["aromatherapy_cents"] == 900
    massage.transition_booking(seeded, ACTOR, 1, "completed")
    invoice = massage.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    # 1.5h bills 2 started hours at 6000 plus 2 aromatherapy packs at 900.
    assert invoice["total_cents"] == 13800
    with pytest.raises(MoorwiseError) as exc:
        massage.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    assert exc.value.code == "massage_booking_already_invoiced"
    massage.settle_deposit(seeded, ACTOR, 1, "forfeited")
    report = massage.massage_report(seeded)
    assert report["rooms"] == 1
    assert report["rooms_by_kind"] == {"single": 0, "couples": 1, "suite": 0}
    assert report["heated_table_rooms"] == 1
    assert report["aromatherapy_rooms"] == 1
    assert report["tables"] == 2
    assert report["guests"] == 2
    assert report["tables_used"] == 2
    assert report["showers_used"] == 2
    assert report["aromatherapy_packs"] == 2
    assert report["bookings_by_treatment"]["hot-stone"] == 1  # type: ignore[index]
    assert report["bookings_by_pressure"]["medium"] == 1  # type: ignore[index]
    assert report["deposits_forfeited_cents"] == 5000


def test_cancelled_deposit_rules(seeded: sqlite3.Connection) -> None:
    make_room(seeded)
    book(seeded, "2027-03-01T10:00", "2027-03-01T11:00")
    massage.transition_booking(seeded, ACTOR, 1, "cancelled")
    with pytest.raises(MoorwiseError) as exc:
        massage.settle_deposit(seeded, ACTOR, 1, "forfeited")
    assert exc.value.code == "massage_deposit_forfeit_needs_completed"
    massage.settle_deposit(seeded, ACTOR, 1, "returned")
    with pytest.raises(MoorwiseError) as exc:
        massage.settle_deposit(seeded, ACTOR, 1, "returned")
    assert exc.value.code == "massage_deposit_already_settled"
    # The cancelled window is free again, and no packs invoices one line.
    book(seeded, "2027-03-01T10:00", "2027-03-01T11:00")
    massage.transition_booking(seeded, ACTOR, 2, "completed")
    invoice = massage.invoice_booking(seeded, ACTOR, booking_id=2, due_date="2027-03-15")
    assert invoice["total_cents"] == 6000


def test_room_status_guard(seeded: sqlite3.Connection) -> None:
    make_room(seeded)
    book(seeded, "2999-03-01T10:00", "2999-03-01T11:00")
    with pytest.raises(MoorwiseError) as exc:
        massage.set_room_status(seeded, ACTOR, 1, "maintenance")
    assert exc.value.code == "massage_room_has_future_bookings"
    massage.transition_booking(seeded, ACTOR, 1, "cancelled")
    assert massage.set_room_status(seeded, ACTOR, 1, "maintenance")["status"] == "maintenance"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2999-03-02T10:00", "2999-03-02T11:00")
    assert exc.value.code == "massage_room_not_available"
