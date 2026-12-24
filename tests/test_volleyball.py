import sqlite3

import pytest

from harborlog import volleyball
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def make_court(
    conn: sqlite3.Connection,
    code: str = "VB1",
    kind: str = "indoor",
    surface: str = "synthetic",
    net_height_cm: int = 243,
    ceiling_cm: int = 900,
    spectator_seats: int = 120,
    floodlit: bool = False,
    balls_available: int = 12,
    knee_pads: int = 12,
    shoe_pairs: int = 12,
) -> dict[str, object]:
    return volleyball.create_court(
        conn,
        ACTOR,
        code=code,
        name="Harbour volleyball court",
        kind=kind,
        surface=surface,
        net_height_cm=net_height_cm,
        ceiling_cm=ceiling_cm,
        spectator_seats=spectator_seats,
        floodlit=floodlit,
        balls_available=balls_available,
        knee_pads=knee_pads,
        shoe_pairs=shoe_pairs,
        hourly_cents=3000,
        deposit_cents=5000,
        ball_cents=250,
        knee_pad_cents=200,
        shoe_cents=300,
    )


def make_beach(conn: sqlite3.Connection, code: str = "VB2") -> dict[str, object]:
    return make_court(
        conn,
        code=code,
        kind="beach",
        surface="sand",
        net_height_cm=224,
        ceiling_cm=0,
        spectator_seats=40,
        shoe_pairs=0,
    )


def book(
    conn: sqlite3.Connection,
    starts: str,
    ends: str,
    players: int = 12,
    court_id: int = 1,
    format: str = "sixes",
    purpose: str = "match",
    scoring: str = "rally-25",
    best_of: int = 3,
    division: str = "men",
    level: str = "all-levels",
    coach: str = "",
    youngest_age: int = 0,
    wind_knots: int = 0,
    balls_used: int = 2,
    knee_pads_used: int = 6,
    shoes_used: int = 6,
) -> dict[str, object]:
    return volleyball.book_court(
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
        division=division,
        level=level,
        coach=coach,
        youngest_age=youngest_age,
        wind_knots=wind_knots,
        balls_used=balls_used,
        knee_pads_used=knee_pads_used,
        shoes_used=shoes_used,
    )


def test_court_crud_and_duplicate_code(seeded: sqlite3.Connection) -> None:
    court = make_court(seeded)
    assert court["kind"] == "indoor"
    assert court["net_height_cm"] == 243
    assert volleyball.get_court(seeded, 1)["code"] == "VB1"
    make_beach(seeded)
    make_court(
        seeded,
        code="VB3",
        kind="outdoor",
        surface="acrylic",
        net_height_cm=235,
        ceiling_cm=0,
        floodlit=True,
    )
    assert [c["code"] for c in volleyball.list_courts(seeded, kind="beach")] == ["VB2"]
    with pytest.raises(MoorwiseError) as exc:
        make_court(seeded)
    assert exc.value.code == "duplicate_volleyball_code"


