import sqlite3

import pytest

from harborlog import hottubs
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def make_tub(
    conn: sqlite3.Connection,
    code: str = "TUB1",
    kind: str = "cedar",
    capacity: int = 6,
    jet_seats: int = 4,
    jets: int = 24,
    volume_litres: int = 1200,
    max_temperature_c: int = 39,
    cover: str = "hard",
) -> dict[str, object]:
    return hottubs.create_tub(
        conn,
        ACTOR,
        code=code,
        name="Harbour hot tub",
        kind=kind,
        capacity=capacity,
        jet_seats=jet_seats,
        jets=jets,
        volume_litres=volume_litres,
        max_temperature_c=max_temperature_c,
        cover=cover,
        hourly_cents=3000,
        deposit_cents=5000,
        towel_cents=400,
    )


def book(
    conn: sqlite3.Connection,
    starts: str,
    ends: str,
    guests: int = 4,
    tub_id: int = 1,
    youngest_age: int = 21,
    jets_used: int = 0,
    towels: int = 0,
    temperature_c: int = 38,
) -> dict[str, object]:
    return hottubs.book_tub(
        conn,
        ACTOR,
        tub_id=tub_id,
        customer_id=1,
        starts_at=starts,
        ends_at=ends,
        guests=guests,
        youngest_age=youngest_age,
        jets_used=jets_used,
        towels=towels,
        temperature_c=temperature_c,
    )


def test_tub_crud_and_duplicate_code(seeded: sqlite3.Connection) -> None:
    tub = make_tub(seeded)
    assert tub["kind"] == "cedar"
    assert tub["jet_seats"] == 4
    assert tub["max_temperature_c"] == 39
    assert hottubs.get_tub(seeded, 1)["code"] == "TUB1"
    make_tub(seeded, code="TUB2", kind="inflatable", cover="soft")
    assert [t["code"] for t in hottubs.list_tubs(seeded, kind="inflatable")] == ["TUB2"]
    with pytest.raises(MoorwiseError) as exc:
        make_tub(seeded)
    assert exc.value.code == "duplicate_hottub_code"


