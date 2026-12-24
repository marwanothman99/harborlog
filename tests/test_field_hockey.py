from __future__ import annotations

import sqlite3

import pytest

from harborlog import field_hockey
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def make_pitch(
    conn: sqlite3.Connection,
    code: str = "FH1",
    kind: str = "outdoor",
    pitch_size: str = "full",
    surface: str = "water-based",
    capacity: int = 30,
    length_cm: int = 9140,
    width_cm: int = 5500,
    ceiling_cm: int = 0,
    goals: int = 2,
    spectator_seats: int = 500,
    floodlit: bool = True,
    scoreboard: bool = True,
    video_umpire: bool = True,
    watering_system: bool = True,
    dugouts: int = 2,
    balls_available: int = 24,
    stick_sets: int = 30,
    shin_guard_sets: int = 30,
    bib_sets: int = 30,
    keeper_kits: int = 4,
) -> dict[str, object]:
    return field_hockey.create_pitch(
        conn,
        ACTOR,
        code=code,
        name="Harbour field hockey pitch",
        kind=kind,
        pitch_size=pitch_size,
        surface=surface,
        capacity=capacity,
        length_cm=length_cm,
        width_cm=width_cm,
        ceiling_cm=ceiling_cm,
        goals=goals,
        spectator_seats=spectator_seats,
        floodlit=floodlit,
        scoreboard=scoreboard,
        video_umpire=video_umpire,
        watering_system=watering_system,
        dugouts=dugouts,
        balls_available=balls_available,
        stick_sets=stick_sets,
        shin_guard_sets=shin_guard_sets,
        bib_sets=bib_sets,
        keeper_kits=keeper_kits,
        hourly_cents=4000,
        deposit_cents=8000,
        ball_cents=250,
        stick_cents=500,
        shin_guard_cents=200,
        bib_cents=150,
        keeper_kit_cents=1000,
    )


def make_training_pitch(conn: sqlite3.Connection, code: str = "FH2") -> dict[str, object]:
    return make_pitch(
        conn,
        code=code,
        pitch_size="training",
        surface="sand-dressed",
        capacity=20,
        length_cm=4000,
        width_cm=3000,
        goals=1,
        spectator_seats=0,
        floodlit=False,
        scoreboard=False,
        video_umpire=False,
        watering_system=False,
        dugouts=0,
        stick_sets=20,
        shin_guard_sets=20,
        bib_sets=20,
    )


def book(
    conn: sqlite3.Connection,
    starts: str,
    ends: str,
    players: int = 22,
    pitch_id: int = 1,
    format: str = "11v11",
    purpose: str = "match",
    division: str = "mixed",
    level: str = "intermediate",
    coach: str = "",
    umpire: str = "Uma Umpire",
    second_umpire: str = "",
    youngest_age: int = 0,
    quarters: int = 4,
    quarter_minutes: int = 15,
    goals_used: int = 2,
    extra_time_minutes: int = 0,
    pitch_watered: bool = True,
    wind_knots: int = 0,
    balls_used: int = 2,
    sticks_used: int = 22,
    shin_guards_used: int = 22,
    bibs_used: int = 22,
    keeper_kits_used: int = 2,
) -> dict[str, object]:
    return field_hockey.book_pitch(
        conn,
        ACTOR,
        pitch_id=pitch_id,
        customer_id=1,
        starts_at=starts,
        ends_at=ends,
        players=players,
        format=format,
        purpose=purpose,
        division=division,
        level=level,
        coach=coach,
        umpire=umpire,
        second_umpire=second_umpire,
        youngest_age=youngest_age,
        quarters=quarters,
        quarter_minutes=quarter_minutes,
        goals_used=goals_used,
        extra_time_minutes=extra_time_minutes,
        pitch_watered=pitch_watered,
        wind_knots=wind_knots,
        balls_used=balls_used,
        sticks_used=sticks_used,
        shin_guards_used=shin_guards_used,
        bibs_used=bibs_used,
        keeper_kits_used=keeper_kits_used,
    )