def test_court_validation(seeded: sqlite3.Connection) -> None:
    for kwargs, code in [
        ({"kind": "covered"}, "invalid_choice"),
        ({"surface": "grass"}, "invalid_choice"),
        # Each surface is built for one kind of court.
        ({"surface": "sand"}, "volleyball_surface_needs_kind"),
        ({"surface": "acrylic"}, "volleyball_surface_needs_kind"),
        ({"kind": "beach", "ceiling_cm": 0, "shoe_pairs": 0}, "volleyball_surface_needs_kind"),
        # The net is set for a division, never in between.
        ({"net_height_cm": 240}, "invalid_volleyball_net_height_cm"),
        ({"net_height_cm": 209}, "invalid_volleyball_net_height_cm"),
        ({"net_height_cm": True}, "invalid_volleyball_net_height_cm"),
        # A jump serve needs headroom indoors.
        ({"ceiling_cm": 699}, "invalid_volleyball_ceiling_cm"),
        ({"ceiling_cm": 1501}, "invalid_volleyball_ceiling_cm"),
        ({"ceiling_cm": True}, "invalid_volleyball_ceiling_cm"),
        # On sand there is no ceiling to record.
        (
            {"kind": "beach", "surface": "sand", "shoe_pairs": 0},
            "invalid_volleyball_ceiling_cm",
        ),
        ({"spectator_seats": 501}, "invalid_volleyball_spectator_seats"),
        ({"floodlit": 1}, "invalid_volleyball_floodlit"),
        ({"floodlit": True}, "volleyball_indoor_not_floodlit"),
        ({"balls_available": 13}, "invalid_volleyball_balls_available"),
        ({"knee_pads": 13}, "invalid_volleyball_knee_pads"),
        ({"shoe_pairs": True}, "invalid_volleyball_shoe_pairs"),
        # Beach volleyball is played barefoot.
        (
            {"kind": "beach", "surface": "sand", "ceiling_cm": 0},
            "volleyball_beach_no_shoes",
        ),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            make_court(seeded, **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code
    # Boundaries are allowed: lowest ceiling, junior net.
    court = make_court(seeded, ceiling_cm=700, net_height_cm=210, spectator_seats=0)
    assert court["ceiling_cm"] == 700
    assert court["net_height_cm"] == 210


def test_booking_gates(seeded: sqlite3.Connection) -> None:
    make_court(seeded)
    make_beach(seeded)
    make_court(
        seeded,
        code="VB3",
        kind="outdoor",
        surface="acrylic",
        net_height_cm=235,
        ceiling_cm=0,
        floodlit=True,
    )
    # Sixes is exactly twelve players.
    for kwargs, code in [
        ({"players": 11}, "invalid_volleyball_players"),
        ({"players": True}, "invalid_volleyball_players"),
        ({"format": "singles"}, "invalid_choice"),
        ({"purpose": "league"}, "invalid_choice"),
        ({"scoring": "rally-11"}, "invalid_choice"),
        ({"division": "coed"}, "invalid_choice"),
        ({"level": "pro"}, "invalid_choice"),
        ({"purpose": "coaching"}, "volleyball_coaching_needs_coach"),
        ({"purpose": "tournament"}, "volleyball_tournament_needs_coach"),
        ({"level": "advanced"}, "volleyball_advanced_needs_instructor"),
        (
            {"purpose": "tournament", "level": "beginner", "coach": "Sam Coach"},
            "volleyball_beginner_tournament",
        ),
        ({"best_of": 4}, "invalid_volleyball_best_of"),
        ({"best_of": 7}, "invalid_volleyball_best_of"),
        (
            {"best_of": 5, "format": "fours", "players": 8},
            "volleyball_best_of_five_needs_sixes",
        ),
        ({"youngest_age": 7}, "volleyball_too_young"),
        ({"youngest_age": 10}, "volleyball_junior_needs_coach"),
        ({"youngest_age": 121}, "invalid_volleyball_youngest_age"),
        ({"division": "junior"}, "volleyball_junior_division_age"),
        (
            {"division": "junior", "youngest_age": 18},
            "volleyball_junior_division_age",
        ),
        ({"coach": "x" * 121}, "invalid_volleyball_coach"),
        ({"wind_knots": 61}, "invalid_volleyball_wind_knots"),
        ({"balls_used": 0}, "invalid_volleyball_balls_used"),
        ({"knee_pads_used": 13}, "invalid_volleyball_knee_pads_used"),
        ({"shoes_used": 13}, "invalid_volleyball_shoes_used"),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            book(seeded, "2027-03-01T17:00", "2027-03-01T18:00", **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code
    assert volleyball.list_bookings(seeded) == []
    # A best-of-five is not squeezed into an hour.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:00", best_of=5)
    assert exc.value.code == "volleyball_best_of_five_too_short"
    # Pairs is the beach game; sixes is not played on sand.
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T17:00",
            "2027-03-01T18:00",
            format="pairs",
            players=4,
            knee_pads_used=2,
            shoes_used=2,
        )
    assert exc.value.code == "volleyball_pairs_needs_beach"
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T17:00",
            "2027-03-01T18:00",
            court_id=2,
            scoring="rally-21",
            division="women",
            shoes_used=0,
        )
    assert exc.value.code == "volleyball_sixes_not_beach"
    # Beach sets are rally-21; hall sets are not.
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T17:00",
            "2027-03-01T18:00",
            court_id=2,
            format="fours",
            players=8,
            division="women",
            shoes_used=0,
        )
    assert exc.value.code == "volleyball_beach_scoring"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:00", scoring="rally-21")
    assert exc.value.code == "volleyball_court_scoring"
    # A women's match is not booked onto a men's net.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:00", division="women")
    assert exc.value.code == "volleyball_net_height_mismatch"
    # Indoors there is no wind to declare.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:00", wind_knots=3)
    assert exc.value.code == "volleyball_indoor_wind"
    # Past the wind limit a served ball will not fly true.
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T17:00",
            "2027-03-01T18:00",
            court_id=3,
            format="fours",
            players=8,
            division="mixed",
            wind_knots=21,
        )
    assert exc.value.code == "volleyball_wind_too_strong"
    # An unlit beach court closes at dusk, same day or not.
    for starts, ends in (
        ("2027-03-01T18:00", "2027-03-01T19:30"),
        ("2027-03-01T22:00", "2027-03-02T01:00"),
    ):
        with pytest.raises(MoorwiseError) as exc:
            book(
                seeded,
                starts,
                ends,
                court_id=2,
                format="pairs",
                players=4,
                scoring="rally-21",
                division="women",
                knee_pads_used=2,
                shoes_used=0,
            )
        assert exc.value.code == "volleyball_court_not_floodlit"
    assert volleyball.list_bookings(seeded) == []
    # Inventory gates: balls, knee pads, shoes.
    make_court(seeded, code="VB4", balls_available=1, knee_pads=1, shoe_pairs=1)
    for kwargs, code in [
        ({"balls_used": 2}, "volleyball_balls_exceed_court"),
        ({"balls_used": 1, "knee_pads_used": 2}, "volleyball_knee_pads_exceed_court"),
        (
            {"balls_used": 1, "knee_pads_used": 1, "shoes_used": 2},
            "volleyball_shoes_exceed_court",
        ),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            book(
                seeded,
                "2027-03-01T17:00",
                "2027-03-01T18:00",
                court_id=4,
                **kwargs,  # type: ignore[arg-type]
            )
        assert exc.value.code == code
    # Beach pairs at exactly the wind limit, ending at dusk.
    booking = book(
        seeded,
        "2027-03-01T18:00",
        "2027-03-01T19:00",
        court_id=2,
        format="pairs",
        players=4,
        scoring="rally-21",
        division="women",
        wind_knots=20,
        knee_pads_used=2,
        shoes_used=0,
    )
    assert booking["guests"] == 4
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T18:30",
            "2027-03-01T19:00",
            court_id=2,
            format="pairs",
            players=4,
            scoring="rally-21",
            division="women",
            knee_pads_used=2,
            shoes_used=0,
        )
    assert exc.value.code == "volleyball_court_occupied"
    # Adjacent window on the floodlit outdoor court after dusk.
    book(
        seeded,
        "2027-03-01T19:00",
        "2027-03-01T20:00",
        court_id=3,
        format="fours",
        players=8,
        division="mixed",
        scoring="rally-15",
        purpose="tournament",
        level="advanced",
        coach="Sam Coach",
        wind_knots=12,
    )
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-02T17:00", "2027-03-02T21:01")
    assert exc.value.code == "volleyball_booking_too_long"
    # Exactly four hours is allowed, best-of-five included.
    book(seeded, "2027-03-02T17:00", "2027-03-02T21:00", best_of=5)
    # The junior division on its own net, under a coach.
    make_court(seeded, code="VB5", net_height_cm=210, ceiling_cm=700)
    junior = book(
        seeded,
        "2027-03-03T17:00",
        "2027-03-03T18:00",
        court_id=5,
        format="triples",
        players=6,
        purpose="coaching",
        division="junior",
        coach="Sam Coach",
        youngest_age=12,
    )
    assert junior["division"] == "junior"


