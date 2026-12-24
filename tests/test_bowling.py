import sqlite3
from datetime import datetime

import pytest

from harborlog import bowling
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def make_lane(
    conn: sqlite3.Connection,
    code: str = "BOWL1",
    kind: str = "tenpin",
    pinsetter: str = "freefall",
    bumpers: bool = True,
) -> dict[str, object]:
    return bowling.create_lane(
        conn,
        ACTOR,
        code=code,
        name="Harbour lane",
        kind=kind,
        pinsetter=pinsetter,
        bumpers=bumpers,
        hourly_cents=2400,
        deposit_cents=3000,
        shoe_cents=400,
    )


def book(
    conn: sqlite3.Connection,
    starts: str,
    ends: str,
    players: int = 4,
    lane_id: int = 1,
    games: int = 2,
    shoes: int = 0,
    bumpers: bool = False,
) -> dict[str, object]:
    return bowling.book_lane(
        conn,
        ACTOR,
        lane_id=lane_id,
        customer_id=1,
        starts_at=starts,
        ends_at=ends,
        players=players,
        games=games,
        shoes=shoes,
        bumpers=bumpers,
    )


def test_lane_crud_kinds_and_duplicate_code(seeded: sqlite3.Connection) -> None:
    lane = make_lane(seeded)
    assert lane["kind"] == "tenpin" and lane["pinsetter"] == "freefall"
    assert lane["bumpers"] == 1 and lane["capacity"] == 6
    assert lane["status"] == "available"
    make_lane(seeded, code="BOWL2", kind="duckpin", pinsetter="string", bumpers=False)
    assert [row["code"] for row in bowling.list_lanes(seeded)] == ["BOWL1", "BOWL2"]
    assert [row["code"] for row in bowling.list_lanes(seeded, kind="duckpin")] == ["BOWL2"]
    assert [row["code"] for row in bowling.list_lanes(seeded, pinsetter="freefall")] == ["BOWL1"]
    assert bowling.get_lane(seeded, 2)["bumpers"] == 0
    with pytest.raises(MoorwiseError) as exc:
        make_lane(seeded)
    assert exc.value.code == "duplicate_bowling_code"
    with pytest.raises(MoorwiseError) as exc:
        bowling.list_lanes(seeded, kind="candlepin")
    assert exc.value.code == "invalid_choice"
    with pytest.raises(MoorwiseError) as exc:
        make_lane(seeded, code="BAD", bumpers=1)  # type: ignore[arg-type]
    assert exc.value.code == "invalid_bowling_bumpers"


def test_player_game_and_shoe_gates(seeded: sqlite3.Connection) -> None:
    make_lane(seeded)
    assert book(seeded, "2027-03-01T19:00", "2027-03-01T20:00", players=1)["guests"] == 1
    assert book(seeded, "2027-03-01T20:00", "2027-03-01T21:00", players=6)["guests"] == 6
    for players in (0, 7):
        with pytest.raises(MoorwiseError) as exc:
            book(seeded, "2027-03-02T19:00", "2027-03-02T20:00", players=players)
        assert exc.value.code == "invalid_bowling_players"
    for games in (0, 11):
        with pytest.raises(MoorwiseError) as exc:
            book(seeded, "2027-03-02T19:00", "2027-03-02T20:00", games=games)
        assert exc.value.code == "invalid_bowling_games"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-02T19:00", "2027-03-02T20:00", players=2, shoes=3)
    assert exc.value.code == "shoes_exceed_players"


def test_bumpers_only_on_fitted_lanes(seeded: sqlite3.Connection) -> None:
    make_lane(seeded)
    make_lane(seeded, code="BOWL2", bumpers=False)
    booking = book(seeded, "2027-03-01T19:00", "2027-03-01T20:00", bumpers=True)
    assert booking["bumpers"] == 1
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T19:00", "2027-03-01T20:00", lane_id=2, bumpers=True)
    assert exc.value.code == "bowling_lane_no_bumpers"
    # The refused booking wrote nothing; the plain lane still books.
    assert book(seeded, "2027-03-01T19:00", "2027-03-01T20:00", lane_id=2)["bumpers"] == 0


