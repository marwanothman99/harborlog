import sqlite3

import pytest

from harborlog import fencing
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def make_hall(
    conn: sqlite3.Connection,
    code: str = "FE1",
    kind: str = "mixed",
    capacity: int = 12,
    pistes: int = 6,
    floor: str = "metal",
    electric: bool = True,
    scoring_boxes: int = 6,
    mask_sets: int = 12,
    jacket_sets: int = 12,
    weapon_sets: int = 12,
) -> dict[str, object]:
    return fencing.create_hall(
        conn,
        ACTOR,
        code=code,
        name="Harbour fencing hall",
        kind=kind,
        capacity=capacity,
        pistes=pistes,
        floor=floor,
        electric=electric,
        scoring_boxes=scoring_boxes,
        mask_sets=mask_sets,
        jacket_sets=jacket_sets,
        weapon_sets=weapon_sets,
        hourly_cents=3200,
        deposit_cents=6000,
        mask_cents=300,
        jacket_cents=500,
        weapon_cents=700,
    )


def book(
    conn: sqlite3.Connection,
    starts: str,
    ends: str,
    fencers: int = 8,
    hall_id: int = 1,
    weapon: str = "epee",
    format: str = "tournament",
    level: str = "intermediate",
    coach: str = "Sam Coach",
    youngest_age: int = 14,
    pistes_used: int = 4,
    scoring_boxes_used: int = 4,
    masks_used: int = 8,
    jackets_used: int = 8,
    weapons_used: int = 8,
) -> dict[str, object]:
    return fencing.book_hall(
        conn,
        ACTOR,
        hall_id=hall_id,
        customer_id=1,
        starts_at=starts,
        ends_at=ends,
        fencers=fencers,
        weapon=weapon,
        format=format,
        level=level,
        coach=coach,
        youngest_age=youngest_age,
        pistes_used=pistes_used,
        scoring_boxes_used=scoring_boxes_used,
        masks_used=masks_used,
        jackets_used=jackets_used,
        weapons_used=weapons_used,
    )


def test_hall_crud_and_duplicate_code(seeded: sqlite3.Connection) -> None:
    hall = make_hall(seeded)
    assert hall["kind"] == "mixed"
    assert hall["pistes"] == 6
    assert hall["electric"] == 1
    assert fencing.get_hall(seeded, 1)["code"] == "FE1"
    make_hall(
        seeded,
        code="FE2",
        kind="foil",
        capacity=4,
        pistes=2,
        scoring_boxes=2,
        mask_sets=4,
        jacket_sets=4,
        weapon_sets=4,
    )
    assert [h["code"] for h in fencing.list_halls(seeded, kind="foil")] == ["FE2"]
    with pytest.raises(MoorwiseError) as exc:
        make_hall(seeded)
    assert exc.value.code == "duplicate_fencing_code"