def test_pitch_crud_and_duplicate_code(seeded: sqlite3.Connection) -> None:
    pitch = make_pitch(seeded)
    assert pitch["pitch_size"] == "full"
    assert pitch["goals"] == 2
    assert pitch["video_umpire"] == 1
    assert pitch["watering_system"] == 1
    assert field_hockey.get_pitch(seeded, 1)["code"] == "FH1"
    make_training_pitch(seeded)
    make_pitch(
        seeded,
        code="FH3",
        kind="indoor",
        pitch_size="training",
        surface="synthetic",
        capacity=16,
        length_cm=4000,
        width_cm=2000,
        ceiling_cm=800,
        goals=1,
        spectator_seats=0,
        floodlit=False,
        scoreboard=False,
        video_umpire=False,
        watering_system=False,
        dugouts=0,
        stick_sets=16,
        shin_guard_sets=16,
        bib_sets=16,
    )
    assert [p["code"] for p in field_hockey.list_pitches(seeded, kind="indoor")] == ["FH3"]
    assert [p["code"] for p in field_hockey.list_pitches(seeded, kind="outdoor")] == [
        "FH1",
        "FH2",
    ]
    with pytest.raises(MoorwiseError) as exc:
        make_pitch(seeded)
    assert exc.value.code == "duplicate_field_hockey_code"


def test_pitch_validation(seeded: sqlite3.Connection) -> None:
    indoor = {
        "kind": "indoor",
        "pitch_size": "training",
        "surface": "synthetic",
        "capacity": 16,
        "length_cm": 4000,
        "width_cm": 2000,
        "ceiling_cm": 800,
        "goals": 1,
        "floodlit": False,
        "watering_system": False,
        "stick_sets": 16,
        "shin_guard_sets": 16,
        "bib_sets": 16,
    }
    cases: list[tuple[dict[str, object], str]] = [
        ({"kind": "indoor"}, "field_hockey_indoor_needs_training_pitch"),
        ({**indoor, "surface": "hybrid"}, "field_hockey_indoor_needs_synthetic"),
        ({"capacity": 21}, "invalid_field_hockey_capacity"),
        ({"capacity": 41}, "invalid_field_hockey_capacity"),
        ({"capacity": True}, "invalid_field_hockey_capacity"),
        ({"length_cm": 8499}, "invalid_field_hockey_length_cm"),
        ({"length_cm": 9201}, "invalid_field_hockey_length_cm"),
        ({"width_cm": 4999}, "invalid_field_hockey_width_cm"),
        ({"width_cm": 5601}, "invalid_field_hockey_width_cm"),
        ({"goals": 0}, "invalid_field_hockey_goals"),
        ({"goals": 3}, "invalid_field_hockey_goals"),
        ({"goals": 1}, "invalid_field_hockey_goals"),
        ({"ceiling_cm": 800}, "invalid_field_hockey_ceiling_cm"),
        ({**indoor, "ceiling_cm": 499}, "invalid_field_hockey_ceiling_cm"),
        ({**indoor, "ceiling_cm": 1201}, "invalid_field_hockey_ceiling_cm"),
        ({"spectator_seats": 1001}, "invalid_field_hockey_spectator_seats"),
        ({"floodlit": 1}, "invalid_field_hockey_floodlit"),
        ({**indoor, "floodlit": True}, "field_hockey_indoor_not_floodlit"),
        ({"scoreboard": 1}, "invalid_field_hockey_scoreboard"),
        ({"video_umpire": 1}, "invalid_field_hockey_video_umpire"),
        (
            {"scoreboard": False, "video_umpire": True},
            "field_hockey_video_umpire_needs_scoreboard",
        ),
        ({"watering_system": 1}, "invalid_field_hockey_watering_system"),
        (
            {"surface": "sand-dressed", "watering_system": True},
            "field_hockey_watering_needs_watered_turf",
        ),
        ({"dugouts": 5}, "invalid_field_hockey_dugouts"),
        ({"balls_available": 37}, "invalid_field_hockey_balls_available"),
        ({"stick_sets": 31}, "invalid_field_hockey_stick_sets"),
        ({"shin_guard_sets": True}, "invalid_field_hockey_shin_guard_sets"),
        ({"bib_sets": 31}, "invalid_field_hockey_bib_sets"),
        ({"keeper_kits": 5}, "invalid_field_hockey_keeper_kits"),
    ]
    for overrides, code in cases:
        with pytest.raises(MoorwiseError) as exc:
            make_pitch(seeded, **overrides)  # type: ignore[arg-type]
        assert exc.value.code == code, overrides
    assert field_hockey.list_pitches(seeded) == []


