import sqlite3

import pytest

from harborlog import pilates
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def make_studio(
    conn: sqlite3.Connection,
    code: str = "PIL1",
    kind: str = "mixed",
    capacity: int = 12,
    reformers: int = 8,
    chairs: int = 6,
    barrels: int = 4,
) -> dict[str, object]:
    return pilates.create_studio(
        conn,
        ACTOR,
        code=code,
        name="Harbour pilates studio",
        kind=kind,
        capacity=capacity,
        reformers=reformers,
        chairs=chairs,
        barrels=barrels,
        hourly_cents=3000,
        deposit_cents=5000,
        reformer_cents=400,
    )


def book(
    conn: sqlite3.Connection,
    starts: str,
    ends: str,
    participants: int = 6,
    studio_id: int = 1,
    focus: str = "reformer",
    level: str = "intermediate",
    instructor: str = "Alex Rivers",
    reformers_used: int = 6,
    chairs_used: int = 0,
    barrels_used: int = 0,
) -> dict[str, object]:
    return pilates.book_studio(
        conn,
        ACTOR,
        studio_id=studio_id,
        customer_id=1,
        starts_at=starts,
        ends_at=ends,
        participants=participants,
        focus=focus,
        level=level,
        instructor=instructor,
        reformers_used=reformers_used,
        chairs_used=chairs_used,
        barrels_used=barrels_used,
    )


def test_studio_crud_and_duplicate_code(seeded: sqlite3.Connection) -> None:
    studio = make_studio(seeded)
    assert studio["kind"] == "mixed"
    assert studio["reformers"] == 8
    assert pilates.get_studio(seeded, 1)["code"] == "PIL1"
    make_studio(seeded, code="PIL2", kind="mat", reformers=0, chairs=0, barrels=0)
    assert [s["code"] for s in pilates.list_studios(seeded, kind="mat")] == ["PIL2"]
    with pytest.raises(MoorwiseError) as exc:
        make_studio(seeded)
    assert exc.value.code == "duplicate_pilates_code"


def test_studio_validation(seeded: sqlite3.Connection) -> None:
    for kwargs, code in [
        ({"kind": "aerial"}, "invalid_choice"),
        ({"reformers": 13}, "invalid_pilates_reformers"),
        ({"chairs": -1}, "invalid_pilates_chairs"),
        ({"barrels": True}, "invalid_pilates_barrels"),
        ({"capacity": 0}, "not_positive"),
        # A mat studio carrying apparatus is refused whole.
        ({"kind": "mat"}, "pilates_mat_studio_has_apparatus"),
        (
            {"kind": "reformer", "reformers": 0, "chairs": 0, "barrels": 0},
            "pilates_reformer_studio_needs_reformers",
        ),
        # Mixed needs reformers plus chairs or barrels.
        (
            {"kind": "mixed", "chairs": 0, "barrels": 0},
            "pilates_mixed_studio_needs_apparatus",
        ),
        (
            {"kind": "mixed", "reformers": 0},
            "pilates_mixed_studio_needs_apparatus",
        ),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            make_studio(seeded, **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code
    # Each kind at its boundary is allowed.
    make_studio(seeded, code="PIL1", kind="mat", reformers=0, chairs=0, barrels=0)
    make_studio(seeded, code="PIL2", kind="reformer", reformers=1, chairs=0, barrels=0)
    make_studio(seeded, code="PIL3", kind="mixed", reformers=1, chairs=0, barrels=1)


def test_booking_gates(seeded: sqlite3.Connection) -> None:
    make_studio(seeded)
    make_studio(seeded, code="PIL2", kind="mat", reformers=0, chairs=0, barrels=0)
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T07:00",
            "2027-03-01T08:00",
            participants=13,
            focus="mat",
            reformers_used=0,
        )
    assert exc.value.code == "guests_exceed_capacity"
    # A reformer class in the mat studio has no reformers to use.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T07:00", "2027-03-01T08:00", studio_id=2)
    assert exc.value.code == "pilates_reformers_exceed_studio"
    assert pilates.list_bookings(seeded) == []
    # Every participant goes on the focus apparatus.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T07:00", "2027-03-01T08:00", reformers_used=5)
    assert exc.value.code == "pilates_reformer_focus_needs_each_participant"
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T07:00",
            "2027-03-01T08:00",
            focus="chair",
            reformers_used=0,
            chairs_used=5,
        )
    assert exc.value.code == "pilates_chair_focus_needs_each_participant"
    # A mat class uses no apparatus at all.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T07:00", "2027-03-01T08:00", focus="mat", reformers_used=1)
    assert exc.value.code == "pilates_mat_focus_uses_no_apparatus"
    # Apparatus beyond the studio inventory is refused whole.
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T07:00",
            "2027-03-01T08:00",
            participants=9,
            reformers_used=9,
        )
    assert exc.value.code == "pilates_reformers_exceed_studio"
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T07:00",
            "2027-03-01T08:00",
            participants=7,
            focus="chair",
            reformers_used=0,
            chairs_used=7,
        )
    assert exc.value.code == "pilates_chairs_exceed_studio"
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T07:00",
            "2027-03-01T08:00",
            participants=5,
            focus="barrel",
            reformers_used=0,
            barrels_used=5,
        )
    assert exc.value.code == "pilates_barrels_exceed_studio"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T07:00", "2027-03-01T08:00", participants=4, reformers_used=5)
    assert exc.value.code == "invalid_pilates_reformers_used"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T07:00", "2027-03-01T08:00", focus="cadillac")
    assert exc.value.code == "invalid_choice"
    # An advanced class must name its instructor.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T07:00", "2027-03-01T08:00", level="advanced", instructor="  ")
    assert exc.value.code == "pilates_advanced_needs_instructor"
    # Exactly at capacity of reformers is allowed.
    booking = book(seeded, "2027-03-01T07:00", "2027-03-01T08:00", participants=8, reformers_used=8)
    assert booking["guests"] == 8
    assert booking["focus"] == "reformer"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T07:30", "2027-03-01T08:30")
    assert exc.value.code == "pilates_studio_occupied"
    # Adjacent window does not clash.
    book(seeded, "2027-03-01T08:00", "2027-03-01T09:00")
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-02T07:00", "2027-03-02T09:01")
    assert exc.value.code == "pilates_booking_too_long"
    # Exactly two hours is allowed.
    book(seeded, "2027-03-02T07:00", "2027-03-02T09:00")