def test_tub_validation(seeded: sqlite3.Connection) -> None:
    for kwargs, code in [
        ({"kind": "steel"}, "invalid_choice"),
        ({"cover": "tarp"}, "invalid_choice"),
        ({"capacity": 0}, "not_positive"),
        ({"jet_seats": 7}, "invalid_hottub_jet_seats"),
        ({"jet_seats": True}, "invalid_hottub_jet_seats"),
        # Every jet seat needs at least one jet.
        ({"jets": 3}, "invalid_hottub_jets"),
        ({"jets": 201}, "invalid_hottub_jets"),
        ({"volume_litres": 199}, "invalid_hottub_volume_litres"),
        ({"volume_litres": 10001}, "invalid_hottub_volume_litres"),
        # Six guests need at least 900 litres at 150 per guest.
        ({"volume_litres": 899}, "invalid_hottub_volume_litres"),
        ({"max_temperature_c": 31}, "invalid_hottub_max_temperature_c"),
        ({"max_temperature_c": 41}, "invalid_hottub_max_temperature_c"),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            make_tub(seeded, **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code
    # Boundaries are allowed: exactly 150 litres per guest, 40 C max.
    tub = make_tub(seeded, volume_litres=900, max_temperature_c=40)
    assert tub["volume_litres"] == 900


def test_booking_gates(seeded: sqlite3.Connection) -> None:
    make_tub(seeded)
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:00", guests=7)
    assert exc.value.code == "guests_exceed_capacity"
    # Under-fives are refused whole, nothing written.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:00", youngest_age=4)
    assert exc.value.code == "hottub_youngest_too_young"
    assert hottubs.list_bookings(seeded) == []
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:00", youngest_age=121)
    assert exc.value.code == "invalid_hottub_youngest_age"
    # The tub is limited to 39 C, so 40 C is refused whole.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:00", temperature_c=40)
    assert exc.value.code == "hottub_temperature_exceeds_tub"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:00", temperature_c=41)
    assert exc.value.code == "invalid_hottub_temperature_c"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:00", guests=6, jets_used=5)
    assert exc.value.code == "hottub_jets_exceed_tub"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:00", guests=3, jets_used=4)
    assert exc.value.code == "invalid_hottub_jets_used"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:00", guests=3, towels=4)
    assert exc.value.code == "invalid_hottub_towels"
    # Exactly at capacity, jet seats and the temperature limit.
    booking = book(
        seeded,
        "2027-03-01T17:00",
        "2027-03-01T18:00",
        guests=6,
        youngest_age=5,
        jets_used=4,
        towels=6,
        temperature_c=39,
    )
    assert booking["guests"] == 6
    assert booking["temperature_c"] == 39
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:30", "2027-03-01T18:30")
    assert exc.value.code == "hottub_tub_occupied"
    # Adjacent window does not clash.
    book(seeded, "2027-03-01T18:00", "2027-03-01T19:00")
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-02T17:00", "2027-03-02T21:01")
    assert exc.value.code == "hottub_booking_too_long"
    # Exactly four hours is allowed.
    book(seeded, "2027-03-02T17:00", "2027-03-02T21:00")


def test_invoice_deposit_and_report(seeded: sqlite3.Connection) -> None:
    make_tub(seeded)
    booking = book(seeded, "2027-03-01T17:00", "2027-03-01T18:30", jets_used=3, towels=4)
    assert booking["towel_cents"] == 400
    hottubs.transition_booking(seeded, ACTOR, 1, "completed")
    invoice = hottubs.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    # 1.5h bills 2 started hours at 3000 plus 4 towels at 400.
    assert invoice["total_cents"] == 7600
    with pytest.raises(MoorwiseError) as exc:
        hottubs.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    assert exc.value.code == "hottub_booking_already_invoiced"
    hottubs.settle_deposit(seeded, ACTOR, 1, "forfeited")
    report = hottubs.hot_tub_report(seeded)
    assert report["tubs"] == 1
    assert report["tubs_by_kind"] == {"cedar": 1, "acrylic": 0, "inflatable": 0}
    assert report["tubs_by_cover"] == {"hard": 1, "soft": 0, "none": 0}
    assert report["jet_seats"] == 4
    assert report["jets"] == 24
    assert report["volume_litres"] == 1200
    assert report["guests"] == 4
    assert report["jets_used"] == 3
    assert report["towels"] == 4
    assert report["deposits_forfeited_cents"] == 5000


def test_cancelled_deposit_rules(seeded: sqlite3.Connection) -> None:
    make_tub(seeded)
    book(seeded, "2027-03-01T17:00", "2027-03-01T18:00")
    hottubs.transition_booking(seeded, ACTOR, 1, "cancelled")
    with pytest.raises(MoorwiseError) as exc:
        hottubs.settle_deposit(seeded, ACTOR, 1, "forfeited")
    assert exc.value.code == "hottub_deposit_forfeit_needs_completed"
    hottubs.settle_deposit(seeded, ACTOR, 1, "returned")
    with pytest.raises(MoorwiseError) as exc:
        hottubs.settle_deposit(seeded, ACTOR, 1, "returned")
    assert exc.value.code == "hottub_deposit_already_settled"
    # The cancelled window is free again, and no towels means one line.
    book(seeded, "2027-03-01T17:00", "2027-03-01T18:00")
    hottubs.transition_booking(seeded, ACTOR, 2, "completed")
    invoice = hottubs.invoice_booking(seeded, ACTOR, booking_id=2, due_date="2027-03-15")
    assert invoice["total_cents"] == 3000


def test_tub_status_guard(seeded: sqlite3.Connection) -> None:
    make_tub(seeded)
    book(seeded, "2999-03-01T17:00", "2999-03-01T18:00")
    with pytest.raises(MoorwiseError) as exc:
        hottubs.set_tub_status(seeded, ACTOR, 1, "maintenance")
    assert exc.value.code == "hottub_tub_has_future_bookings"
    hottubs.transition_booking(seeded, ACTOR, 1, "cancelled")
    assert hottubs.set_tub_status(seeded, ACTOR, 1, "maintenance")["status"] == "maintenance"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2999-03-02T17:00", "2999-03-02T18:00")
    assert exc.value.code == "hottub_tub_not_available"
