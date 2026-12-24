import sqlite3

import pytest

from harborlog import lacrosse
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def make_field(
    conn: sqlite3.Connection,
    code: str = "LX1",
    kind: str = "outdoor",
    surface: str = "turf",
    capacity: int = 24,
    length_cm: int = 10000,
    width_cm: int = 5500,
    ceiling_cm: int = 0,
    goals: int = 2,
    spectator_seats: int = 300,
    floodlit: bool = True,
    scoreboard: bool = True,
    shot_clock: bool = True,
    boards: bool = False,
    balls_available: int = 24,
    stick_sets: int = 24,
    helmet_sets: int = 24,
    glove_pairs: int = 24,
    goalie_sets: int = 2,
) -> dict[str, object]:
    return lacrosse.create_field(
        conn,
        ACTOR,
        code=code,
        name="Harbour lacrosse field",
        kind=kind,
        surface=surface,
        capacity=capacity,
        length_cm=length_cm,
        width_cm=width_cm,
        ceiling_cm=ceiling_cm,
        goals=goals,
        spectator_seats=spectator_seats,
        floodlit=floodlit,
        scoreboard=scoreboard,
        shot_clock=shot_clock,
        boards=boards,
        balls_available=balls_available,
        stick_sets=stick_sets,
        helmet_sets=helmet_sets,
        glove_pairs=glove_pairs,
        goalie_sets=goalie_sets,
        hourly_cents=4000,
        deposit_cents=6000,
        ball_cents=150,
        stick_cents=500,
        helmet_cents=700,
        glove_cents=300,
        goalie_cents=900,
    )


def make_box(
    conn: sqlite3.Connection,
    code: str = "LX2",
    ceiling_cm: int = 900,
    floodlit: bool = False,
    boards: bool = True,
) -> dict[str, object]:
    return make_field(
        conn,
        code=code,
        kind="box",
        surface="sport-court",
        capacity=16,
        length_cm=5800,
        width_cm=2500,
        ceiling_cm=ceiling_cm,
        spectator_seats=100,
        floodlit=floodlit,
        boards=boards,
        stick_sets=16,
        helmet_sets=16,
        glove_pairs=16,
    )


def make_indoor(
    conn: sqlite3.Connection,
    code: str = "LX3",
    ceiling_cm: int = 900,
    floodlit: bool = False,
    boards: bool = False,
) -> dict[str, object]:
    return make_field(
        conn,
        code=code,
        kind="indoor",
        surface="turf",
        capacity=16,
        length_cm=7000,
        width_cm=3500,
        ceiling_cm=ceiling_cm,
        floodlit=floodlit,
        boards=boards,
        stick_sets=16,
        helmet_sets=16,
        glove_pairs=16,
    )


def book(
    conn: sqlite3.Connection,
    starts: str,
    ends: str,
    players: int = 20,
    field_id: int = 1,
    format: str = "tens",
    purpose: str = "match",
    division: str = "men",
    contact: str = "full",
    level: str = "all-levels",
    coach: str = "",
    referee: str = "Rae Referee",
    youngest_age: int = 0,
    periods: int = 4,
    period_minutes: int = 12,
    goals_used: int = 2,
    wind_knots: int = 0,
    balls_used: int = 2,
    sticks_used: int = 20,
    helmets_used: int = 20,
    gloves_used: int = 10,
    goalie_sets_used: int = 1,
) -> dict[str, object]:
    return lacrosse.book_field(
        conn,
        ACTOR,
        field_id=field_id,
        customer_id=1,
        starts_at=starts,
        ends_at=ends,
        players=players,
        format=format,
        purpose=purpose,
        division=division,
        contact=contact,
        level=level,
        coach=coach,
        referee=referee,
        youngest_age=youngest_age,
        periods=periods,
        period_minutes=period_minutes,
        goals_used=goals_used,
        wind_knots=wind_knots,
        balls_used=balls_used,
        sticks_used=sticks_used,
        helmets_used=helmets_used,
        gloves_used=gloves_used,
        goalie_sets_used=goalie_sets_used,
    )