def test_overlap_adjacent_and_too_long(seeded: sqlite3.Connection) -> None:
    make_lane(seeded)
    booking = book(seeded, "2027-03-01T19:00", "2027-03-01T20:30", shoes=3)
    assert booking["deposit_cents"] == 3000 and booking["deposit_status"] == "held"
    assert booking["hourly_cents"] == 2400 and booking["lane_code"] == "BOWL1"
    assert booking["shoe_cents"] == 400 and booking["games"] == 2
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T20:00", "2027-03-01T21:00")
    assert exc.value.code == "bowling_lane_occupied"
    assert book(seeded, "2027-03-01T20:30", "2027-03-01T21:30")["id"] == 2
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-02T19:00", "2027-03-02T22:30")
    assert exc.value.code == "bowling_booking_too_long"
    # Exactly three hours is allowed.
    assert book(seeded, "2027-03-03T19:00", "2027-03-03T22:00")["id"] == 3


def test_invoice_once_shoe_lines_and_report(seeded: sqlite3.Connection) -> None:
    make_lane(seeded)
    make_lane(seeded, code="BOWL2", kind="duckpin", pinsetter="string", bumpers=False)
    booking = book(seeded, "2027-03-01T19:00", "2027-03-01T20:30", players=4, shoes=3, bumpers=True)
    with pytest.raises(MoorwiseError) as exc:
        bowling.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    assert exc.value.code == "bowling_booking_not_completed"
    bowling.transition_booking(seeded, ACTOR, 1, "completed")
    invoice = bowling.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    # 1.5 hours bills two started hours: 2 x 2400 + 3 pairs x 400.
    assert invoice["total_cents"] == 6000
    with pytest.raises(MoorwiseError) as exc:
        bowling.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    assert exc.value.code == "bowling_booking_already_invoiced"
    settled = bowling.settle_deposit(seeded, ACTOR, 1, "forfeited")
    assert settled["deposit_status"] == "forfeited"
    assert booking["status"] == "booked"
    report = bowling.bowling_report(seeded)
    assert report["lanes"] == 2
    assert report["lanes_by_kind"] == {"tenpin": 1, "duckpin": 1}
    assert report["lanes_by_pinsetter"] == {"freefall": 1, "string": 1}
    assert report["bumper_lanes"] == 1
    assert report["players"] == 4 and report["games"] == 2
    assert report["shoes_hired"] == 3 and report["bumper_bookings"] == 1
    assert report["deposits_forfeited_cents"] == 3000
    assert report["revenue_by_month"] == [{"month": "2027-03", "revenue_cents": 6000}]


def test_cancelled_deposit_rules(seeded: sqlite3.Connection) -> None:
    make_lane(seeded)
    book(seeded, "2027-03-01T19:00", "2027-03-01T20:00")
    bowling.transition_booking(seeded, ACTOR, 1, "cancelled")
    with pytest.raises(MoorwiseError) as exc:
        bowling.settle_deposit(seeded, ACTOR, 1, "forfeited")
    assert exc.value.code == "bowling_deposit_forfeit_needs_completed"
    assert bowling.settle_deposit(seeded, ACTOR, 1, "returned")["deposit_status"] == "returned"
    with pytest.raises(MoorwiseError) as exc:
        bowling.settle_deposit(seeded, ACTOR, 1, "returned")
    assert exc.value.code == "bowling_deposit_already_settled"
    # Cancelled bookings stay out of the report's player totals.
    assert bowling.bowling_report(seeded)["players"] == 0


def test_lane_status_guard(seeded: sqlite3.Connection) -> None:
    make_lane(seeded)
    book(seeded, "2027-03-01T19:00", "2027-03-01T20:00")
    with pytest.raises(MoorwiseError) as exc:
        bowling.set_lane_status(seeded, ACTOR, 1, "maintenance", now=datetime(2027, 3, 1, 18, 0))
    assert exc.value.code == "bowling_lane_has_future_bookings"
    lane = bowling.set_lane_status(seeded, ACTOR, 1, "maintenance", now=datetime(2027, 3, 1, 20, 0))
    assert lane["status"] == "maintenance"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-02T19:00", "2027-03-02T20:00")
    assert exc.value.code == "bowling_lane_not_available"