def test_invoice_deposit_and_report(seeded: sqlite3.Connection) -> None:
    make_court(seeded)
    booking = book(seeded, "2027-03-01T17:00", "2027-03-01T18:30")
    assert booking["ball_cents"] == 250
    assert booking["knee_pad_cents"] == 200
    assert booking["shoe_cents"] == 300
    volleyball.transition_booking(seeded, ACTOR, 1, "completed")
    invoice = volleyball.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    # 1.5h bills 2 started hours at 3000, 2 balls at 250,
    # 6 knee pads at 200, 6 shoe pairs at 300.
    assert invoice["total_cents"] == 6000 + 500 + 1200 + 1800
    with pytest.raises(MoorwiseError) as exc:
        volleyball.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    assert exc.value.code == "volleyball_booking_already_invoiced"
    volleyball.settle_deposit(seeded, ACTOR, 1, "forfeited")
    report = volleyball.volleyball_report(seeded)
    assert report["courts"] == 1
    assert report["courts_by_kind"] == {"indoor": 1, "beach": 0, "outdoor": 0}
    assert report["courts_by_surface"] == {
        "sprung-wood": 0,
        "synthetic": 1,
        "sand": 0,
        "acrylic": 0,
    }
    assert report["floodlit_courts"] == 0
    assert report["spectator_seats"] == 120
    assert report["balls_available"] == 12
    assert report["knee_pads"] == 12
    assert report["shoe_pairs"] == 12
    assert report["players"] == 12
    assert report["balls_used"] == 2
    assert report["knee_pads_used"] == 6
    assert report["shoes_used"] == 6
    assert report["bookings_by_format"] == {
        "pairs": 0,
        "triples": 0,
        "fours": 0,
        "sixes": 1,
    }
    assert report["bookings_by_purpose"] == {
        "match": 1,
        "practice": 0,
        "coaching": 0,
        "tournament": 0,
    }
    assert report["bookings_by_scoring"] == {
        "rally-25": 1,
        "rally-21": 0,
        "rally-15": 0,
    }
    assert report["bookings_by_division"] == {
        "men": 1,
        "women": 0,
        "mixed": 0,
        "junior": 0,
    }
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
    volleyball.transition_booking(seeded, ACTOR, 1, "cancelled")
    with pytest.raises(MoorwiseError) as exc:
        volleyball.settle_deposit(seeded, ACTOR, 1, "forfeited")
    assert exc.value.code == "volleyball_deposit_forfeit_needs_completed"
    volleyball.settle_deposit(seeded, ACTOR, 1, "returned")
    with pytest.raises(MoorwiseError) as exc:
        volleyball.settle_deposit(seeded, ACTOR, 1, "returned")
    assert exc.value.code == "volleyball_deposit_already_settled"
    # The cancelled window is free again; one ball and no other
    # hire invoices as the hour plus that ball.
    booking = volleyball.book_court(
        seeded,
        ACTOR,
        court_id=1,
        customer_id=1,
        starts_at="2027-03-01T17:00",
        ends_at="2027-03-01T18:00",
        players=6,
        format="triples",
        balls_used=1,
        knee_pads_used=0,
        shoes_used=0,
    )
    assert booking["id"] == 2
    volleyball.transition_booking(seeded, ACTOR, 2, "completed")
    invoice = volleyball.invoice_booking(seeded, ACTOR, booking_id=2, due_date="2027-03-15")
    assert invoice["total_cents"] == 3000 + 250


def test_court_status_guard(seeded: sqlite3.Connection) -> None:
    make_court(seeded)
    book(seeded, "2999-03-01T17:00", "2999-03-01T18:00")
    with pytest.raises(MoorwiseError) as exc:
        volleyball.set_court_status(seeded, ACTOR, 1, "maintenance")
    assert exc.value.code == "volleyball_court_has_future_bookings"
    volleyball.transition_booking(seeded, ACTOR, 1, "cancelled")
    assert volleyball.set_court_status(seeded, ACTOR, 1, "maintenance")["status"] == "maintenance"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2999-03-02T17:00", "2999-03-02T18:00")
    assert exc.value.code == "volleyball_court_not_available"
