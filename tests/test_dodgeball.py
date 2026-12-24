import sqlite3

import pytest

from harborlog import dodgeball
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def make_court(
    conn: sqlite3.Connection,
    code: str = "DB1",
    kind: str = "indoor",
    surface: str = "synthetic",
    ceiling_cm: int = 800,
    spectator_seats: int = 100,
    floodlit: bool = False,
    balls_available: int = 10,
    knee_pads: int = 16,
    bib_sets: int = 16,
    shoe_pairs: int = 16,
) -> dict[str, object]:
    return dodgeball.create_court(
        conn,
        ACTOR,
        code=code,
        name="Harbour dodgeball court",
        kind=kind,
        surface=surface,
        ceiling_cm=ceiling_cm,
        spectator_seats=spectator_seats,
        floodlit=floodlit,
        balls_available=balls_available,
        knee_pads=knee_pads,
        bib_sets=bib_sets,
        shoe_pairs=shoe_pairs,
        hourly_cents=3000,
        deposit_cents=5000,
        ball_cents=200,
        knee_pad_cents=150,
        bib_cents=100,
        shoe_cents=300,
    )


def make_outdoor(
    conn: sqlite3.Connection, code: str = "DB2", floodlit: bool = True
) -> dict[str, object]:
    return make_court(
        conn,
        code=code,
        kind="outdoor",
        surface="acrylic",
        ceiling_cm=0,
        spectator_seats=40,
        floodlit=floodlit,
    )


def book(
    conn: sqlite3.Connection,
    starts: str,
    ends: str,
    players: int = 12,
    court_id: int = 1,
    format: str = "sixes",
    purpose: str = "match",
    ball_type: str = "foam",
    best_of: int = 5,
    level: str = "all-levels",
    coach: str = "",
    referee: str = "",
    youngest_age: int = 0,
    wind_knots: int = 0,
    balls_used: int = 5,
    knee_pads_used: int = 6,
    bibs_used: int = 12,
    shoes_used: int = 6,
) -> dict[str, object]:
    return dodgeball.book_court(
        conn,
        ACTOR,
        court_id=court_id,
        customer_id=1,
        starts_at=starts,
        ends_at=ends,
        players=players,
        format=format,
        purpose=purpose,
        ball_type=ball_type,
        best_of=best_of,
        level=level,
        coach=coach,
        referee=referee,
        youngest_age=youngest_age,
        wind_knots=wind_knots,
        balls_used=balls_used,
        knee_pads_used=knee_pads_used,
        bibs_used=bibs_used,
        shoes_used=shoes_used,
    )


def test_court_crud_and_duplicate_code(seeded: sqlite3.Connection) -> None:
    court = make_court(seeded)
    assert court["kind"] == "indoor"
    assert court["capacity"] == 16
    assert dodgeball.get_court(seeded, 1)["code"] == "DB1"
    make_outdoor(seeded)
    assert [c["code"] for c in dodgeball.list_courts(seeded, kind="outdoor")] == ["DB2"]
    with pytest.raises(MoorwiseError) as exc:
        make_court(seeded)
    assert exc.value.code == "duplicate_dodgeball_code"


