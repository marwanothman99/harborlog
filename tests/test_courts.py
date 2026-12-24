import sqlite3
from datetime import datetime

import pytest

from harborlog import courts
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def make_court(
    conn: sqlite3.Connection,
    code: str = "TEN1",
    kind: str = "tennis",
    surface: str = "hard",
    floodlit: bool = False,
) -> dict[str, object]:
    return courts.create_court(
        conn,
        ACTOR,
        code=code,
        name="Harbour court",
        kind=kind,
        surface=surface,
        floodlit=floodlit,
        hourly_cents=1800,
        deposit_cents=3000,
        racket_cents=500,
        ball_cents=700,
    )


def book(
    conn: sqlite3.Connection,
    starts: str,
    ends: str,
    players: int = 2,
    court_id: int = 1,
    rackets: int = 0,
    ball_tubes: int = 0,
) -> dict[str, object]:
    return courts.book_court(
        conn,
        ACTOR,
        court_id=court_id,
        customer_id=1,
        starts_at=starts,
        ends_at=ends,
        players=players,
        rackets=rackets,
        ball_tubes=ball_tubes,
    )


def test_court_crud_kinds_surfaces_and_duplicate_code(seeded: sqlite3.Connection) -> None:
    court = make_court(seeded)
    assert court["kind"] == "tennis" and court["surface"] == "hard"
    assert court["floodlit"] == 0 and court["capacity"] == 4
    assert court["status"] == "available"
    make_court(seeded, code="PAD1", kind="padel", surface="artificial", floodlit=True)
    assert [row["code"] for row in courts.list_courts(seeded)] == ["PAD1", "TEN1"]
    assert [row["code"] for row in courts.list_courts(seeded, kind="padel")] == ["PAD1"]
    assert [row["code"] for row in courts.list_courts(seeded, surface="hard")] == ["TEN1"]
    assert courts.get_court(seeded, 2)["floodlit"] == 1
    with pytest.raises(MoorwiseError) as exc:
        make_court(seeded)
    assert exc.value.code == "duplicate_court_code"
    with pytest.raises(MoorwiseError) as exc:
        courts.list_courts(seeded, surface="carpet")
    assert exc.value.code == "invalid_choice"


def test_surface_must_match_kind(seeded: sqlite3.Connection) -> None:
    for surface in ("hard", "clay", "grass"):
        with pytest.raises(MoorwiseError) as exc:
            make_court(seeded, code="PADX", kind="padel", surface=surface)
        assert exc.value.code == "invalid_court_surface"
    for surface in ("hard", "clay", "grass", "artificial"):
        make_court(seeded, code=f"T-{surface}", surface=surface)
    with pytest.raises(MoorwiseError) as exc:
        make_court(seeded, code="BAD", kind="squash")
    assert exc.value.code == "invalid_choice"


def test_player_counts_by_kind(seeded: sqlite3.Connection) -> None:
    make_court(seeded)
    make_court(seeded, code="PAD1", kind="padel", surface="artificial")
    # Tennis singles and doubles both book; padel is doubles only.
    assert book(seeded, "2027-03-01T10:00", "2027-03-01T11:00", players=2)["guests"] == 2
    assert book(seeded, "2027-03-01T11:00", "2027-03-01T12:00", players=4)["guests"] == 4
    for players in (1, 5):
        with pytest.raises(MoorwiseError) as exc:
            book(seeded, "2027-03-02T10:00", "2027-03-02T11:00", players=players)
        assert exc.value.code == "invalid_court_players"
    assert (
        book(seeded, "2027-03-01T10:00", "2027-03-01T11:00", players=4, court_id=2)["guests"] == 4
    )
    for players in (2, 3):
        with pytest.raises(MoorwiseError) as exc:
            book(seeded, "2027-03-02T10:00", "2027-03-02T11:00", players=players, court_id=2)
        assert exc.value.code == "invalid_court_players"


def test_overlap_adjacent_and_too_long(seeded: sqlite3.Connection) -> None:
    make_court(seeded)
    booking = book(seeded, "2027-03-01T17:00", "2027-03-01T18:30")
    assert booking["deposit_cents"] == 3000 and booking["deposit_status"] == "held"
    assert booking["hourly_cents"] == 1800 and booking["court_code"] == "TEN1"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T18:00", "2027-03-01T19:00")
    assert exc.value.code == "court_occupied"
    # Adjacent is allowed, and ending exactly at the 19:00 unlit
    # close is allowed on an unfloodlit court.
    assert book(seeded, "2027-03-01T18:30", "2027-03-01T19:00")["id"] == 2
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-02T10:00", "2027-03-02T14:30")
    assert exc.value.code == "court_booking_too_long"
    # Exactly four hours is allowed.
    assert book(seeded, "2027-03-03T10:00", "2027-03-03T14:00")["id"] == 3


