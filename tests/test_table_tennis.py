import sqlite3

import pytest

from harborlog import table_tennis
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def make_hall(
    conn: sqlite3.Connection,
    code: str = "TT1",
    kind: str = "indoor",
    floor: str = "sprung-wood",
    tables: int = 4,
    spectator_seats: int = 120,
    air_conditioned: bool = True,
    bat_sets: int = 16,
    shoe_pairs: int = 16,
    balls_available: int = 36,
    robots: int = 2,
) -> dict[str, object]:
    return table_tennis.create_hall(
        conn,
        ACTOR,
        code=code,
        name="Harbour table tennis hall",
        kind=kind,
        floor=floor,
        tables=tables,
        spectator_seats=spectator_seats,
        air_conditioned=air_conditioned,
        bat_sets=bat_sets,
        shoe_pairs=shoe_pairs,
        balls_available=balls_available,
        robots=robots,
        hourly_cents=3000,
        deposit_cents=5000,
        bat_cents=400,
        ball_cents=120,
        shoe_cents=300,
        robot_cents=900,
    )


def book(
    conn: sqlite3.Connection,
    starts: str,
    ends: str,
    players: int = 4,
    hall_id: int = 1,
    tables_used: int = 2,
    format: str = "singles",
    purpose: str = "match",
    scoring: str = "games-11",
    best_of: int = 5,
    level: str = "all-levels",
    coach: str = "",
    umpire: str = "",
    youngest_age: int = 0,
    ball_type: str = "plastic",
    wind_knots: int = 0,
    bats_used: int = 2,
    balls_used: int = 3,
    shoes_used: int = 2,
    robots_used: int = 0,
) -> dict[str, object]:
    return table_tennis.book_hall(
        conn,
        ACTOR,
        hall_id=hall_id,
        customer_id=1,
        starts_at=starts,
        ends_at=ends,
        players=players,
        tables_used=tables_used,
        format=format,
        purpose=purpose,
        scoring=scoring,
        best_of=best_of,
        level=level,
        coach=coach,
        umpire=umpire,
        youngest_age=youngest_age,
        ball_type=ball_type,
        wind_knots=wind_knots,
        bats_used=bats_used,
        balls_used=balls_used,
        shoes_used=shoes_used,
        robots_used=robots_used,
    )


def test_hall_crud_and_duplicate_code(seeded: sqlite3.Connection) -> None:
    hall = make_hall(seeded)
    assert hall["kind"] == "indoor"
    assert hall["tables"] == 4
    assert hall["capacity"] == 16
    assert hall["air_conditioned"] == 1
    assert table_tennis.get_hall(seeded, 1)["code"] == "TT1"
    make_hall(
        seeded,
        code="TT2",
        kind="outdoor",
        floor="concrete",
        tables=2,
        spectator_seats=0,
        air_conditioned=False,
        bat_sets=8,
        shoe_pairs=8,
        robots=0,
    )
    assert [h["code"] for h in table_tennis.list_halls(seeded, kind="outdoor")] == ["TT2"]
    with pytest.raises(MoorwiseError) as exc:
        make_hall(seeded)
    assert exc.value.code == "duplicate_table_tennis_code"