def test_booking_gates(seeded: sqlite3.Connection) -> None:
    make_pitch(seeded)
    cases: list[tuple[dict[str, object], str]] = [
        ({"coach": "x" * 121}, "invalid_field_hockey_coach"),
        ({"umpire": "x" * 121}, "invalid_field_hockey_umpire"),
        ({"second_umpire": "x" * 121}, "invalid_field_hockey_second_umpire"),
        ({"pitch_watered": 1}, "invalid_field_hockey_pitch_watered"),
        (
            {"format": "goalkeeper-practice", "players": 4, "goals_used": 1},
            "field_hockey_goalkeeper_practice_not_competitive",
        ),
        (
            {
                "format": "goalkeeper-practice",
                "purpose": "tournament",
                "players": 4,
                "goals_used": 1,
            },
            "field_hockey_goalkeeper_practice_not_competitive",
        ),
        (
            {"format": "7v7", "purpose": "tournament", "players": 14},
            "field_hockey_tournament_needs_11v11",
        ),
        ({"purpose": "coaching"}, "field_hockey_coaching_needs_coach"),
        ({"umpire": ""}, "field_hockey_match_needs_umpire"),
        (
            {"purpose": "tournament", "umpire": ""},
            "field_hockey_match_needs_umpire",
        ),
        ({"purpose": "tournament"}, "field_hockey_tournament_needs_second_umpire"),
        (
            {"purpose": "tournament", "second_umpire": "Uma Umpire"},
            "field_hockey_umpires_must_differ",
        ),
        (
            {
                "purpose": "tournament",
                "level": "beginner",
                "second_umpire": "Ulf Umpire",
            },
            "field_hockey_tournament_not_beginner",
        ),
        ({"level": "advanced"}, "field_hockey_advanced_needs_coach"),
        ({"players": 21}, "invalid_field_hockey_players"),
        ({"players": 41}, "invalid_field_hockey_players"),
        ({"players": True}, "invalid_field_hockey_players"),
        ({"youngest_age": 121}, "invalid_field_hockey_youngest_age"),
        ({"youngest_age": 5}, "field_hockey_player_too_young"),
        ({"division": "junior"}, "field_hockey_junior_needs_youngest_age"),
        (
            {"division": "junior", "youngest_age": 18},
            "field_hockey_junior_needs_youngest_age",
        ),
        (
            {"division": "masters", "youngest_age": 34},
            "field_hockey_masters_needs_35",
        ),
        ({"youngest_age": 10}, "field_hockey_junior_needs_coach"),
        ({"quarters": 0}, "invalid_field_hockey_quarters"),
        ({"quarters": 5}, "invalid_field_hockey_quarters"),
        ({"quarters": 3}, "invalid_field_hockey_quarters"),
        ({"quarter_minutes": 9}, "invalid_field_hockey_quarter_minutes"),
        ({"quarter_minutes": 11}, "invalid_field_hockey_quarter_minutes"),
        ({"quarter_minutes": 12}, "invalid_field_hockey_quarter_minutes"),
        (
            {
                "format": "7v7",
                "purpose": "coaching",
                "players": 14,
                "coach": "Sam Coach",
                "youngest_age": 10,
                "quarter_minutes": 15,
            },
            "invalid_field_hockey_quarter_minutes",
        ),
        ({"goals_used": 0}, "invalid_field_hockey_goals_used"),
        ({"goals_used": 3}, "invalid_field_hockey_goals_used"),
        ({"goals_used": 1}, "invalid_field_hockey_goals_used"),
        ({"extra_time_minutes": 11}, "invalid_field_hockey_extra_time_minutes"),
        ({"extra_time_minutes": 7}, "invalid_field_hockey_extra_time"),
        ({"extra_time_minutes": 5}, "field_hockey_extra_time_needs_tournament"),
        ({"wind_knots": 61}, "invalid_field_hockey_wind_knots"),
        ({"balls_used": 0}, "invalid_field_hockey_balls_used"),
        ({"balls_used": 19}, "invalid_field_hockey_balls_used"),
        ({"sticks_used": 23}, "invalid_field_hockey_sticks_used"),
        ({"shin_guards_used": 23}, "invalid_field_hockey_shin_guards_used"),
        ({"bibs_used": 23}, "invalid_field_hockey_bibs_used"),
        ({"keeper_kits_used": 23}, "invalid_field_hockey_keeper_kits_used"),
        ({"keeper_kits_used": 3}, "invalid_field_hockey_keeper_kits_used"),
    ]
    for overrides, code in cases:
        with pytest.raises(MoorwiseError) as exc:
            book(seeded, "2027-03-01T17:00", "2027-03-01T18:30", **overrides)  # type: ignore[arg-type]
        assert exc.value.code == code, overrides
    assert field_hockey.list_bookings(seeded) == []
    # A match window must hold 4x15 plus fifteen minutes of breaks.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:00")
    assert exc.value.code == "field_hockey_window_too_short"
    # A tournament with extra time must hold 4x15+10 plus twenty-five.
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T17:00",
            "2027-03-01T18:30",
            purpose="tournament",
            second_umpire="Ulf Umpire",
            extra_time_minutes=10,
        )
    assert exc.value.code == "field_hockey_window_too_short"
    assert field_hockey.list_bookings(seeded) == []