def test_field_crud_and_duplicate_code(seeded: sqlite3.Connection) -> None:
    field = make_field(seeded)
    assert field["kind"] == "outdoor"
    assert field["length_cm"] == 10000
    assert lacrosse.get_field(seeded, 1)["code"] == "LX1"
    make_box(seeded)
    make_indoor(seeded)
    assert [f["code"] for f in lacrosse.list_fields(seeded, kind="box")] == ["LX2"]
    with pytest.raises(MoorwiseError) as exc:
        make_field(seeded)
    assert exc.value.code == "duplicate_lacrosse_code"


def test_field_validation(seeded: sqlite3.Connection) -> None:
    for kwargs, code in [
        ({"kind": "covered"}, "invalid_choice"),
        ({"surface": "sand"}, "invalid_choice"),
        # Each surface is built for the kinds it can carry.
        ({"surface": "sport-court"}, "lacrosse_surface_needs_kind"),
        ({"surface": "concrete"}, "lacrosse_surface_needs_kind"),
        ({"kind": "box", "surface": "grass"}, "lacrosse_surface_needs_kind"),
        # The shape ranges do not overlap between kinds.
        ({"capacity": 19}, "invalid_lacrosse_capacity"),
        ({"capacity": 31}, "invalid_lacrosse_capacity"),
        ({"capacity": True}, "invalid_lacrosse_capacity"),
        ({"length_cm": 8999}, "invalid_lacrosse_length_cm"),
        ({"length_cm": 11001}, "invalid_lacrosse_length_cm"),
        ({"width_cm": 5499}, "invalid_lacrosse_width_cm"),
        ({"width_cm": 6001}, "invalid_lacrosse_width_cm"),
        # Outdoors there is no ceiling to record.
        ({"ceiling_cm": 900}, "invalid_lacrosse_ceiling_cm"),
        ({"goals": 0}, "invalid_lacrosse_goals"),
        ({"goals": 3}, "invalid_lacrosse_goals"),
        ({"spectator_seats": 1001}, "invalid_lacrosse_spectator_seats"),
        ({"floodlit": 1}, "invalid_lacrosse_floodlit"),
        ({"scoreboard": 1}, "invalid_lacrosse_scoreboard"),
        ({"shot_clock": 1}, "invalid_lacrosse_shot_clock"),
        ({"scoreboard": False}, "lacrosse_shot_clock_needs_scoreboard"),
        ({"boards": 1}, "invalid_lacrosse_boards"),
        ({"boards": True}, "lacrosse_boards_only_box"),
        ({"balls_available": 25}, "invalid_lacrosse_balls_available"),
        ({"stick_sets": 25}, "invalid_lacrosse_stick_sets"),
        ({"helmet_sets": 25}, "invalid_lacrosse_helmet_sets"),
        ({"glove_pairs": True}, "invalid_lacrosse_glove_pairs"),
        ({"goalie_sets": 3}, "invalid_lacrosse_goalie_sets"),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            make_field(seeded, **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code
    # Indoor and box shapes, ceilings, floodlights and boards.
    for kwargs, code in [
        ({"ceiling_cm": 599}, "invalid_lacrosse_ceiling_cm"),
        ({"ceiling_cm": 1501}, "invalid_lacrosse_ceiling_cm"),
        ({"floodlit": True}, "lacrosse_indoor_not_floodlit"),
        ({"boards": True}, "lacrosse_boards_only_box"),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            make_indoor(seeded, **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code
    for kwargs, code in [
        ({"boards": False}, "lacrosse_box_needs_boards"),
        ({"floodlit": True}, "lacrosse_indoor_not_floodlit"),
        ({"ceiling_cm": 0}, "invalid_lacrosse_ceiling_cm"),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            make_box(seeded, **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code
    # Boundaries are allowed: smallest outdoor field, grass.
    field = make_field(
        seeded,
        surface="grass",
        capacity=20,
        length_cm=9000,
        width_cm=5500,
        spectator_seats=0,
        stick_sets=20,
        helmet_sets=20,
        glove_pairs=20,
    )
    assert field["surface"] == "grass"
    assert field["capacity"] == 20


def test_booking_gates(seeded: sqlite3.Connection) -> None:
    make_field(seeded)
    make_box(seeded)
    make_indoor(seeded)
    for kwargs, code in [
        ({"players": 19}, "invalid_lacrosse_players"),
        ({"players": True}, "invalid_lacrosse_players"),
        ({"format": "fives"}, "invalid_choice"),
        ({"purpose": "league"}, "invalid_choice"),
        ({"division": "coed"}, "invalid_choice"),
        ({"contact": "rough"}, "invalid_choice"),
        ({"level": "pro"}, "invalid_choice"),
        ({"purpose": "coaching", "referee": ""}, "lacrosse_coaching_needs_coach"),
        (
            {"purpose": "tournament", "goalie_sets_used": 2},
            "lacrosse_tournament_needs_coach",
        ),
        ({"referee": ""}, "lacrosse_match_needs_referee"),
        (
            {"purpose": "tournament", "coach": "Sam Coach", "referee": "", "goalie_sets_used": 2},
            "lacrosse_tournament_needs_referee",
        ),
        ({"level": "advanced"}, "lacrosse_advanced_needs_instructor"),
        (
            {
                "purpose": "tournament",
                "level": "beginner",
                "coach": "Sam Coach",
                "goalie_sets_used": 2,
            },
            "lacrosse_beginner_tournament",
        ),
        (
            {
                "purpose": "tournament",
                "format": "sevens",
                "players": 14,
                "coach": "Sam Coach",
                "sticks_used": 14,
                "helmets_used": 14,
                "goalie_sets_used": 2,
            },
            "lacrosse_tournament_format",
        ),
        ({"division": "women"}, "lacrosse_full_contact_division"),
        ({"youngest_age": 5}, "lacrosse_too_young"),
        (
            {"youngest_age": 10, "contact": "limited"},
            "lacrosse_junior_needs_coach",
        ),
        ({"youngest_age": 121}, "invalid_lacrosse_youngest_age"),
        (
            {"division": "junior", "contact": "limited"},
            "lacrosse_junior_division_age",
        ),
        (
            {"division": "junior", "contact": "limited", "youngest_age": 18},
            "lacrosse_junior_division_age",
        ),
        ({"youngest_age": 13, "coach": "Sam Coach"}, "lacrosse_full_contact_age"),
        ({"coach": "x" * 121}, "invalid_lacrosse_coach"),
        ({"referee": "x" * 121}, "invalid_lacrosse_referee"),
        ({"periods": 0}, "invalid_lacrosse_periods"),
        ({"periods": 5}, "invalid_lacrosse_periods"),
        ({"period_minutes": 7}, "invalid_lacrosse_period_minutes"),
        ({"period_minutes": 9}, "invalid_lacrosse_period_minutes"),
        ({"periods": 3}, "lacrosse_competitive_periods"),
        ({"period_minutes": 8}, "lacrosse_competitive_period_minutes"),
        ({"goals_used": 0}, "invalid_lacrosse_goals_used"),
        ({"goals_used": 1}, "lacrosse_competitive_goals"),
        ({"wind_knots": 61}, "invalid_lacrosse_wind_knots"),
        ({"balls_used": 0}, "invalid_lacrosse_balls_used"),
        ({"sticks_used": 21}, "invalid_lacrosse_sticks_used"),
        ({"helmets_used": 21}, "invalid_lacrosse_helmets_used"),
        ({"gloves_used": 21}, "invalid_lacrosse_gloves_used"),
        ({"goalie_sets_used": 3}, "invalid_lacrosse_goalie_sets_used"),
        ({"helmets_used": 19}, "lacrosse_full_contact_helmets"),
        ({"sticks_used": 19}, "lacrosse_competitive_sticks"),
        ({"goalie_sets_used": 0}, "lacrosse_match_needs_goalie"),
        (
            {"purpose": "tournament", "coach": "Sam Coach"},
            "lacrosse_tournament_goalies",
        ),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            book(seeded, "2027-03-01T17:00", "2027-03-01T18:30", **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code
    assert lacrosse.list_bookings(seeded) == []
    # Four 12-minute quarters plus breaks do not fit in an hour.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:00")
    assert exc.value.code == "lacrosse_window_too_short"
    # Tens is outdoors, box is in the box, short formats are not.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:30", field_id=3)
    assert exc.value.code == "lacrosse_tens_needs_outdoor"
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T17:00",
            "2027-03-01T18:30",
            format="box",
            players=12,
            sticks_used=12,
            helmets_used=12,
        )
    assert exc.value.code == "lacrosse_box_needs_box"
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T17:00",
            "2027-03-01T18:30",
            field_id=2,
            format="sixes",
            players=12,
            sticks_used=12,
            helmets_used=12,
        )
    assert exc.value.code == "lacrosse_short_format_not_box"
    # One goal cannot hold a match; no scoreboard, no match;
    # no shot clock, no tournament.
    make_field(seeded, code="LX4", goals=1)
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:30", field_id=4)
    assert exc.value.code == "lacrosse_goals_exceed_field"
    make_field(seeded, code="LX5", scoreboard=False, shot_clock=False)
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:30", field_id=5)
    assert exc.value.code == "lacrosse_match_needs_scoreboard"
    make_field(seeded, code="LX6", shot_clock=False)
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T17:00",
            "2027-03-01T18:30",
            field_id=6,
            purpose="tournament",
            coach="Sam Coach",
            goalie_sets_used=2,
        )
    assert exc.value.code == "lacrosse_tournament_needs_shot_clock"
    # Indoors and in the box there is no wind to declare.
    for field_id in (2, 3):
        with pytest.raises(MoorwiseError) as exc:
            book(
                seeded,
                "2027-03-01T17:00",
                "2027-03-01T18:30",
                field_id=field_id,
                format="box" if field_id == 2 else "sixes",
                players=12,
                sticks_used=12,
                helmets_used=12,
                wind_knots=3,
            )
        assert exc.value.code == "lacrosse_indoor_wind"
    # Past the wind limit a pass will not fly true.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:30", wind_knots=26)
    assert exc.value.code == "lacrosse_wind_too_strong"
    # An unlit outdoor field closes at dusk, same day or not.
    make_field(seeded, code="LX7", floodlit=False)
    for starts, ends in (
        ("2027-03-01T17:30", "2027-03-01T19:30"),
        ("2027-03-01T22:00", "2027-03-02T00:30"),
    ):
        with pytest.raises(MoorwiseError) as exc:
            book(seeded, starts, ends, field_id=7)
        assert exc.value.code == "lacrosse_field_not_floodlit"
    assert lacrosse.list_bookings(seeded) == []
    # Inventory gates: balls, sticks, helmets, gloves, goalies.
    make_field(
        seeded,
        code="LX8",
        balls_available=1,
        stick_sets=19,
        helmet_sets=19,
        glove_pairs=9,
        goalie_sets=0,
    )
    for kwargs, code in [
        ({"balls_used": 2}, "lacrosse_balls_exceed_field"),
        ({"balls_used": 1}, "lacrosse_sticks_exceed_field"),
        (
            {
                "balls_used": 1,
                "sticks_used": 19,
                "purpose": "practice",
                "referee": "",
                "helmets_used": 20,
                "goalie_sets_used": 0,
            },
            "lacrosse_helmets_exceed_field",
        ),
        (
            {
                "balls_used": 1,
                "sticks_used": 19,
                "purpose": "practice",
                "referee": "",
                "helmets_used": 19,
                "contact": "limited",
                "goalie_sets_used": 0,
            },
            "lacrosse_gloves_exceed_field",
        ),
        (
            {
                "balls_used": 1,
                "sticks_used": 19,
                "purpose": "practice",
                "referee": "",
                "helmets_used": 19,
                "contact": "limited",
                "gloves_used": 9,
            },
            "lacrosse_goalie_sets_exceed_field",
        ),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            book(
                seeded,
                "2027-03-01T17:00",
                "2027-03-01T18:30",
                field_id=8,
                **kwargs,  # type: ignore[arg-type]
            )
        assert exc.value.code == code
    # Box at exactly the wind-free indoor close, then overlap.
    booking = book(
        seeded,
        "2027-03-01T17:00",
        "2027-03-01T18:30",
        field_id=2,
        format="box",
        players=12,
        sticks_used=12,
        helmets_used=12,
        purpose="tournament",
        coach="Sam Coach",
        goalie_sets_used=2,
    )
    assert booking["guests"] == 12
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T18:00",
            "2027-03-01T19:30",
            field_id=2,
            format="box",
            players=12,
            sticks_used=12,
            helmets_used=12,
        )
    assert exc.value.code == "lacrosse_field_occupied"
    # Adjacent outdoor match at exactly the wind limit after dusk
    # on the floodlit field.
    book(
        seeded,
        "2027-03-01T18:30",
        "2027-03-01T20:00",
        wind_knots=25,
        purpose="tournament",
        level="advanced",
        coach="Sam Coach",
        goalie_sets_used=2,
    )
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-02T17:00", "2027-03-02T21:01")
    assert exc.value.code == "lacrosse_booking_too_long"
    # Exactly four hours is allowed.
    book(seeded, "2027-03-02T17:00", "2027-03-02T21:00")
    # Junior limited-contact coaching indoors, youngest declared.
    junior = book(
        seeded,
        "2027-03-03T17:00",
        "2027-03-03T18:00",
        field_id=3,
        format="sixes",
        players=12,
        purpose="coaching",
        division="junior",
        contact="limited",
        coach="Sam Coach",
        referee="",
        youngest_age=12,
        periods=2,
        period_minutes=8,
        goals_used=1,
        sticks_used=6,
        helmets_used=6,
        gloves_used=6,
        goalie_sets_used=0,
    )
    assert junior["division"] == "junior"
    # Sevens, women, no-contact practice outdoors.
    sevens = book(
        seeded,
        "2027-03-04T17:00",
        "2027-03-04T18:00",
        players=14,
        format="sevens",
        purpose="practice",
        division="women",
        contact="no-contact",
        referee="",
        periods=1,
        period_minutes=15,
        goals_used=1,
        sticks_used=14,
        helmets_used=0,
        gloves_used=0,
        goalie_sets_used=0,
    )
    assert sevens["format"] == "sevens"


def test_invoice_deposit_and_report(seeded: sqlite3.Connection) -> None:
    make_field(seeded)
    booking = book(seeded, "2027-03-01T17:00", "2027-03-01T18:30")
    assert booking["ball_cents"] == 150
    assert booking["stick_cents"] == 500
    assert booking["helmet_cents"] == 700
    assert booking["glove_cents"] == 300
    assert booking["goalie_cents"] == 900
    lacrosse.transition_booking(seeded, ACTOR, 1, "completed")
    invoice = lacrosse.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    # 1.5h bills 2 started hours at 4000, 2 balls at 150, 20 sticks
    # at 500, 20 helmets at 700, 10 glove pairs at 300, 1 goalie
    # set at 900.
    assert invoice["total_cents"] == 8000 + 300 + 10000 + 14000 + 3000 + 900
    with pytest.raises(MoorwiseError) as exc:
        lacrosse.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    assert exc.value.code == "lacrosse_booking_already_invoiced"
    lacrosse.settle_deposit(seeded, ACTOR, 1, "forfeited")
    report = lacrosse.lacrosse_report(seeded)
    assert report["fields"] == 1
    assert report["fields_by_kind"] == {"outdoor": 1, "indoor": 0, "box": 0}
    assert report["fields_by_surface"] == {
        "grass": 0,
        "turf": 1,
        "sport-court": 0,
        "concrete": 0,
    }
    assert report["floodlit_fields"] == 1
    assert report["scoreboard_fields"] == 1
    assert report["shot_clock_fields"] == 1
    assert report["boarded_fields"] == 0
    assert report["goals"] == 2
    assert report["spectator_seats"] == 300
    assert report["balls_available"] == 24
    assert report["stick_sets"] == 24
    assert report["helmet_sets"] == 24
    assert report["glove_pairs"] == 24
    assert report["goalie_sets"] == 2
    assert report["players"] == 20
    assert report["balls_used"] == 2
    assert report["sticks_used"] == 20
    assert report["helmets_used"] == 20
    assert report["gloves_used"] == 10
    assert report["goalie_sets_used"] == 1
    assert report["bookings_by_format"] == {
        "tens": 1,
        "sevens": 0,
        "sixes": 0,
        "box": 0,
    }
    assert report["bookings_by_purpose"] == {
        "match": 1,
        "practice": 0,
        "coaching": 0,
        "tournament": 0,
    }
    assert report["bookings_by_division"] == {
        "men": 1,
        "women": 0,
        "mixed": 0,
        "junior": 0,
    }
    assert report["bookings_by_contact"] == {
        "full": 1,
        "limited": 0,
        "no-contact": 0,
    }
    assert report["bookings_by_level"] == {
        "beginner": 0,
        "intermediate": 0,
        "advanced": 0,
        "all-levels": 1,
    }
    assert report["deposits_forfeited_cents"] == 6000


def test_cancelled_deposit_rules(seeded: sqlite3.Connection) -> None:
    make_field(seeded)
    book(seeded, "2027-03-01T17:00", "2027-03-01T18:30")
    lacrosse.transition_booking(seeded, ACTOR, 1, "cancelled")
    with pytest.raises(MoorwiseError) as exc:
        lacrosse.settle_deposit(seeded, ACTOR, 1, "forfeited")
    assert exc.value.code == "lacrosse_deposit_forfeit_needs_completed"
    lacrosse.settle_deposit(seeded, ACTOR, 1, "returned")
    with pytest.raises(MoorwiseError) as exc:
        lacrosse.settle_deposit(seeded, ACTOR, 1, "returned")
    assert exc.value.code == "lacrosse_deposit_already_settled"
    # The cancelled window is free again; a hire-free practice
    # invoices as the hour plus its one ball.
    booking = lacrosse.book_field(
        seeded,
        ACTOR,
        field_id=1,
        customer_id=1,
        starts_at="2027-03-01T17:00",
        ends_at="2027-03-01T18:00",
        players=12,
        format="sixes",
        purpose="practice",
        contact="limited",
        periods=1,
        period_minutes=15,
        goals_used=1,
        balls_used=1,
    )
    assert booking["id"] == 2
    lacrosse.transition_booking(seeded, ACTOR, 2, "completed")
    invoice = lacrosse.invoice_booking(seeded, ACTOR, booking_id=2, due_date="2027-03-15")
    assert invoice["total_cents"] == 4000 + 150


def test_field_status_guard(seeded: sqlite3.Connection) -> None:
    make_field(seeded)
    book(seeded, "2999-03-01T17:00", "2999-03-01T18:30")
    with pytest.raises(MoorwiseError) as exc:
        lacrosse.set_field_status(seeded, ACTOR, 1, "maintenance")
    assert exc.value.code == "lacrosse_field_has_future_bookings"
    lacrosse.transition_booking(seeded, ACTOR, 1, "cancelled")
    assert lacrosse.set_field_status(seeded, ACTOR, 1, "maintenance")["status"] == "maintenance"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2999-03-02T17:00", "2999-03-02T18:30")
    assert exc.value.code == "lacrosse_field_not_available"