def test_unlit_court_closes_at_seven(seeded: sqlite3.Connection) -> None:
    make_court(seeded)
    make_court(seeded, code="TEN2", floodlit=True)
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T18:30", "2027-03-01T19:30")
    assert exc.value.code == "court_not_floodlit"
    # The same evening window books fine under floodlights.
    evening = book(seeded, "2027-03-01T18:30", "2027-03-01T20:30", court_id=2)
    assert evening["court_code"] == "TEN2"


def test_equipment_hire_limits(seeded: sqlite3.Connection) -> None:
    make_court(seeded)
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T10:00", "2027-03-01T11:00", players=2, rackets=3)
    assert exc.value.code == "rackets_exceed_players"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T10:00", "2027-03-01T11:00", ball_tubes=5)
    assert exc.value.code == "too_many_ball_tubes"
    booking = book(
        seeded, "2027-03-01T10:00", "2027-03-01T11:00", players=4, rackets=4, ball_tubes=2
    )
    assert booking["rackets"] == 4 and booking["racket_cents"] == 500
    assert booking["ball_tubes"] == 2 and booking["ball_cents"] == 700


def test_invoice_deposit_and_report(seeded: sqlite3.Connection) -> None:
    make_court(seeded)
    make_court(seeded, code="PAD1", kind="padel", surface="artificial", floodlit=True)
    book(
        seeded,
        "2027-03-01T17:00",
        "2027-03-01T18:30",
        players=4,
        rackets=2,
        ball_tubes=1,
    )
    with pytest.raises(MoorwiseError) as exc:
        courts.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    assert exc.value.code == "court_booking_not_completed"
    courts.transition_booking(seeded, ACTOR, 1, "completed")
    invoice = courts.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    # 1.5 hours bills 2 started hours at 1800, plus 2 rackets at
    # 500 and one tube of balls at 700: 3600 + 1000 + 700.
    assert invoice["total_cents"] == 5300
    with pytest.raises(MoorwiseError) as exc:
        courts.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    assert exc.value.code == "court_booking_already_invoiced"
    settled = courts.settle_deposit(seeded, ACTOR, 1, "forfeited")
    assert settled["deposit_status"] == "forfeited"
    with pytest.raises(MoorwiseError) as exc:
        courts.settle_deposit(seeded, ACTOR, 1, "returned")
    assert exc.value.code == "court_deposit_already_settled"
    report = courts.court_report(seeded)
    assert report["courts"] == 2
    assert report["courts_by_kind"] == {"tennis": 1, "padel": 1}
    assert report["floodlit_courts"] == 1
    assert report["completed"] == 1
    assert report["players"] == 4
    assert report["rackets_hired"] == 2
    assert report["ball_tubes_hired"] == 1
    assert report["deposits_held_cents"] == 0
    assert report["deposits_forfeited_cents"] == 3000
    assert report["revenue_by_month"] == [{"month": "2027-03", "revenue_cents": 5300}]


def test_cancelled_deposit_only_returned(seeded: sqlite3.Connection) -> None:
    make_court(seeded)
    book(seeded, "2027-03-01T17:00", "2027-03-01T18:00")
    courts.transition_booking(seeded, ACTOR, 1, "cancelled")
    with pytest.raises(MoorwiseError) as exc:
        courts.settle_deposit(seeded, ACTOR, 1, "forfeited")
    assert exc.value.code == "court_deposit_forfeit_needs_completed"
    assert courts.settle_deposit(seeded, ACTOR, 1, "returned")["deposit_status"] == "returned"


def test_court_status_guard(seeded: sqlite3.Connection) -> None:
    make_court(seeded)
    book(seeded, "2027-03-01T17:00", "2027-03-01T18:00")
    with pytest.raises(MoorwiseError) as exc:
        courts.set_court_status(seeded, ACTOR, 1, "maintenance", now=datetime(2027, 2, 1, 9, 0))
    assert exc.value.code == "court_has_future_bookings"
    courts.transition_booking(seeded, ACTOR, 1, "cancelled")
    closed = courts.set_court_status(seeded, ACTOR, 1, "closed", now=datetime(2027, 2, 1, 9, 0))
    assert closed["status"] == "closed"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-02T17:00", "2027-03-02T18:00")
    assert exc.value.code == "court_not_available"
