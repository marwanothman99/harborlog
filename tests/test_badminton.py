import sqlite3

import pytest

from harborlog import badminton
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def make_court(
    conn: sqlite3.Connection,
    code: str = "BD1",
    kind: str = "indoor",
    surface: str = "sprung-wood",
    ceiling_cm: int = 900,
    spectator_seats: int = 80,
    air_conditioned: bool = True,
    racket_sets: int = 4,
    shoe_pairs: int = 4,
    shuttles_available: int = 12,
) -> dict[str, object]:
    return badminton.create_court(
        conn,
        ACTOR,
        code=code,
        name="Harbour badminton court",
        kind=kind,
        surface=surface,
        ceiling_cm=ceiling_cm,
        spectator_seats=spectator_seats,
        air_conditioned=air_conditioned,
        racket_sets=racket_sets,
        shoe_pairs=shoe_pairs,
        shuttles_available=shuttles_available,
        hourly_cents=2500,
        deposit_cents=4000,
        racket_cents=350,
        shuttle_cents=180,
        shoe_cents=300,
    )


def book(
    conn: sqlite3.Connection,
    starts: str,
    ends: str,
    players: int = 4,
    court_id: int = 1,
    format: str = "mixed-doubles",
    purpose: str = "match",
    scoring: str = "rally-21",
    best_of: int = 3,
    coach: str = "",
    shuttle_type: str = "feather",
    wind_knots: int = 0,
    rackets_used: int = 2,
    shuttles_used: int = 3,
    shoes_used: int = 2,
) -> dict[str, object]:
    return badminton.book_court(
        conn,
        ACTOR,
        court_id=court_id,
        customer_id=1,
        starts_at=starts,
        ends_at=ends,
        players=players,
        format=format,
        purpose=purpose,
        scoring=scoring,
        best_of=best_of,
        coach=coach,
        shuttle_type=shuttle_type,
        wind_knots=wind_knots,
        rackets_used=rackets_used,
        shuttles_used=shuttles_used,
        shoes_used=shoes_used,
    )


def test_court_crud_and_duplicate_code(seeded: sqlite3.Connection) -> None:
    court = make_court(seeded)
    assert court["kind"] == "indoor"
    assert court["ceiling_cm"] == 900
    assert court["air_conditioned"] == 1
    assert badminton.get_court(seeded, 1)["code"] == "BD1"
    make_court(
        seeded,
        code="BD2",
        kind="outdoor",
        surface="acrylic",
        ceiling_cm=0,
        spectator_seats=0,
        air_conditioned=False,
    )
    assert [c["code"] for c in badminton.list_courts(seeded, kind="outdoor")] == ["BD2"]
    with pytest.raises(MoorwiseError) as exc:
        make_court(seeded)
    assert exc.value.code == "duplicate_badminton_code"