def test_invoice_deposit_and_report(seeded: sqlite3.Connection) -> None:
    make_studio(seeded)
    booking = book(seeded, "2027-03-01T07:00", "2027-03-01T08:30")
    assert booking["reformer_cents"] == 400
    pilates.transition_booking(seeded, ACTOR, 1, "completed")
    invoice = pilates.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    # 1.5h bills 2 started hours at 3000 plus 6 reformers at 400.
    assert invoice["total_cents"] == 8400
    with pytest.raises(MoorwiseError) as exc:
        pilates.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    assert exc.value.code == "pilates_booking_already_invoiced"
    pilates.settle_deposit(seeded, ACTOR, 1, "forfeited")
    report = pilates.pilates_report(seeded)
    assert report["studios"] == 1
    assert report["studios_by_kind"] == {"mat": 0, "reformer": 0, "mixed": 1}
    assert report["reformers"] == 8
    assert report["chairs"] == 6
    assert report["barrels"] == 4
    assert report["participants"] == 6
    assert report["reformers_used"] == 6
    assert report["bookings_by_focus"]["reformer"] == 1  # type: ignore[index]
    assert report["bookings_by_level"]["intermediate"] == 1  # type: ignore[index]
    assert report["deposits_forfeited_cents"] == 5000


def test_cancelled_deposit_rules(seeded: sqlite3.Connection) -> None:
    make_studio(seeded)
    book(
        seeded,
        "2027-03-01T07:00",
        "2027-03-01T08:00",
        participants=5,
        focus="mat",
        reformers_used=0,
    )
    pilates.transition_booking(seeded, ACTOR, 1, "cancelled")
    with pytest.raises(MoorwiseError) as exc:
        pilates.settle_deposit(seeded, ACTOR, 1, "forfeited")
    assert exc.value.code == "pilates_deposit_forfeit_needs_completed"
    pilates.settle_deposit(seeded, ACTOR, 1, "returned")
    with pytest.raises(MoorwiseError) as exc:
        pilates.settle_deposit(seeded, ACTOR, 1, "returned")
    assert exc.value.code == "pilates_deposit_already_settled"
    # The cancelled window is free again, and a mat class invoices
    # as a single hourly line.
    book(
        seeded,
        "2027-03-01T07:00",
        "2027-03-01T08:00",
        participants=5,
        focus="mat",
        reformers_used=0,
    )
    pilates.transition_booking(seeded, ACTOR, 2, "completed")
    invoice = pilates.invoice_booking(seeded, ACTOR, booking_id=2, due_date="2027-03-15")
    assert invoice["total_cents"] == 3000


def test_studio_status_guard(seeded: sqlite3.Connection) -> None:
    make_studio(seeded)
    book(seeded, "2999-03-01T07:00", "2999-03-01T08:00")
    with pytest.raises(MoorwiseError) as exc:
        pilates.set_studio_status(seeded, ACTOR, 1, "maintenance")
    assert exc.value.code == "pilates_studio_has_future_bookings"
    pilates.transition_booking(seeded, ACTOR, 1, "cancelled")
    assert pilates.set_studio_status(seeded, ACTOR, 1, "maintenance")["status"] == "maintenance"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2999-03-02T07:00", "2999-03-02T08:00")
    assert exc.value.code == "pilates_studio_not_available"