def test_court_validation(seeded: sqlite3.Connection) -> None:
    for kwargs, code in [
        ({"kind": "covered"}, "invalid_choice"),
        ({"surface": "grass"}, "invalid_choice"),
        # Each surface is built for one kind of court.
        ({"surface": "acrylic"}, "dodgeball_surface_needs_kind"),
        ({"surface": "asphalt"}, "dodgeball_surface_needs_kind"),
        ({"kind": "outdoor", "ceiling_cm": 0}, "dodgeball_surface_needs_kind"),
        # Throws need headroom indoors.
        ({"ceiling_cm": 499}, "invalid_dodgeball_ceiling_cm"),
        ({"ceiling_cm": 1201}, "invalid_dodgeball_ceiling_cm"),
        ({"ceiling_cm": True}, "invalid_dodgeball_ceiling_cm"),
        # Outdoors there is no ceiling to record.
        ({"kind": "outdoor", "surface": "acrylic"}, "invalid_dodgeball_ceiling_cm"),
        ({"spectator_seats": 301}, "invalid_dodgeball_spectator_seats"),
        ({"floodlit": 1}, "invalid_dodgeball_floodlit"),
        ({"floodlit": True}, "dodgeball_indoor_not_floodlit"),
        ({"balls_available": 11}, "invalid_dodgeball_balls_available"),
        ({"knee_pads": 17}, "invalid_dodgeball_knee_pads"),
        ({"bib_sets": 17}, "invalid_dodgeball_bib_sets"),
        ({"shoe_pairs": True}, "invalid_dodgeball_shoe_pairs"),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            make_court(seeded, **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code
    # Boundaries are allowed: lowest ceiling, full inventory.
    court = make_court(seeded, ceiling_cm=500, spectator_seats=300)
    assert court["ceiling_cm"] == 500
    assert court["spectator_seats"] == 300


def test_booking_gates(seeded: sqlite3.Connection) -> None:
    make_court(seeded)
    make_outdoor(seeded)
    make_outdoor(seeded, code="DB3", floodlit=False)
    for kwargs, code in [
        ({"players": 11}, "invalid_dodgeball_players"),
        ({"players": True}, "invalid_dodgeball_players"),
        ({"format": "singles"}, "invalid_choice"),
        ({"purpose": "league"}, "invalid_choice"),
        ({"ball_type": "leather"}, "invalid_choice"),
        ({"level": "pro"}, "invalid_choice"),
        ({"purpose": "coaching"}, "dodgeball_coaching_needs_coach"),
        ({"purpose": "tournament"}, "dodgeball_tournament_needs_coach"),
        (
            {"purpose": "tournament", "coach": "Sam Coach"},
            "dodgeball_tournament_needs_referee",
        ),
        ({"level": "advanced"}, "dodgeball_advanced_needs_instructor"),
        (
            {
                "purpose": "tournament",
                "level": "beginner",
                "coach": "Sam Coach",
                "referee": "Rae Referee",
            },
            "dodgeball_beginner_tournament",
        ),
        (
            {
                "purpose": "tournament",
                "format": "eights",
                "players": 16,
                "coach": "Sam Coach",
                "referee": "Rae Referee",
            },
            "dodgeball_tournament_needs_sixes",
        ),
        ({"best_of": 4}, "invalid_dodgeball_best_of"),
        ({"best_of": 6}, "invalid_dodgeball_best_of"),
        ({"best_of": 9}, "invalid_dodgeball_best_of"),
        ({"youngest_age": 5}, "dodgeball_too_young"),
        ({"youngest_age": 10}, "dodgeball_junior_needs_coach"),
        ({"youngest_age": 121}, "invalid_dodgeball_youngest_age"),
        # Juniors and beginners throw foam only.
        (
            {"ball_type": "cloth", "youngest_age": 13, "coach": "Sam Coach"},
            "dodgeball_junior_needs_foam",
        ),
        (
            {"ball_type": "rubber", "level": "beginner"},
            "dodgeball_beginner_needs_foam",
        ),
        ({"wind_knots": 61}, "invalid_dodgeball_wind_knots"),
        ({"wind_knots": 5}, "dodgeball_indoor_wind"),
        ({"balls_used": 0}, "invalid_dodgeball_balls_used"),
        ({"balls_used": 11}, "invalid_dodgeball_balls_used"),
        # A match puts at least three balls in play, sixes five.
        (
            {"format": "trios", "players": 6, "balls_used": 2, "bibs_used": 6},
            "dodgeball_match_needs_balls",
        ),
        ({"balls_used": 4}, "dodgeball_sixes_needs_balls"),
        ({"knee_pads_used": 13}, "invalid_dodgeball_knee_pads_used"),
        ({"bibs_used": 13}, "invalid_dodgeball_bibs_used"),
        ({"shoes_used": 13}, "invalid_dodgeball_shoes_used"),
        # A best-of-seven needs its hour.
        ({"best_of": 7}, "dodgeball_best_of_seven_too_short"),
        # A rubber ball skids outdoors; wind stops play at 15.
        (
            {"court_id": 2, "ball_type": "rubber", "wind_knots": 5},
            "dodgeball_rubber_not_outdoor",
        ),
        ({"court_id": 2, "wind_knots": 16}, "dodgeball_wind_too_strong"),
        # An unlit outdoor court closes at dusk.
        ({"court_id": 3}, "dodgeball_court_not_floodlit"),
    ]:
        starts, ends = "2027-03-01T17:00", "2027-03-01T18:00"
        if code == "dodgeball_best_of_seven_too_short":
            ends = "2027-03-01T17:30"
        if code == "dodgeball_court_not_floodlit":
            starts, ends = "2027-03-01T18:30", "2027-03-01T19:30"
        with pytest.raises(MoorwiseError) as exc:
            book(seeded, starts, ends, **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code
    assert dodgeball.list_bookings(seeded) == []


def test_overlap_adjacency_and_boundaries(seeded: sqlite3.Connection) -> None:
    make_court(seeded)
    make_outdoor(seeded)
    make_outdoor(seeded, code="DB3", floodlit=False)
    # A junior coaching session on foam, exactly supervised.
    junior = book(
        seeded,
        "2027-03-01T17:00",
        "2027-03-01T18:00",
        format="trios",
        players=6,
        purpose="coaching",
        coach="Sam Coach",
        youngest_age=6,
        balls_used=3,
        bibs_used=6,
    )
    assert junior["guests"] == 6
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:30", "2027-03-01T18:30")
    assert exc.value.code == "dodgeball_court_occupied"
    # Adjacent window: a floodlit outdoor tournament after dusk,
    # wind exactly at the limit, cloth ball for adults.
    book(
        seeded,
        "2027-03-01T19:00",
        "2027-03-01T20:00",
        court_id=2,
        purpose="tournament",
        ball_type="cloth",
        level="advanced",
        coach="Sam Coach",
        referee="Rae Referee",
        youngest_age=14,
        wind_knots=15,
    )
    # The unlit court plays up to exactly 19:00.
    book(
        seeded,
        "2027-03-01T18:00",
        "2027-03-01T19:00",
        court_id=3,
        format="quartets",
        players=8,
        purpose="practice",
        balls_used=3,
        bibs_used=8,
        wind_knots=10,
    )
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-02T17:00", "2027-03-02T20:01")
    assert exc.value.code == "dodgeball_booking_too_long"
    # Exactly three hours is allowed, best-of-seven included;
    # eights at full capacity with a rubber ball indoors.
    book(
        seeded,
        "2027-03-02T17:00",
        "2027-03-02T20:00",
        format="eights",
        players=16,
        ball_type="rubber",
        best_of=7,
        bibs_used=16,
    )


def test_invoice_deposit_and_report(seeded: sqlite3.Connection) -> None:
    make_court(seeded)
    booking = book(seeded, "2027-03-01T17:00", "2027-03-01T18:30")
    assert booking["ball_cents"] == 200
    assert booking["knee_pad_cents"] == 150
    assert booking["bib_cents"] == 100
    assert booking["shoe_cents"] == 300
    dodgeball.transition_booking(seeded, ACTOR, 1, "completed")
    invoice = dodgeball.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    # 1.5h bills 2 started hours at 3000, 5 balls at 200,
    # 6 knee pads at 150, 12 bibs at 100, 6 shoe pairs at 300.
    assert invoice["total_cents"] == 6000 + 1000 + 900 + 1200 + 1800
    with pytest.raises(MoorwiseError) as exc:
        dodgeball.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    assert exc.value.code == "dodgeball_booking_already_invoiced"
    dodgeball.settle_deposit(seeded, ACTOR, 1, "forfeited")
    report = dodgeball.dodgeball_report(seeded)
    assert report["courts"] == 1
    assert report["courts_by_kind"] == {"indoor": 1, "outdoor": 0}
    assert report["courts_by_surface"] == {
        "sprung-wood": 0,
        "synthetic": 1,
        "acrylic": 0,
        "asphalt": 0,
    }
    assert report["floodlit_courts"] == 0
    assert report["spectator_seats"] == 100
    assert report["balls_available"] == 10
    assert report["knee_pads"] == 16
    assert report["bib_sets"] == 16
    assert report["shoe_pairs"] == 16
    assert report["players"] == 12
    assert report["balls_used"] == 5
    assert report["knee_pads_used"] == 6
    assert report["bibs_used"] == 12
    assert report["shoes_used"] == 6
    assert report["bookings_by_format"] == {
        "trios": 0,
        "quartets": 0,
        "sixes": 1,
        "eights": 0,
    }
    assert report["bookings_by_purpose"] == {
        "match": 1,
        "practice": 0,
        "coaching": 0,
        "tournament": 0,
    }
    assert report["bookings_by_ball_type"] == {"foam": 1, "cloth": 0, "rubber": 0}
    assert report["bookings_by_level"] == {
        "beginner": 0,
        "intermediate": 0,
        "advanced": 0,
        "all-levels": 1,
    }
    assert report["deposits_forfeited_cents"] == 5000


def test_cancelled_deposit_rules(seeded: sqlite3.Connection) -> None:
    make_court(seeded)
    book(seeded, "2027-03-01T17:00", "2027-03-01T18:00")
    dodgeball.transition_booking(seeded, ACTOR, 1, "cancelled")
    with pytest.raises(MoorwiseError) as exc:
        dodgeball.settle_deposit(seeded, ACTOR, 1, "forfeited")
    assert exc.value.code == "dodgeball_deposit_forfeit_needs_completed"
    dodgeball.settle_deposit(seeded, ACTOR, 1, "returned")
    with pytest.raises(MoorwiseError) as exc:
        dodgeball.settle_deposit(seeded, ACTOR, 1, "returned")
    assert exc.value.code == "dodgeball_deposit_already_settled"
    # The cancelled window is free again; a practice with one
    # ball and no other hire invoices as the hour plus that ball.
    booking = dodgeball.book_court(
        seeded,
        ACTOR,
        court_id=1,
        customer_id=1,
        starts_at="2027-03-01T17:00",
        ends_at="2027-03-01T18:00",
        players=6,
        format="trios",
        purpose="practice",
        balls_used=1,
        knee_pads_used=0,
        bibs_used=0,
        shoes_used=0,
    )
    assert booking["id"] == 2
    dodgeball.transition_booking(seeded, ACTOR, 2, "completed")
    invoice = dodgeball.invoice_booking(seeded, ACTOR, booking_id=2, due_date="2027-03-15")
    assert invoice["total_cents"] == 3000 + 200


def test_court_status_guard(seeded: sqlite3.Connection) -> None:
    make_court(seeded)
    book(seeded, "2999-03-01T17:00", "2999-03-01T18:00")
    with pytest.raises(MoorwiseError) as exc:
        dodgeball.set_court_status(seeded, ACTOR, 1, "maintenance")
    assert exc.value.code == "dodgeball_court_has_future_bookings"
    dodgeball.transition_booking(seeded, ACTOR, 1, "cancelled")
    assert dodgeball.set_court_status(seeded, ACTOR, 1, "maintenance")["status"] == "maintenance"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2999-03-02T17:00", "2999-03-02T18:00")
    assert exc.value.code == "dodgeball_court_not_available"