def test_court_validation(seeded: sqlite3.Connection) -> None:
    for kwargs, code in [
        ({"kind": "covered"}, "invalid_choice"),
        ({"surface": "grass"}, "invalid_choice"),
        # Sprung wood is a hall floor.
        (
            {"kind": "outdoor", "ceiling_cm": 0, "air_conditioned": False},
            "badminton_wood_floor_needs_indoor",
        ),
        # A clear needs headroom indoors.
        ({"ceiling_cm": 759}, "invalid_badminton_ceiling_cm"),
        ({"ceiling_cm": 1501}, "invalid_badminton_ceiling_cm"),
        ({"ceiling_cm": True}, "invalid_badminton_ceiling_cm"),
        # Outdoors there is no ceiling to record.
        (
            {"kind": "outdoor", "surface": "acrylic", "air_conditioned": False},
            "invalid_badminton_ceiling_cm",
        ),
        ({"spectator_seats": 201}, "invalid_badminton_spectator_seats"),
        ({"air_conditioned": 1}, "invalid_badminton_air_conditioned"),
        (
            {
                "kind": "outdoor",
                "surface": "acrylic",
                "ceiling_cm": 0,
                "air_conditioned": True,
            },
            "badminton_air_conditioning_needs_indoor",
        ),
        ({"racket_sets": 5}, "invalid_badminton_racket_sets"),
        ({"shoe_pairs": True}, "invalid_badminton_shoe_pairs"),
        ({"shuttles_available": 25}, "invalid_badminton_shuttles_available"),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            make_court(seeded, **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code
    # Boundaries are allowed: lowest ceiling, no seats.
    court = make_court(seeded, ceiling_cm=760, spectator_seats=0)
    assert court["ceiling_cm"] == 760


def test_booking_gates(seeded: sqlite3.Connection) -> None:
    make_court(seeded)
    make_court(
        seeded,
        code="BD2",
        kind="outdoor",
        surface="acrylic",
        ceiling_cm=0,
        spectator_seats=0,
        air_conditioned=False,
    )
    # Singles is exactly two players, doubles exactly four.
    for kwargs, code in [
        ({"players": 3}, "invalid_badminton_players"),
        ({"players": 2}, "invalid_badminton_players"),
        ({"players": True}, "invalid_badminton_players"),
        ({"format": "singles", "players": 4}, "invalid_badminton_players"),
        ({"format": "triples"}, "invalid_choice"),
        ({"purpose": "tournament"}, "invalid_choice"),
        ({"scoring": "rally-11"}, "invalid_choice"),
        ({"shuttle_type": "plastic"}, "invalid_choice"),
        ({"best_of": 4}, "invalid_badminton_best_of"),
        ({"best_of": 7}, "invalid_badminton_best_of"),
        ({"purpose": "coaching"}, "badminton_coaching_needs_coach"),
        ({"coach": "x" * 121}, "invalid_badminton_coach"),
        ({"wind_knots": 61}, "invalid_badminton_wind_knots"),
        ({"shuttles_used": 0}, "invalid_badminton_shuttles_used"),
        ({"rackets_used": 5}, "invalid_badminton_rackets_used"),
        ({"shoes_used": 5}, "invalid_badminton_shoes_used"),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            book(seeded, "2027-03-01T17:00", "2027-03-01T18:00", **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code
    assert badminton.list_bookings(seeded) == []
    # Indoors there is no wind to declare.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:00", wind_knots=3)
    assert exc.value.code == "badminton_indoor_wind"
    # Feather shuttles fly indoors only.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:00", court_id=2)
    assert exc.value.code == "badminton_feather_needs_indoor"
    # Past the wind limit even nylon will not fly true.
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T17:00",
            "2027-03-01T18:00",
            court_id=2,
            shuttle_type="nylon",
            wind_knots=16,
        )
    assert exc.value.code == "badminton_wind_too_strong"
    assert badminton.list_bookings(seeded) == []
    # A best-of-five is not squeezed into under an hour.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T17:45", best_of=5)
    assert exc.value.code == "badminton_best_of_five_too_short"
    # Inventory gates: rackets, shoes, shuttles.
    make_court(seeded, code="BD3", racket_sets=1, shoe_pairs=1, shuttles_available=1)
    for kwargs, code in [
        ({"rackets_used": 2}, "badminton_rackets_exceed_court"),
        ({"rackets_used": 1, "shoes_used": 2}, "badminton_shoes_exceed_court"),
        (
            {"rackets_used": 1, "shoes_used": 1, "shuttles_used": 2},
            "badminton_shuttles_exceed_court",
        ),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            book(
                seeded,
                "2027-03-01T17:00",
                "2027-03-01T18:00",
                court_id=3,
                **kwargs,  # type: ignore[arg-type]
            )
        assert exc.value.code == code
    # Outdoor nylon at exactly the wind limit, coaching named.
    booking = book(
        seeded,
        "2027-03-01T17:00",
        "2027-03-01T18:00",
        court_id=2,
        purpose="coaching",
        coach="Sam Coach",
        shuttle_type="nylon",
        wind_knots=15,
    )
    assert booking["guests"] == 4
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T17:30",
            "2027-03-01T18:30",
            court_id=2,
            shuttle_type="nylon",
        )
    assert exc.value.code == "badminton_court_occupied"
    # Adjacent window does not clash.
    book(
        seeded,
        "2027-03-01T18:00",
        "2027-03-01T18:45",
        court_id=2,
        shuttle_type="nylon",
        scoring="rally-15",
    )
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-02T17:00", "2027-03-02T20:01")
    assert exc.value.code == "badminton_booking_too_long"
    # Exactly three hours is allowed.
    book(seeded, "2027-03-02T17:00", "2027-03-02T20:00", best_of=5)


def test_invoice_deposit_and_report(seeded: sqlite3.Connection) -> None:
    make_court(seeded)
    booking = book(seeded, "2027-03-01T17:00", "2027-03-01T18:30", shoes_used=4)
    assert booking["racket_cents"] == 350
    assert booking["shuttle_cents"] == 180
    assert booking["shoe_cents"] == 300
    badminton.transition_booking(seeded, ACTOR, 1, "completed")
    invoice = badminton.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    # 1.5h bills 2 started hours at 2500, 2 rackets at 350,
    # 3 shuttles at 180, 4 shoe pairs at 300.
    assert invoice["total_cents"] == 5000 + 700 + 540 + 1200
    with pytest.raises(MoorwiseError) as exc:
        badminton.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    assert exc.value.code == "badminton_booking_already_invoiced"
    badminton.settle_deposit(seeded, ACTOR, 1, "forfeited")
    report = badminton.badminton_report(seeded)
    assert report["courts"] == 1
    assert report["courts_by_kind"] == {"indoor": 1, "outdoor": 0}
    assert report["courts_by_surface"] == {
        "sprung-wood": 1,
        "synthetic": 0,
        "acrylic": 0,
    }
    assert report["air_conditioned_courts"] == 1
    assert report["spectator_seats"] == 80
    assert report["racket_sets"] == 4
    assert report["shoe_pairs"] == 4
    assert report["shuttles_available"] == 12
    assert report["players"] == 4
    assert report["rackets_used"] == 2
    assert report["shuttles_used"] == 3
    assert report["shoes_used"] == 4
    assert report["bookings_by_format"] == {
        "singles": 0,
        "doubles": 0,
        "mixed-doubles": 1,
    }
    assert report["bookings_by_purpose"] == {"match": 1, "practice": 0, "coaching": 0}
    assert report["bookings_by_scoring"] == {"rally-21": 1, "rally-15": 0}
    assert report["bookings_by_shuttle_type"] == {"feather": 1, "nylon": 0}
    assert report["deposits_forfeited_cents"] == 4000


def test_cancelled_deposit_rules(seeded: sqlite3.Connection) -> None:
    make_court(seeded)
    book(seeded, "2027-03-01T17:00", "2027-03-01T18:00")
    badminton.transition_booking(seeded, ACTOR, 1, "cancelled")
    with pytest.raises(MoorwiseError) as exc:
        badminton.settle_deposit(seeded, ACTOR, 1, "forfeited")
    assert exc.value.code == "badminton_deposit_forfeit_needs_completed"
    badminton.settle_deposit(seeded, ACTOR, 1, "returned")
    with pytest.raises(MoorwiseError) as exc:
        badminton.settle_deposit(seeded, ACTOR, 1, "returned")
    assert exc.value.code == "badminton_deposit_already_settled"
    # The cancelled window is free again; no hire beyond one
    # shuttle invoices as the hour plus that shuttle.
    booking = badminton.book_court(
        seeded,
        ACTOR,
        court_id=1,
        customer_id=1,
        starts_at="2027-03-01T17:00",
        ends_at="2027-03-01T18:00",
        players=2,
        format="singles",
        rackets_used=0,
        shuttles_used=1,
        shoes_used=0,
    )
    assert booking["id"] == 2
    badminton.transition_booking(seeded, ACTOR, 2, "completed")
    invoice = badminton.invoice_booking(seeded, ACTOR, booking_id=2, due_date="2027-03-15")
    assert invoice["total_cents"] == 2500 + 180


def test_court_status_guard(seeded: sqlite3.Connection) -> None:
    make_court(seeded)
    book(seeded, "2999-03-01T17:00", "2999-03-01T18:00")
    with pytest.raises(MoorwiseError) as exc:
        badminton.set_court_status(seeded, ACTOR, 1, "maintenance")
    assert exc.value.code == "badminton_court_has_future_bookings"
    badminton.transition_booking(seeded, ACTOR, 1, "cancelled")
    assert badminton.set_court_status(seeded, ACTOR, 1, "maintenance")["status"] == "maintenance"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2999-03-02T17:00", "2999-03-02T18:00")
    assert exc.value.code == "badminton_court_not_available"
