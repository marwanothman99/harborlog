import sqlite3

import pytest

from harborlog.bookings import (
    book_reservation,
    list_reservations,
    transition_reservation,
)
from harborlog.contracts import create_contract, transition_contract
from harborlog.errors import ConflictError, StateError
from harborlog.registry import create_berth, create_vessel
from harborlog.waitlist import join_waitlist, waitlist_matches
from tests.conftest import ACTOR


def test_booking_quotes_with_weekly_discount(seeded: sqlite3.Connection) -> None:
    # 7 nights at 4500 = 31500, less 5% (1575) = 29925.
    booked = book_reservation(
        seeded,
        ACTOR,
        vessel_id=1,
        berth_id=1,
        start="2027-01-10",
        end="2027-01-17",
    )
    assert booked["quoted_cents"] == 29925
    assert booked["status"] == "booked"
    assert booked["berth_code"] == "A1"


def test_overlap_rejected_but_checkout_day_is_free(
    seeded: sqlite3.Connection,
) -> None:
    book_reservation(seeded, ACTOR, vessel_id=1, berth_id=1, start="2027-01-10", end="2027-01-17")
    with pytest.raises(ConflictError) as exc:
        book_reservation(
            seeded, ACTOR, vessel_id=1, berth_id=1, start="2027-01-16", end="2027-01-20"
        )
    assert exc.value.code == "berth_occupied"
    assert "reservation 1" in exc.value.message
    following = book_reservation(
        seeded,
        ACTOR,
        vessel_id=1,
        berth_id=1,
        start="2027-01-17",
        end="2027-01-19",
    )
    assert following["quoted_cents"] == 9000


def test_cancelled_reservation_frees_the_berth(seeded: sqlite3.Connection) -> None:
    book_reservation(seeded, ACTOR, vessel_id=1, berth_id=1, start="2027-01-10", end="2027-01-17")
    transition_reservation(seeded, ACTOR, 1, "cancelled")
    again = book_reservation(
        seeded, ACTOR, vessel_id=1, berth_id=1, start="2027-01-10", end="2027-01-17"
    )
    assert again["id"] == 2


def test_oversized_vessel_does_not_fit(seeded: sqlite3.Connection) -> None:
    create_vessel(
        seeded,
        ACTOR,
        customer_id=1,
        name="Big",
        registration="REG-2",
        length_cm=1151,
        beam_cm=350,
        draft_cm=180,
    )
    with pytest.raises(ConflictError) as exc:
        book_reservation(
            seeded, ACTOR, vessel_id=2, berth_id=1, start="2027-02-01", end="2027-02-03"
        )
    assert exc.value.code == "vessel_does_not_fit"


def test_insurance_must_cover_the_stay(seeded: sqlite3.Connection) -> None:
    with pytest.raises(StateError) as exc:
        book_reservation(
            seeded, ACTOR, vessel_id=1, berth_id=1, start="2027-12-30", end="2028-01-02"
        )
    assert exc.value.code == "insurance_expires_during_stay"


def test_reservation_state_machine(seeded: sqlite3.Connection) -> None:
    book_reservation(seeded, ACTOR, vessel_id=1, berth_id=1, start="2027-01-10", end="2027-01-12")
    with pytest.raises(StateError):
        transition_reservation(seeded, ACTOR, 1, "completed")
    assert transition_reservation(seeded, ACTOR, 1, "checked_in")["status"] == "checked_in"
    assert transition_reservation(seeded, ACTOR, 1, "completed")["status"] == "completed"
    with pytest.raises(StateError):
        transition_reservation(seeded, ACTOR, 1, "cancelled")


def test_active_contract_blocks_reservations(seeded: sqlite3.Connection) -> None:
    contract = create_contract(
        seeded,
        ACTOR,
        vessel_id=1,
        berth_id=1,
        start="2027-03-01",
        end="2027-09-01",
        monthly_cents=60000,
        deposit_cents=60000,
        activate=True,
    )
    assert contract["status"] == "active"
    with pytest.raises(ConflictError) as exc:
        book_reservation(
            seeded, ACTOR, vessel_id=1, berth_id=1, start="2027-04-01", end="2027-04-05"
        )
    assert "contract 1" in exc.value.message
    transition_contract(seeded, ACTOR, 1, "ended")
    booked = book_reservation(
        seeded, ACTOR, vessel_id=1, berth_id=1, start="2027-04-01", end="2027-04-05"
    )
    assert booked["status"] == "booked"


def test_draft_contract_activation_rechecks_occupancy(
    seeded: sqlite3.Connection,
) -> None:
    create_contract(
        seeded,
        ACTOR,
        vessel_id=1,
        berth_id=1,
        start="2027-03-01",
        end="2027-09-01",
        monthly_cents=60000,
    )
    book_reservation(seeded, ACTOR, vessel_id=1, berth_id=1, start="2027-04-01", end="2027-04-05")
    with pytest.raises(ConflictError):
        transition_contract(seeded, ACTOR, 1, "active")


def test_waitlist_matches_only_free_fitting_berths(
    seeded: sqlite3.Connection,
) -> None:
    create_berth(
        seeded,
        ACTOR,
        code="A2",
        pontoon="A",
        length_cm=800,
        beam_cm=300,
        draft_cm=150,
        nightly_cents=3000,
    )
    create_berth(
        seeded,
        ACTOR,
        code="B1",
        pontoon="B",
        length_cm=1500,
        beam_cm=500,
        draft_cm=300,
        nightly_cents=6000,
        has_power=True,
        has_water=True,
    )
    book_reservation(seeded, ACTOR, vessel_id=1, berth_id=1, start="2027-01-10", end="2027-01-17")
    entry = join_waitlist(
        seeded,
        ACTOR,
        vessel_id=1,
        desired_start="2027-01-10",
        desired_end="2027-01-17",
        needs_power=True,
    )
    matches = waitlist_matches(seeded, int(str(entry["id"])))
    assert [m["code"] for m in matches] == ["B1"]


def test_list_reservations_window_filter(seeded: sqlite3.Connection) -> None:
    book_reservation(seeded, ACTOR, vessel_id=1, berth_id=1, start="2027-01-10", end="2027-01-17")
    book_reservation(seeded, ACTOR, vessel_id=1, berth_id=1, start="2027-02-01", end="2027-02-03")
    january = list_reservations(seeded, from_date="2027-01-01", to_date="2027-02-01")
    assert [r["id"] for r in january] == [1]


def test_contract_activation_checks_berth_and_insurance(
    seeded: sqlite3.Connection,
) -> None:
    from harborlog.registry import set_berth_status

    contract = create_contract(
        seeded,
        ACTOR,
        vessel_id=1,
        berth_id=1,
        start="2027-03-01",
        end="2027-09-01",
        monthly_cents=60000,
    )
    set_berth_status(seeded, ACTOR, 1, "maintenance")
    with pytest.raises(StateError) as exc:
        transition_contract(seeded, ACTOR, int(str(contract["id"])), "active")
    assert exc.value.code == "berth_not_available"
    set_berth_status(seeded, ACTOR, 1, "available")
    seeded.execute("UPDATE vessels SET insurance_expiry = '2027-06-01' WHERE id = 1")
    with pytest.raises(StateError) as exc:
        transition_contract(seeded, ACTOR, int(str(contract["id"])), "active")
    assert exc.value.code == "insurance_expires_during_stay"