def test_hall_validation(seeded: sqlite3.Connection) -> None:
    for kwargs, code in [
        ({"kind": "longsword"}, "invalid_choice"),
        ({"floor": "concrete"}, "invalid_choice"),
        ({"capacity": 0}, "not_positive"),
        ({"pistes": 0}, "invalid_fencing_pistes"),
        ({"pistes": 13}, "invalid_fencing_pistes"),
        ({"pistes": True}, "invalid_fencing_pistes"),
        # Two fencers share a piste: six pistes pair up twelve.
        ({"capacity": 13}, "fencing_capacity_exceeds_pistes"),
        ({"electric": 1}, "invalid_fencing_electric"),
        ({"scoring_boxes": 7}, "invalid_fencing_scoring_boxes"),
        # A scoring box reads the electric piste.
        ({"electric": False}, "fencing_scoring_boxes_need_electric"),
        ({"mask_sets": 13}, "invalid_fencing_mask_sets"),
        ({"jacket_sets": True}, "invalid_fencing_jacket_sets"),
        ({"weapon_sets": 13}, "invalid_fencing_weapon_sets"),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            make_hall(seeded, **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code
    # Boundaries are allowed: capacity exactly two per piste, and
    # a non-electric hall with no scoring boxes.
    hall = make_hall(seeded, electric=False, scoring_boxes=0)
    assert hall["capacity"] == 12
    assert hall["electric"] == 0


def test_booking_gates(seeded: sqlite3.Connection) -> None:
    make_hall(seeded)
    make_hall(
        seeded,
        code="FE2",
        kind="foil",
        capacity=4,
        pistes=2,
        scoring_boxes=2,
        mask_sets=4,
        jacket_sets=4,
        weapon_sets=4,
    )
    make_hall(
        seeded,
        code="FE3",
        kind="mixed",
        capacity=4,
        pistes=2,
        electric=False,
        scoring_boxes=0,
        mask_sets=1,
        jacket_sets=1,
        weapon_sets=1,
    )
    for kwargs, code in [
        ({"weapon": "longsword"}, "invalid_choice"),
        ({"format": "duel"}, "invalid_choice"),
        ({"level": "master"}, "invalid_choice"),
        ({"format": "lesson", "coach": ""}, "fencing_format_needs_coach"),
        ({"coach": ""}, "fencing_format_needs_coach"),
        ({"coach": "x" * 121}, "invalid_fencing_coach"),
        ({"level": "advanced", "coach": ""}, "fencing_format_needs_coach"),
        (
            {"format": "training", "level": "advanced", "coach": ""},
            "fencing_advanced_needs_instructor",
        ),
        ({"format": "bout", "fencers": 3}, "fencing_bout_needs_two_fencers"),
        ({"fencers": 3}, "fencing_tournament_needs_field"),
        ({"youngest_age": 121}, "invalid_fencing_youngest_age"),
        ({"youngest_age": 6}, "fencing_youngest_too_young"),
        ({"weapon": "sabre", "youngest_age": 9}, "fencing_sabre_youngest_too_young"),
        ({"pistes_used": 0}, "invalid_fencing_pistes_used"),
        ({"pistes_used": 13}, "invalid_fencing_pistes_used"),
        # Eight fencers pair up on four pistes, not three.
        ({"pistes_used": 3, "scoring_boxes_used": 3}, "fencing_not_enough_pistes"),
        (
            {
                "fencers": 4,
                "pistes_used": 1,
                "scoring_boxes_used": 1,
                "masks_used": 4,
                "jackets_used": 4,
                "weapons_used": 4,
            },
            "fencing_not_enough_pistes",
        ),
        ({"scoring_boxes_used": 5}, "invalid_fencing_scoring_boxes_used"),
        ({"masks_used": 9}, "invalid_fencing_masks_used"),
        ({"jackets_used": 9}, "invalid_fencing_jackets_used"),
        ({"weapons_used": 9}, "invalid_fencing_weapons_used"),
        (
            {
                "format": "bout",
                "fencers": 2,
                "pistes_used": 1,
                "scoring_boxes_used": 1,
                "masks_used": 1,
                "jackets_used": 2,
                "weapons_used": 2,
            },
            "fencing_bout_needs_masks_and_jackets",
        ),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            book(seeded, "2027-03-01T17:00", "2027-03-01T19:00", **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code
    assert fencing.list_bookings(seeded) == []
    # A foil hall does not fence epee.
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T17:00",
            "2027-03-01T18:00",
            hall_id=2,
            fencers=2,
            format="training",
            pistes_used=1,
            scoring_boxes_used=1,
            masks_used=2,
            jackets_used=2,
            weapons_used=2,
        )
    assert exc.value.code == "fencing_weapon_not_in_hall"
    # A bout is fenced electric.
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T17:00",
            "2027-03-01T18:00",
            hall_id=3,
            fencers=2,
            format="bout",
            pistes_used=1,
            scoring_boxes_used=0,
            masks_used=2,
            jackets_used=2,
            weapons_used=2,
        )
    assert exc.value.code == "fencing_bout_needs_electric"
    # Inventory gates: pistes, boxes, masks, jackets, weapons.
    for kwargs, code in [
        (
            {
                "fencers": 4,
                "pistes_used": 3,
                "scoring_boxes_used": 0,
                "masks_used": 1,
                "jackets_used": 1,
                "weapons_used": 1,
            },
            "fencing_pistes_exceed_hall",
        ),
        (
            {
                "fencers": 4,
                "pistes_used": 2,
                "scoring_boxes_used": 0,
                "masks_used": 2,
                "jackets_used": 1,
                "weapons_used": 1,
            },
            "fencing_masks_exceed_hall",
        ),
        (
            {
                "fencers": 4,
                "pistes_used": 2,
                "scoring_boxes_used": 0,
                "masks_used": 1,
                "jackets_used": 2,
                "weapons_used": 1,
            },
            "fencing_jackets_exceed_hall",
        ),
        (
            {
                "fencers": 4,
                "pistes_used": 2,
                "scoring_boxes_used": 0,
                "masks_used": 1,
                "jackets_used": 1,
                "weapons_used": 2,
            },
            "fencing_weapons_exceed_hall",
        ),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            book(
                seeded,
                "2027-03-01T17:00",
                "2027-03-01T19:00",
                hall_id=3,
                **kwargs,  # type: ignore[arg-type]
            )
        assert exc.value.code == code
    # Scoring boxes beyond the hall's, on a hall that has some.
    make_hall(seeded, code="FE4", capacity=12, pistes=6, scoring_boxes=2)
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T19:00", hall_id=4)
    assert exc.value.code == "fencing_scoring_boxes_exceed_hall"
    # Over capacity is refused whole.
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T17:00",
            "2027-03-01T19:00",
            hall_id=2,
            weapon="foil",
            fencers=6,
            pistes_used=3,
            scoring_boxes_used=2,
            masks_used=6,
            jackets_used=6,
            weapons_used=6,
        )
    assert exc.value.code == "guests_exceed_capacity"
    # The tournament itself, then overlap and adjacency.
    booking = book(seeded, "2027-03-01T17:00", "2027-03-01T19:00")
    assert booking["guests"] == 8
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T18:00", "2027-03-01T20:00")
    assert exc.value.code == "fencing_hall_occupied"
    book(
        seeded,
        "2027-03-01T19:00",
        "2027-03-01T20:00",
        fencers=2,
        format="bout",
        pistes_used=1,
        scoring_boxes_used=1,
        masks_used=2,
        jackets_used=2,
        weapons_used=2,
    )
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-02T17:00", "2027-03-02T21:01")
    assert exc.value.code == "fencing_booking_too_long"
    # Exactly four hours is allowed; sabre at exactly ten is too.
    book(seeded, "2027-03-02T17:00", "2027-03-02T21:00", weapon="sabre", youngest_age=10)


def test_invoice_deposit_and_report(seeded: sqlite3.Connection) -> None:
    make_hall(seeded)
    booking = book(seeded, "2027-03-01T17:00", "2027-03-01T18:30")
    assert booking["mask_cents"] == 300
    assert booking["jacket_cents"] == 500
    assert booking["weapon_cents"] == 700
    fencing.transition_booking(seeded, ACTOR, 1, "completed")
    invoice = fencing.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    # 1.5h bills 2 started hours at 3200, 8 masks at 300,
    # 8 jackets at 500, 8 weapons at 700.
    assert invoice["total_cents"] == 6400 + 2400 + 4000 + 5600
    with pytest.raises(MoorwiseError) as exc:
        fencing.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    assert exc.value.code == "fencing_booking_already_invoiced"
    fencing.settle_deposit(seeded, ACTOR, 1, "forfeited")
    report = fencing.fencing_report(seeded)
    assert report["halls"] == 1
    assert report["halls_by_kind"] == {"foil": 0, "epee": 0, "sabre": 0, "mixed": 1}
    assert report["halls_by_floor"] == {"sprung": 0, "metal": 1, "vinyl": 0}
    assert report["electric_halls"] == 1
    assert report["pistes"] == 6
    assert report["scoring_boxes"] == 6
    assert report["mask_sets"] == 12
    assert report["jacket_sets"] == 12
    assert report["weapon_sets"] == 12
    assert report["fencers"] == 8
    assert report["pistes_used"] == 4
    assert report["scoring_boxes_used"] == 4
    assert report["masks_used"] == 8
    assert report["jackets_used"] == 8
    assert report["weapons_used"] == 8
    assert report["bookings_by_weapon"] == {"foil": 0, "epee": 1, "sabre": 0}
    assert report["bookings_by_format"] == {
        "bout": 0,
        "lesson": 0,
        "training": 0,
        "tournament": 1,
    }
    assert report["bookings_by_level"] == {
        "beginner": 0,
        "intermediate": 1,
        "advanced": 0,
        "all-levels": 0,
    }
    assert report["deposits_forfeited_cents"] == 6000


def test_cancelled_deposit_rules(seeded: sqlite3.Connection) -> None:
    make_hall(seeded)
    book(seeded, "2027-03-01T17:00", "2027-03-01T19:00")
    fencing.transition_booking(seeded, ACTOR, 1, "cancelled")
    with pytest.raises(MoorwiseError) as exc:
        fencing.settle_deposit(seeded, ACTOR, 1, "forfeited")
    assert exc.value.code == "fencing_deposit_forfeit_needs_completed"
    fencing.settle_deposit(seeded, ACTOR, 1, "returned")
    with pytest.raises(MoorwiseError) as exc:
        fencing.settle_deposit(seeded, ACTOR, 1, "returned")
    assert exc.value.code == "fencing_deposit_already_settled"
    # The cancelled window is free again; a hire-free lesson
    # invoices as a single hourly line.
    booking = fencing.book_hall(
        seeded,
        ACTOR,
        hall_id=1,
        customer_id=1,
        starts_at="2027-03-01T17:00",
        ends_at="2027-03-01T18:00",
        fencers=2,
        format="lesson",
        coach="Sam Coach",
        pistes_used=1,
    )
    assert booking["id"] == 2
    fencing.transition_booking(seeded, ACTOR, 2, "completed")
    invoice = fencing.invoice_booking(seeded, ACTOR, booking_id=2, due_date="2027-03-15")
    assert invoice["total_cents"] == 3200


def test_hall_status_guard(seeded: sqlite3.Connection) -> None:
    make_hall(seeded)
    book(seeded, "2999-03-01T17:00", "2999-03-01T19:00")
    with pytest.raises(MoorwiseError) as exc:
        fencing.set_hall_status(seeded, ACTOR, 1, "maintenance")
    assert exc.value.code == "fencing_hall_has_future_bookings"
    fencing.transition_booking(seeded, ACTOR, 1, "cancelled")
    assert fencing.set_hall_status(seeded, ACTOR, 1, "maintenance")["status"] == "maintenance"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2999-03-02T17:00", "2999-03-02T19:00")
    assert exc.value.code == "fencing_hall_not_available"