def test_pitch_booking_gates(seeded: sqlite3.Connection) -> None:
    make_pitch(seeded)
    make_training_pitch(seeded)
    make_pitch(
        seeded,
        code="FH3",
        pitch_size="half",
        capacity=28,
        length_cm=4600,
        width_cm=5500,
        stick_sets=28,
        shin_guard_sets=28,
        bib_sets=28,
    )
    make_pitch(seeded, code="FH4", video_umpire=False)
    make_pitch(
        seeded,
        code="FH5",
        balls_available=1,
        stick_sets=1,
        shin_guard_sets=1,
        bib_sets=1,
        keeper_kits=1,
    )
    make_pitch(
        seeded,
        code="FH6",
        kind="indoor",
        pitch_size="training",
        surface="synthetic",
        capacity=16,
        length_cm=4000,
        width_cm=2000,
        ceiling_cm=800,
        goals=1,
        floodlit=False,
        watering_system=False,
        stick_sets=16,
        shin_guard_sets=16,
        bib_sets=16,
    )

    def refused(code: str, **overrides: object) -> None:
        with pytest.raises(MoorwiseError) as exc:
            book(seeded, "2027-03-01T17:00", "2027-03-01T18:30", **overrides)  # type: ignore[arg-type]
        assert exc.value.code == code, overrides

    refused("field_hockey_11v11_needs_full_pitch", pitch_id=3)
    refused(
        "field_hockey_7v7_needs_half_pitch",
        pitch_id=2,
        players=14,
        format="7v7",
        purpose="practice",
        pitch_watered=False,
        sticks_used=14,
        shin_guards_used=14,
        bibs_used=14,
    )
    refused(
        "field_hockey_goals_exceed_pitch",
        pitch_id=2,
        players=10,
        format="5v5",
        purpose="practice",
        pitch_watered=False,
        sticks_used=10,
        shin_guards_used=10,
        bibs_used=10,
    )
    refused(
        "field_hockey_match_needs_scoreboard",
        pitch_id=2,
        players=10,
        format="5v5",
        goals_used=1,
        pitch_watered=False,
        sticks_used=10,
        shin_guards_used=10,
        bibs_used=10,
    )
    refused(
        "field_hockey_tournament_needs_video_umpire",
        pitch_id=4,
        purpose="tournament",
        second_umpire="Ulf Umpire",
    )
    refused(
        "field_hockey_pitch_not_watered",
        pitch_id=2,
        players=10,
        format="5v5",
        purpose="practice",
        goals_used=1,
        sticks_used=10,
        shin_guards_used=10,
        bibs_used=10,
    )
    refused("field_hockey_water_based_needs_watering", pitch_watered=False)
    refused(
        "field_hockey_indoor_wind",
        pitch_id=6,
        players=10,
        format="5v5",
        purpose="practice",
        goals_used=1,
        pitch_watered=False,
        wind_knots=5,
        sticks_used=10,
        shin_guards_used=10,
        bibs_used=10,
    )
    refused(
        "field_hockey_wind_too_strong",
        purpose="practice",
        wind_knots=26,
    )
    # An unlit outdoor pitch closes at 19:00, across midnight too.
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T18:30",
            "2027-03-01T19:30",
            pitch_id=2,
            players=10,
            format="5v5",
            purpose="practice",
            goals_used=1,
            pitch_watered=False,
            sticks_used=10,
            shin_guards_used=10,
            bibs_used=10,
        )
    assert exc.value.code == "field_hockey_pitch_not_floodlit"
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T23:30",
            "2027-03-02T00:30",
            pitch_id=2,
            players=10,
            format="5v5",
            purpose="practice",
            goals_used=1,
            pitch_watered=False,
            sticks_used=10,
            shin_guards_used=10,
            bibs_used=10,
        )
    assert exc.value.code == "field_hockey_pitch_not_floodlit"
    for overrides, code in [
        ({"balls_used": 2}, "field_hockey_balls_exceed_pitch"),
        (
            {"balls_used": 1, "sticks_used": 2},
            "field_hockey_sticks_exceed_pitch",
        ),
        (
            {"balls_used": 1, "sticks_used": 1, "shin_guards_used": 2},
            "field_hockey_shin_guards_exceed_pitch",
        ),
        (
            {
                "balls_used": 1,
                "sticks_used": 1,
                "shin_guards_used": 1,
                "bibs_used": 2,
            },
            "field_hockey_bibs_exceed_pitch",
        ),
        (
            {
                "balls_used": 1,
                "sticks_used": 1,
                "shin_guards_used": 1,
                "bibs_used": 1,
                "keeper_kits_used": 2,
            },
            "field_hockey_keeper_kits_exceed_pitch",
        ),
    ]:
        refused(code, pitch_id=5, **overrides)
    assert field_hockey.list_bookings(seeded) == []

    # Outdoor coaching at exactly the wind limit.
    booking = book(
        seeded,
        "2027-03-01T20:00",
        "2027-03-01T20:45",
        purpose="coaching",
        coach="Sam Coach",
        wind_knots=25,
    )
    assert booking["guests"] == 22
    # An unlit pitch booked to exactly closing time is allowed.
    book(
        seeded,
        "2027-03-01T18:00",
        "2027-03-01T19:00",
        pitch_id=2,
        players=10,
        format="5v5",
        purpose="practice",
        goals_used=1,
        pitch_watered=False,
        sticks_used=10,
        shin_guards_used=10,
        bibs_used=10,
    )
    # Juniors coached in short quarters; masters from thirty-five;
    # goalkeepers with extra kits at one goal.
    book(
        seeded,
        "2027-03-01T17:00",
        "2027-03-01T18:00",
        pitch_id=3,
        players=14,
        format="7v7",
        purpose="coaching",
        division="junior",
        coach="Sam Coach",
        youngest_age=10,
        quarter_minutes=12,
        sticks_used=14,
        shin_guards_used=14,
        bibs_used=14,
    )
    book(
        seeded,
        "2027-03-02T17:00",
        "2027-03-02T18:30",
        division="masters",
        youngest_age=35,
    )
    booking = book(
        seeded,
        "2027-03-01T19:00",
        "2027-03-01T20:00",
        players=4,
        format="goalkeeper-practice",
        purpose="coaching",
        coach="Sam Coach",
        quarter_minutes=10,
        goals_used=1,
        balls_used=4,
        sticks_used=0,
        shin_guards_used=0,
        bibs_used=0,
        keeper_kits_used=4,
    )
    assert booking["keeper_kits_used"] == 4