def test_hall_validation(seeded: sqlite3.Connection) -> None:
    for kwargs, code in [
        ({"kind": "covered"}, "invalid_choice"),
        ({"floor": "grass"}, "invalid_choice"),
        # Sprung wood is a hall floor.
        (
            {"kind": "outdoor", "air_conditioned": False},
            "table_tennis_wood_floor_needs_indoor",
        ),
        ({"tables": 0}, "invalid_table_tennis_tables"),
        ({"tables": 13}, "invalid_table_tennis_tables"),
        ({"tables": True}, "invalid_table_tennis_tables"),
        ({"spectator_seats": 301}, "invalid_table_tennis_spectator_seats"),
        ({"air_conditioned": 1}, "invalid_table_tennis_air_conditioned"),
        (
            {"kind": "outdoor", "floor": "concrete", "air_conditioned": True},
            "table_tennis_air_conditioning_needs_indoor",
        ),
        # Inventory is held to four players per table.
        ({"bat_sets": 17}, "invalid_table_tennis_bat_sets"),
        ({"shoe_pairs": True}, "invalid_table_tennis_shoe_pairs"),
        ({"balls_available": 73}, "invalid_table_tennis_balls_available"),
        # One robot per table at most.
        ({"robots": 5}, "invalid_table_tennis_robots"),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            make_hall(seeded, **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code
    # Boundaries are allowed: twelve tables, full inventory.
    hall = make_hall(seeded, tables=12, bat_sets=48, shoe_pairs=48, balls_available=72, robots=12)
    assert hall["capacity"] == 48


def test_booking_gates(seeded: sqlite3.Connection) -> None:
    make_hall(seeded)
    make_hall(
        seeded,
        code="TT2",
        kind="outdoor",
        floor="concrete",
        tables=2,
        spectator_seats=0,
        air_conditioned=False,
        bat_sets=8,
        shoe_pairs=8,
        robots=0,
    )
    # Singles is exactly two players per table, doubles four.
    for kwargs, code in [
        ({"players": 3}, "invalid_table_tennis_players"),
        ({"players": 2}, "invalid_table_tennis_players"),
        ({"players": True}, "invalid_table_tennis_players"),
        ({"format": "doubles", "players": 4}, "invalid_table_tennis_players"),
        ({"format": "triples"}, "invalid_choice"),
        ({"purpose": "league"}, "invalid_choice"),
        ({"scoring": "games-15"}, "invalid_choice"),
        ({"level": "pro"}, "invalid_choice"),
        ({"ball_type": "rubber"}, "invalid_choice"),
        ({"best_of": 4}, "invalid_table_tennis_best_of"),
        ({"best_of": 6}, "invalid_table_tennis_best_of"),
        ({"best_of": 9}, "invalid_table_tennis_best_of"),
        ({"tables_used": 0}, "invalid_table_tennis_tables_used"),
        ({"tables_used": 13}, "invalid_table_tennis_tables_used"),
        ({"purpose": "coaching"}, "table_tennis_coaching_needs_coach"),
        ({"level": "advanced"}, "table_tennis_advanced_needs_coach"),
        ({"coach": "x" * 121}, "invalid_table_tennis_coach"),
        ({"umpire": "x" * 121}, "invalid_table_tennis_umpire"),
        ({"purpose": "tournament"}, "table_tennis_tournament_needs_umpire"),
        (
            {"purpose": "tournament", "umpire": "Uma Umpire", "ball_type": "celluloid"},
            "table_tennis_tournament_needs_plastic",
        ),
        (
            {"purpose": "tournament", "umpire": "Uma Umpire", "best_of": 3},
            "table_tennis_tournament_best_of",
        ),
        (
            {
                "purpose": "tournament",
                "umpire": "Uma Umpire",
                "tables_used": 1,
                "players": 2,
                "balls_used": 1,
            },
            "table_tennis_tournament_needs_tables",
        ),
        ({"youngest_age": 5}, "table_tennis_youngest_too_young"),
        ({"youngest_age": 121}, "invalid_table_tennis_youngest_age"),
        ({"wind_knots": 61}, "invalid_table_tennis_wind_knots"),
        ({"balls_used": 0}, "invalid_table_tennis_balls_used"),
        ({"balls_used": 1}, "table_tennis_balls_per_table"),
        ({"bats_used": 5}, "invalid_table_tennis_bats_used"),
        ({"shoes_used": 5}, "invalid_table_tennis_shoes_used"),
        ({"robots_used": 3}, "invalid_table_tennis_robots_used"),
        # A robot never feeds a match.
        (
            {"robots_used": 1, "purpose": "tournament", "umpire": "Uma Umpire"},
            "table_tennis_robot_needs_practice",
        ),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            book(seeded, "2027-03-01T17:00", "2027-03-01T18:00", **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code
    assert table_tennis.list_bookings(seeded) == []
    # Indoors there is no wind to declare.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:00", wind_knots=3)
    assert exc.value.code == "table_tennis_indoor_wind"
    # Past the wind limit the ball will not fly true.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:00", hall_id=2, wind_knots=13)
    assert exc.value.code == "table_tennis_wind_too_strong"
    # More tables than the hall has.
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T17:00",
            "2027-03-01T18:00",
            hall_id=2,
            tables_used=3,
            players=6,
            balls_used=3,
        )
    assert exc.value.code == "table_tennis_tables_exceed_hall"
    assert table_tennis.list_bookings(seeded) == []
    # A best-of-seven is not squeezed into under ninety minutes.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:00", best_of=7)
    assert exc.value.code == "table_tennis_best_of_seven_too_short"
    # Inventory gates: bats, shoes, balls, robots.
    make_hall(seeded, code="TT3", tables=2, bat_sets=1, shoe_pairs=1, balls_available=2, robots=0)
    for kwargs, code in [
        ({"bats_used": 2}, "table_tennis_bats_exceed_hall"),
        ({"bats_used": 1, "shoes_used": 2}, "table_tennis_shoes_exceed_hall"),
        (
            {"bats_used": 1, "shoes_used": 1, "balls_used": 3},
            "table_tennis_balls_exceed_hall",
        ),
        (
            {
                "bats_used": 1,
                "shoes_used": 1,
                "balls_used": 2,
                "purpose": "practice",
                "robots_used": 1,
            },
            "table_tennis_robots_exceed_hall",
        ),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            book(
                seeded,
                "2027-03-01T17:00",
                "2027-03-01T18:00",
                hall_id=3,
                **kwargs,  # type: ignore[arg-type]
            )
        assert exc.value.code == code
    # Outdoor at exactly the wind limit, coaching named, robot feeding.
    booking = book(
        seeded,
        "2027-03-01T17:00",
        "2027-03-01T18:00",
        hall_id=1,
        purpose="coaching",
        coach="Sam Coach",
        level="advanced",
        youngest_age=6,
        robots_used=2,
    )
    assert booking["guests"] == 4
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:30", "2027-03-01T18:30")
    assert exc.value.code == "table_tennis_hall_occupied"
    # Adjacent window does not clash; a tournament on two tables.
    book(
        seeded,
        "2027-03-01T18:00",
        "2027-03-01T19:30",
        purpose="tournament",
        umpire="Uma Umpire",
        best_of=7,
        scoring="games-21",
    )
    book(
        seeded,
        "2027-03-01T19:30",
        "2027-03-01T20:30",
        hall_id=2,
        wind_knots=12,
        ball_type="celluloid",
    )
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-02T17:00", "2027-03-02T21:01")
    assert exc.value.code == "table_tennis_booking_too_long"
    # Exactly four hours is allowed.
    book(seeded, "2027-03-02T17:00", "2027-03-02T21:00", best_of=7)


def test_invoice_deposit_and_report(seeded: sqlite3.Connection) -> None:
    make_hall(seeded)
    booking = book(
        seeded,
        "2027-03-01T17:00",
        "2027-03-01T18:30",
        purpose="practice",
        shoes_used=4,
        robots_used=1,
    )
    assert booking["bat_cents"] == 400
    assert booking["ball_cents"] == 120
    assert booking["shoe_cents"] == 300
    assert booking["robot_cents"] == 900
    table_tennis.transition_booking(seeded, ACTOR, 1, "completed")
    invoice = table_tennis.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    # 1.5h bills 2 started hours at 3000, 2 bats at 400, 3 balls
    # at 120, 4 shoe pairs at 300, 1 robot at 900.
    assert invoice["total_cents"] == 6000 + 800 + 360 + 1200 + 900
    with pytest.raises(MoorwiseError) as exc:
        table_tennis.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    assert exc.value.code == "table_tennis_booking_already_invoiced"
    table_tennis.settle_deposit(seeded, ACTOR, 1, "forfeited")
    report = table_tennis.table_tennis_report(seeded)
    assert report["halls"] == 1
    assert report["halls_by_kind"] == {"indoor": 1, "outdoor": 0}
    assert report["halls_by_floor"] == {"sprung-wood": 1, "synthetic": 0, "concrete": 0}
    assert report["air_conditioned_halls"] == 1
    assert report["tables"] == 4
    assert report["spectator_seats"] == 120
    assert report["bat_sets"] == 16
    assert report["shoe_pairs"] == 16
    assert report["balls_available"] == 36
    assert report["robots"] == 2
    assert report["players"] == 4
    assert report["tables_used"] == 2
    assert report["bats_used"] == 2
    assert report["balls_used"] == 3
    assert report["shoes_used"] == 4
    assert report["robots_used"] == 1
    assert report["bookings_by_format"] == {"singles": 1, "doubles": 0}
    assert report["bookings_by_purpose"] == {
        "match": 0,
        "practice": 1,
        "coaching": 0,
        "tournament": 0,
    }
    assert report["bookings_by_scoring"] == {"games-11": 1, "games-21": 0}
    assert report["bookings_by_ball_type"] == {"plastic": 1, "celluloid": 0}
    assert report["bookings_by_level"] == {
        "beginner": 0,
        "intermediate": 0,
        "advanced": 0,
        "all-levels": 1,
    }
    assert report["deposits_forfeited_cents"] == 5000


def test_cancelled_deposit_rules(seeded: sqlite3.Connection) -> None:
    make_hall(seeded)
    book(seeded, "2027-03-01T17:00", "2027-03-01T18:00")
    table_tennis.transition_booking(seeded, ACTOR, 1, "cancelled")
    with pytest.raises(MoorwiseError) as exc:
        table_tennis.settle_deposit(seeded, ACTOR, 1, "forfeited")
    assert exc.value.code == "table_tennis_deposit_forfeit_needs_completed"
    table_tennis.settle_deposit(seeded, ACTOR, 1, "returned")
    with pytest.raises(MoorwiseError) as exc:
        table_tennis.settle_deposit(seeded, ACTOR, 1, "returned")
    assert exc.value.code == "table_tennis_deposit_already_settled"
    # The cancelled window is free again; doubles on one table
    # with no hire invoices as the hour plus its balls.
    booking = table_tennis.book_hall(
        seeded,
        ACTOR,
        hall_id=1,
        customer_id=1,
        starts_at="2027-03-01T17:00",
        ends_at="2027-03-01T18:00",
        players=4,
        tables_used=1,
        format="doubles",
        balls_used=2,
    )
    assert booking["guests"] == 4
    table_tennis.transition_booking(seeded, ACTOR, 2, "completed")
    invoice = table_tennis.invoice_booking(seeded, ACTOR, booking_id=2, due_date="2027-03-15")
    assert invoice["total_cents"] == 3000 + 240


def test_hall_status_guard(seeded: sqlite3.Connection) -> None:
    make_hall(seeded)
    book(seeded, "2099-03-01T17:00", "2099-03-01T18:00")
    with pytest.raises(MoorwiseError) as exc:
        table_tennis.set_hall_status(seeded, ACTOR, 1, "maintenance")
    assert exc.value.code == "table_tennis_hall_has_future_bookings"
    table_tennis.transition_booking(seeded, ACTOR, 1, "cancelled")
    hall = table_tennis.set_hall_status(seeded, ACTOR, 1, "maintenance")
    assert hall["status"] == "maintenance"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2099-03-02T17:00", "2099-03-02T18:00")
    assert exc.value.code == "table_tennis_hall_not_available"