def test_overlap_adjacency_and_max_window(seeded: sqlite3.Connection) -> None:
    make_pitch(seeded)
    # A tournament with extra time in exactly ninety-five minutes,
    # advanced coached.
    book(
        seeded,
        "2027-03-01T17:00",
        "2027-03-01T18:35",
        purpose="tournament",
        level="advanced",
        coach="Sam Coach",
        second_umpire="Ulf Umpire",
        extra_time_minutes=10,
    )
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:30", "2027-03-01T19:00")
    assert exc.value.code == "field_hockey_pitch_occupied"
    # Adjacent window does not clash; exactly 75 minutes holds a match.
    book(seeded, "2027-03-01T18:35", "2027-03-01T19:50")
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-02T17:00", "2027-03-02T21:01")
    assert exc.value.code == "field_hockey_booking_too_long"
    # Exactly four hours is allowed.
    book(seeded, "2027-03-02T17:00", "2027-03-02T21:00")


def test_invoice_deposit_and_report(seeded: sqlite3.Connection) -> None:
    make_pitch(seeded)
    booking = book(seeded, "2027-03-01T17:00", "2027-03-01T18:30")
    assert booking["ball_cents"] == 250
    assert booking["stick_cents"] == 500
    assert booking["shin_guard_cents"] == 200
    assert booking["bib_cents"] == 150
    assert booking["keeper_kit_cents"] == 1000
    field_hockey.transition_booking(seeded, ACTOR, 1, "completed")
    invoice = field_hockey.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    # 1.5h bills 2 started hours at 4000, 2 balls at 250, 22 sticks
    # at 500, 22 shin guards at 200, 22 bibs at 150, 2 kits at 1000.
    assert invoice["total_cents"] == 8000 + 500 + 11000 + 4400 + 3300 + 2000
    with pytest.raises(MoorwiseError) as exc:
        field_hockey.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    assert exc.value.code == "field_hockey_booking_already_invoiced"
    field_hockey.settle_deposit(seeded, ACTOR, 1, "forfeited")
    report = field_hockey.field_hockey_report(seeded)
    assert report["pitches"] == 1
    assert report["pitches_by_kind"] == {"outdoor": 1, "indoor": 0}
    assert report["pitches_by_pitch_size"] == {"full": 1, "half": 0, "training": 0}
    assert report["pitches_by_surface"] == {
        "water-based": 1,
        "sand-dressed": 0,
        "hybrid": 0,
        "synthetic": 0,
    }
    assert report["floodlit_pitches"] == 1
    assert report["scoreboard_pitches"] == 1
    assert report["video_umpire_pitches"] == 1
    assert report["watering_system_pitches"] == 1
    assert report["goals"] == 2
    assert report["spectator_seats"] == 500
    assert report["dugouts"] == 2
    assert report["balls_available"] == 24
    assert report["stick_sets"] == 30
    assert report["shin_guard_sets"] == 30
    assert report["bib_sets"] == 30
    assert report["keeper_kits"] == 4
    assert report["players"] == 22
    assert report["balls_used"] == 2
    assert report["sticks_used"] == 22
    assert report["shin_guards_used"] == 22
    assert report["bibs_used"] == 22
    assert report["keeper_kits_used"] == 2
    assert report["bookings_by_format"] == {
        "11v11": 1,
        "7v7": 0,
        "5v5": 0,
        "goalkeeper-practice": 0,
    }
    assert report["bookings_by_purpose"] == {
        "match": 1,
        "practice": 0,
        "coaching": 0,
        "tournament": 0,
    }
    assert report["bookings_by_division"] == {
        "men": 0,
        "women": 0,
        "mixed": 1,
        "junior": 0,
        "masters": 0,
    }
    assert report["bookings_by_level"] == {
        "beginner": 0,
        "intermediate": 1,
        "advanced": 0,
        "all-levels": 0,
    }
    assert report["deposits_forfeited_cents"] == 8000


def test_cancelled_deposit_rules(seeded: sqlite3.Connection) -> None:
    make_pitch(seeded)
    book(seeded, "2027-03-01T17:00", "2027-03-01T18:30")
    field_hockey.transition_booking(seeded, ACTOR, 1, "cancelled")
    with pytest.raises(MoorwiseError) as exc:
        field_hockey.settle_deposit(seeded, ACTOR, 1, "forfeited")
    assert exc.value.code == "field_hockey_deposit_forfeit_needs_completed"
    field_hockey.settle_deposit(seeded, ACTOR, 1, "returned")
    with pytest.raises(MoorwiseError) as exc:
        field_hockey.settle_deposit(seeded, ACTOR, 1, "returned")
    assert exc.value.code == "field_hockey_deposit_already_settled"
    # The cancelled window is free again; hire-free goalkeeper
    # practice invoices as the hour plus its one ball.
    booking = field_hockey.book_pitch(
        seeded,
        ACTOR,
        pitch_id=1,
        customer_id=1,
        starts_at="2027-03-01T17:00",
        ends_at="2027-03-01T18:00",
        players=2,
        format="goalkeeper-practice",
        purpose="practice",
        quarter_minutes=10,
        goals_used=1,
        pitch_watered=True,
        balls_used=1,
        sticks_used=0,
        shin_guards_used=0,
        bibs_used=0,
        keeper_kits_used=0,
    )
    assert booking["id"] == 2
    field_hockey.transition_booking(seeded, ACTOR, 2, "completed")
    invoice = field_hockey.invoice_booking(seeded, ACTOR, booking_id=2, due_date="2027-03-15")
    assert invoice["total_cents"] == 4000 + 250


def test_pitch_status_guard(seeded: sqlite3.Connection) -> None:
    make_pitch(seeded)
    book(seeded, "2999-03-01T17:00", "2999-03-01T18:30")
    with pytest.raises(MoorwiseError) as exc:
        field_hockey.set_pitch_status(seeded, ACTOR, 1, "maintenance")
    assert exc.value.code == "field_hockey_pitch_has_future_bookings"
    field_hockey.transition_booking(seeded, ACTOR, 1, "cancelled")
    assert field_hockey.set_pitch_status(seeded, ACTOR, 1, "maintenance")["status"] == (
        "maintenance"
    )
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2999-03-02T17:00", "2999-03-02T18:30")
    assert exc.value.code == "field_hockey_pitch_not_available"
