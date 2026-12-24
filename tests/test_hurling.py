from __future__ import annotations

import sqlite3

import pytest

from harborlog import hurling
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def make_pitch(
    conn: sqlite3.Connection,
    code: str = "HU1",
    kind: str = "full",
    surface: str = "grass",
    capacity: int = 40,
    length_cm: int = 14500,
    width_cm: int = 9000,
    goals: int = 2,
    changing_rooms: int = 4,
    spectator_seats: int = 1000,
    floodlit: bool = True,
    scoreboard: bool = True,
    goal_nets: bool = True,
    dugouts: int = 2,
    balls_available: int = 24,
    hurley_sets: int = 40,
    helmet_sets: int = 40,
    bib_sets: int = 40,
    boot_pairs: int = 20,
) -> dict[str, object]:
    return hurling.create_pitch(
        conn,
        ACTOR,
        code=code,
        name="Harbour hurling pitch",
        kind=kind,
        surface=surface,
        capacity=capacity,
        length_cm=length_cm,
        width_cm=width_cm,
        goals=goals,
        changing_rooms=changing_rooms,
        spectator_seats=spectator_seats,
        floodlit=floodlit,
        scoreboard=scoreboard,
        goal_nets=goal_nets,
        dugouts=dugouts,
        balls_available=balls_available,
        hurley_sets=hurley_sets,
        helmet_sets=helmet_sets,
        bib_sets=bib_sets,
        boot_pairs=boot_pairs,
        hourly_cents=5000,
        deposit_cents=10000,
        ball_cents=250,
        hurley_cents=600,
        helmet_cents=700,
        bib_cents=150,
        boot_cents=800,
    )


def make_reduced_pitch(conn: sqlite3.Connection, code: str = "HU2") -> dict[str, object]:
    return make_pitch(
        conn,
        code=code,
        kind="reduced",
        surface="hybrid",
        capacity=32,
        length_cm=12000,
        width_cm=7500,
        hurley_sets=32,
        helmet_sets=32,
        bib_sets=32,
    )


def make_training_pitch(conn: sqlite3.Connection, code: str = "HU3") -> dict[str, object]:
    return make_pitch(
        conn,
        code=code,
        kind="training",
        surface="artificial",
        capacity=20,
        length_cm=9000,
        width_cm=6000,
        goals=1,
        hurley_sets=20,
        helmet_sets=20,
        bib_sets=20,
        boot_pairs=20,
    )


def book(
    conn: sqlite3.Connection,
    starts: str,
    ends: str,
    players: int = 30,
    pitch_id: int = 1,
    format: str = "15-a-side",
    purpose: str = "match",
    division: str = "mixed",
    level: str = "intermediate",
    coach: str = "",
    referee: str = "Rae Referee",
    linesman: str = "",
    umpire: str = "",
    timekeeper: str = "",
    youngest_age: int = 0,
    sliotar_type: str = "size-5",
    halves: int = 2,
    half_minutes: int = 30,
    extra_time_minutes: int = 0,
    sin_bin: bool = False,
    penalty_competition: bool = False,
    goals_used: int = 2,
    wind_knots: int = 0,
    balls_used: int = 12,
    hurleys_used: int = 30,
    helmets_used: int = 30,
    bibs_used: int = 30,
    boots_used: int = 10,
) -> dict[str, object]:
    return hurling.book_pitch(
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
        referee=referee,
        linesman=linesman,
        umpire=umpire,
        timekeeper=timekeeper,
        youngest_age=youngest_age,
        sliotar_type=sliotar_type,
        halves=halves,
        half_minutes=half_minutes,
        extra_time_minutes=extra_time_minutes,
        sin_bin=sin_bin,
        penalty_competition=penalty_competition,
        goals_used=goals_used,
        wind_knots=wind_knots,
        balls_used=balls_used,
        hurleys_used=hurleys_used,
        helmets_used=helmets_used,
        bibs_used=bibs_used,
        boots_used=boots_used,
    )


def test_pitch_crud_and_duplicate_code(seeded: sqlite3.Connection) -> None:
    pitch = make_pitch(seeded)
    assert pitch["kind"] == "full"
    assert pitch["goals"] == 2
    assert pitch["goal_nets"] == 1
    assert hurling.get_pitch(seeded, 1)["code"] == "HU1"
    make_reduced_pitch(seeded)
    make_training_pitch(seeded)
    assert [p["code"] for p in hurling.list_pitches(seeded, kind="reduced")] == ["HU2"]
    assert [p["code"] for p in hurling.list_pitches(seeded, kind="training")] == ["HU3"]
    with pytest.raises(MoorwiseError) as exc:
        make_pitch(seeded)
    assert exc.value.code == "duplicate_hurling_code"


def test_pitch_validation(seeded: sqlite3.Connection) -> None:
    cases: list[tuple[dict[str, object], str]] = [
        ({"kind": "beach"}, "invalid_choice"),
        ({"surface": "sand"}, "invalid_choice"),
        ({"capacity": 29}, "invalid_hurling_capacity"),
        ({"capacity": 45}, "invalid_hurling_capacity"),
        ({"capacity": True}, "invalid_hurling_capacity"),
        ({"length_cm": 12999}, "invalid_hurling_length_cm"),
        ({"length_cm": 14501}, "invalid_hurling_length_cm"),
        ({"width_cm": 7999}, "invalid_hurling_width_cm"),
        ({"width_cm": 9001}, "invalid_hurling_width_cm"),
        ({"goals": 0}, "invalid_hurling_goals"),
        ({"goals": 3}, "invalid_hurling_goals"),
        ({"goals": 1}, "invalid_hurling_goals"),
        ({"changing_rooms": 9}, "invalid_hurling_changing_rooms"),
        ({"spectator_seats": 3001}, "invalid_hurling_spectator_seats"),
        ({"floodlit": 1}, "invalid_hurling_floodlit"),
        ({"scoreboard": 1}, "invalid_hurling_scoreboard"),
        ({"goal_nets": 1}, "invalid_hurling_goal_nets"),
        ({"dugouts": 5}, "invalid_hurling_dugouts"),
        ({"balls_available": 25}, "invalid_hurling_balls_available"),
        ({"hurley_sets": 41}, "invalid_hurling_hurley_sets"),
        ({"helmet_sets": 41}, "invalid_hurling_helmet_sets"),
        ({"bib_sets": 41}, "invalid_hurling_bib_sets"),
        ({"boot_pairs": 41}, "invalid_hurling_boot_pairs"),
        (
            {
                "kind": "reduced",
                "capacity": 21,
                "length_cm": 12000,
                "width_cm": 7500,
                "hurley_sets": 21,
                "helmet_sets": 21,
                "bib_sets": 21,
            },
            "invalid_hurling_capacity",
        ),
        (
            {
                "kind": "reduced",
                "capacity": 32,
                "length_cm": 9999,
                "width_cm": 7500,
                "hurley_sets": 32,
                "helmet_sets": 32,
                "bib_sets": 32,
            },
            "invalid_hurling_length_cm",
        ),
        (
            {
                "kind": "training",
                "capacity": 20,
                "length_cm": 9000,
                "width_cm": 4400,
                "goals": 1,
                "hurley_sets": 20,
                "helmet_sets": 20,
                "bib_sets": 20,
            },
            "invalid_hurling_width_cm",
        ),
    ]
    for overrides, code in cases:
        with pytest.raises(MoorwiseError) as exc:
            make_pitch(seeded, **overrides)  # type: ignore[arg-type]
        assert exc.value.code == code, overrides
    assert hurling.list_pitches(seeded) == []
    make_pitch(seeded, code="HU9", capacity=44, hurley_sets=44, helmet_sets=44, bib_sets=44)
    make_reduced_pitch(seeded, code="HU8")
    make_training_pitch(seeded, code="HU7")


def test_booking_gates(seeded: sqlite3.Connection) -> None:
    make_pitch(seeded)
    make_reduced_pitch(seeded)
    make_training_pitch(seeded)

    def refused(code: str, **overrides: object) -> None:
        with pytest.raises(MoorwiseError) as exc:
            book(seeded, "2027-03-01T17:00", "2027-03-01T19:00", **overrides)  # type: ignore[arg-type]
        assert exc.value.code == code, overrides

    refused("invalid_choice", format="12-a-side")
    refused("invalid_choice", purpose="friendly")
    refused("invalid_choice", division="veterans")
    refused("invalid_choice", level="elite")
    refused("invalid_choice", sliotar_type="size-6")
    refused("invalid_hurling_coach", coach="x" * 121)
    refused("invalid_hurling_referee", referee=7)
    refused("invalid_hurling_linesman", linesman="x" * 121)
    refused("invalid_hurling_umpire", umpire=7)
    refused("invalid_hurling_timekeeper", timekeeper=7)
    refused("invalid_hurling_sin_bin", sin_bin=1)
    refused("invalid_hurling_penalty_competition", penalty_competition=1)
    refused("hurling_coaching_needs_coach", purpose="coaching")
    refused("hurling_advanced_needs_coach", level="advanced")
    refused("hurling_match_needs_referee", referee="")
    refused("hurling_match_needs_referee", purpose="tournament", referee="")
    refused("hurling_tournament_needs_linesman", purpose="tournament")
    refused(
        "hurling_tournament_needs_umpire",
        purpose="tournament",
        linesman="Lou Linesman",
    )
    refused(
        "hurling_linesman_is_referee",
        purpose="tournament",
        linesman="Rae Referee",
        umpire="Uma Umpire",
    )
    refused(
        "hurling_umpire_is_referee",
        purpose="tournament",
        linesman="Lou Linesman",
        umpire="rae referee",
    )
    refused(
        "hurling_umpire_is_linesman",
        purpose="tournament",
        linesman="Lou Linesman",
        umpire="Lou Linesman",
    )
    refused(
        "hurling_tournament_not_beginner",
        purpose="tournament",
        level="beginner",
        sliotar_type="size-4",
        linesman="Lou Linesman",
        umpire="Uma Umpire",
    )
    refused(
        "hurling_tournament_format",
        purpose="tournament",
        format="11-a-side",
        players=22,
        half_minutes=25,
        linesman="Lou Linesman",
        umpire="Uma Umpire",
        hurleys_used=22,
        helmets_used=22,
        bibs_used=22,
    )
    refused(
        "hurling_sin_bin_competitive",
        purpose="practice",
        referee="",
        sin_bin=True,
        timekeeper="Tim Timekeeper",
    )
    refused("hurling_sin_bin_needs_timekeeper", sin_bin=True)
    refused("invalid_hurling_players", players=29)
    refused("invalid_hurling_players", players=45)
    refused("invalid_hurling_players", players=True)
    refused(
        "invalid_hurling_players",
        format="13-a-side",
        players=25,
        hurleys_used=25,
        helmets_used=25,
        bibs_used=25,
    )
    refused("invalid_hurling_youngest_age", youngest_age=121)
    refused("hurling_junior_division_age", division="junior")
    refused("hurling_junior_division_age", division="junior", youngest_age=18)
    refused("hurling_player_too_young", youngest_age=5, sliotar_type="first-touch")
    # The sliotar is sized for the youngest player, the camogie game
    # and beginners; senior hurling plays the size-5.
    refused("hurling_wrong_sliotar", youngest_age=7, sliotar_type="quick-touch", coach="Sam Coach")
    refused("hurling_wrong_sliotar", youngest_age=9, sliotar_type="smart-touch", coach="Sam Coach")
    refused("hurling_wrong_sliotar", youngest_age=11, sliotar_type="size-4", coach="Sam Coach")
    refused("hurling_wrong_sliotar", youngest_age=15, sliotar_type="size-5")
    refused("hurling_wrong_sliotar", division="camogie")
    refused("hurling_wrong_sliotar", level="beginner")
    refused("hurling_wrong_sliotar", youngest_age=16, sliotar_type="size-4")
    refused(
        "hurling_junior_needs_coach",
        purpose="practice",
        referee="",
        youngest_age=10,
        sliotar_type="smart-touch",
        half_minutes=15,
    )
    refused(
        "hurling_junior_needs_coach",
        youngest_age=13,
        sliotar_type="size-4",
        format="13-a-side",
        players=26,
        half_minutes=25,
        hurleys_used=26,
        helmets_used=26,
        bibs_used=26,
    )
    refused("invalid_hurling_halves", halves=0)
    refused("invalid_hurling_halves", halves=3)
    refused("invalid_hurling_half_minutes", half_minutes=9)
    refused("invalid_hurling_half_minutes", half_minutes=25)
    refused(
        "invalid_hurling_half_minutes",
        format="7-a-side",
        players=14,
        half_minutes=20,
        hurleys_used=14,
        helmets_used=14,
        bibs_used=14,
    )
    refused(
        "hurling_junior_half_too_long",
        youngest_age=13,
        sliotar_type="size-4",
        coach="Sam Coach",
    )
    refused(
        "hurling_youth_half_too_long",
        youngest_age=11,
        sliotar_type="smart-touch",
        coach="Sam Coach",
        format="11-a-side",
        players=22,
        half_minutes=25,
        hurleys_used=22,
        helmets_used=22,
        bibs_used=22,
    )
    refused("invalid_hurling_extra_time_minutes", extra_time_minutes=21)
    refused("invalid_hurling_extra_time_minutes", extra_time_minutes=15)
    refused("hurling_extra_time_tournament", extra_time_minutes=10)
    refused("hurling_penalty_competition_tournament", penalty_competition=True)
    refused(
        "hurling_penalty_competition_needs_extra_time",
        purpose="tournament",
        linesman="Lou Linesman",
        umpire="Uma Umpire",
        extra_time_minutes=10,
        penalty_competition=True,
    )
    refused("invalid_hurling_goals_used", goals_used=3)
    refused("invalid_hurling_goals_used", goals_used=1)
    refused("invalid_hurling_wind_knots", wind_knots=61)
    refused("invalid_hurling_balls_used", balls_used=0)
    refused("invalid_hurling_balls_used", balls_used=25)
    refused("hurling_competitive_needs_sliotars", balls_used=5)
    refused(
        "hurling_tournament_needs_sliotars",
        purpose="tournament",
        linesman="Lou Linesman",
        umpire="Uma Umpire",
        balls_used=11,
    )
    refused("invalid_hurling_hurleys_used", hurleys_used=31)
    refused("invalid_hurling_helmets_used", helmets_used=31)
    refused("invalid_hurling_bibs_used", bibs_used=31)
    refused("invalid_hurling_boots_used", boots_used=31)
    refused("hurling_helmets_for_all", helmets_used=29)
    refused(
        "hurling_helmets_for_all",
        purpose="practice",
        referee="",
        helmets_used=29,
    )
    refused("hurling_hurleys_for_all", hurleys_used=29)
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:00")
    assert exc.value.code == "hurling_window_too_short"
    assert hurling.list_bookings(seeded) == []


def test_booking_pitch_gates(seeded: sqlite3.Connection) -> None:
    make_pitch(seeded)
    make_reduced_pitch(seeded)
    make_training_pitch(seeded)
    make_pitch(
        seeded,
        code="HU4",
        floodlit=False,
        scoreboard=False,
        goal_nets=False,
        balls_available=1,
        hurley_sets=1,
        helmet_sets=1,
        bib_sets=1,
        boot_pairs=1,
    )
    make_pitch(seeded, code="HU5", dugouts=1)
    make_pitch(seeded, code="HU6", scoreboard=False)
    make_pitch(
        seeded,
        code="HU7",
        floodlit=False,
        hurley_sets=14,
        helmet_sets=14,
        bib_sets=1,
        boot_pairs=1,
    )
    make_pitch(
        seeded,
        code="HU8",
        kind="training",
        capacity=28,
        length_cm=9900,
        width_cm=6400,
        hurley_sets=28,
        helmet_sets=28,
        bib_sets=28,
    )

    def refused(code: str, **overrides: object) -> None:
        with pytest.raises(MoorwiseError) as exc:
            book(seeded, "2027-03-01T17:00", "2027-03-01T19:00", **overrides)  # type: ignore[arg-type]
        assert exc.value.code == code, overrides

    refused("hurling_format_not_on_pitch", pitch_id=2)
    refused(
        "hurling_format_not_on_pitch",
        pitch_id=8,
        format="13-a-side",
        players=26,
        hurleys_used=26,
        helmets_used=26,
        bibs_used=26,
    )
    refused(
        "hurling_goals_exceed_pitch",
        pitch_id=3,
        format="7-a-side",
        players=14,
        purpose="coaching",
        coach="Sam Coach",
        referee="",
        half_minutes=15,
        hurleys_used=14,
        helmets_used=14,
        bibs_used=14,
    )
    refused("hurling_match_needs_goal_nets", pitch_id=4)
    refused(
        "hurling_tournament_needs_scoreboard",
        pitch_id=6,
        purpose="tournament",
        linesman="Lou Linesman",
        umpire="Uma Umpire",
    )
    refused(
        "hurling_tournament_needs_dugouts",
        pitch_id=5,
        purpose="tournament",
        linesman="Lou Linesman",
        umpire="Uma Umpire",
    )
    refused("hurling_wind_too_strong", wind_knots=26)
    practice: dict[str, object] = {
        "format": "7-a-side",
        "players": 14,
        "purpose": "practice",
        "referee": "",
        "half_minutes": 15,
        "balls_used": 1,
        "hurleys_used": 1,
        "helmets_used": 14,
        "bibs_used": 1,
        "boots_used": 1,
    }
    for starts, ends in [
        ("2027-03-01T18:30", "2027-03-01T19:30"),
        ("2027-03-01T23:30", "2027-03-02T00:30"),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            book(seeded, starts, ends, pitch_id=4, **practice)  # type: ignore[arg-type]
        assert exc.value.code == "hurling_pitch_not_floodlit"
    for overrides, code in [
        ({"balls_used": 2}, "hurling_balls_exceed_pitch"),
        ({"hurleys_used": 2}, "hurling_hurleys_exceed_pitch"),
        ({}, "hurling_helmets_exceed_pitch"),
    ]:
        refused(code, pitch_id=4, **{**practice, **overrides})
    refused("hurling_bibs_exceed_pitch", pitch_id=7, **{**practice, "bibs_used": 2})
    refused("hurling_boots_exceed_pitch", pitch_id=7, **{**practice, "boots_used": 2})
    assert hurling.list_bookings(seeded) == []

    # 13-a-side camogie on the reduced pitch at exactly the wind
    # limit, size-4 sliotar, sin bin timed.
    booking = book(
        seeded,
        "2027-03-01T17:00",
        "2027-03-01T19:00",
        pitch_id=2,
        players=26,
        format="13-a-side",
        division="camogie",
        sliotar_type="size-4",
        half_minutes=25,
        sin_bin=True,
        timekeeper="Tim Timekeeper",
        wind_knots=25,
        hurleys_used=26,
        helmets_used=26,
        bibs_used=26,
    )
    assert booking["guests"] == 26
    # 7-a-side coaching at one goal on the training pitch, juniors
    # coached with a first-touch sliotar.
    booking = book(
        seeded,
        "2027-03-01T17:00",
        "2027-03-01T18:00",
        pitch_id=3,
        players=14,
        format="7-a-side",
        purpose="coaching",
        division="junior",
        coach="Sam Coach",
        referee="",
        youngest_age=7,
        sliotar_type="first-touch",
        half_minutes=15,
        goals_used=1,
        balls_used=6,
        hurleys_used=14,
        helmets_used=14,
        bibs_used=14,
    )
    assert booking["goals_used"] == 1
    # Beginner practice with the size-4 sliotar.
    booking = book(
        seeded,
        "2027-03-02T17:00",
        "2027-03-02T18:00",
        players=14,
        format="7-a-side",
        purpose="practice",
        level="beginner",
        referee="",
        sliotar_type="size-4",
        half_minutes=15,
        balls_used=1,
        hurleys_used=0,
        helmets_used=14,
        bibs_used=0,
        boots_used=0,
    )
    assert booking["sliotar_type"] == "size-4"
    # An unlit pitch booked to exactly closing time is allowed.
    book(
        seeded,
        "2027-03-01T18:00",
        "2027-03-01T19:00",
        pitch_id=7,
        **practice,  # type: ignore[arg-type]
    )


def test_overlap_adjacency_and_max_window(seeded: sqlite3.Connection) -> None:
    make_pitch(seeded)
    # A tournament with extra time and a penalty competition in
    # exactly 105 minutes, advanced, coached, sin bin declared.
    book(
        seeded,
        "2027-03-01T17:00",
        "2027-03-01T18:45",
        purpose="tournament",
        level="advanced",
        coach="Sam Coach",
        linesman="Lou Linesman",
        umpire="Uma Umpire",
        timekeeper="Tim Timekeeper",
        youngest_age=16,
        half_minutes=30,
        extra_time_minutes=20,
        sin_bin=True,
        penalty_competition=True,
    )
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:30", "2027-03-01T19:30")
    assert exc.value.code == "hurling_pitch_occupied"
    book(seeded, "2027-03-01T18:45", "2027-03-01T20:00")
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-02T17:00", "2027-03-02T22:01")
    assert exc.value.code == "hurling_booking_too_long"
    book(seeded, "2027-03-02T17:00", "2027-03-02T22:00")


def test_invoice_deposit_and_report(seeded: sqlite3.Connection) -> None:
    make_pitch(seeded)
    booking = book(seeded, "2027-03-01T17:00", "2027-03-01T18:30")
    assert booking["ball_cents"] == 250
    assert booking["hurley_cents"] == 600
    assert booking["helmet_cents"] == 700
    assert booking["bib_cents"] == 150
    assert booking["boot_cents"] == 800
    hurling.transition_booking(seeded, ACTOR, 1, "completed")
    invoice = hurling.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    # 90 minutes bills 2 started hours at 5000, 12 sliotars at 250,
    # 30 hurleys at 600, 30 helmets at 700, 30 bibs at 150,
    # 10 boot pairs at 800.
    assert invoice["total_cents"] == 10000 + 3000 + 18000 + 21000 + 4500 + 8000
    with pytest.raises(MoorwiseError) as exc:
        hurling.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    assert exc.value.code == "hurling_booking_already_invoiced"
    hurling.settle_deposit(seeded, ACTOR, 1, "forfeited")
    report = hurling.hurling_report(seeded)
    assert report["pitches"] == 1
    assert report["pitches_by_kind"] == {"full": 1, "reduced": 0, "training": 0}
    assert report["pitches_by_surface"] == {"grass": 1, "hybrid": 0, "artificial": 0}
    assert report["floodlit_pitches"] == 1
    assert report["scoreboard_pitches"] == 1
    assert report["goal_net_pitches"] == 1
    assert report["goals"] == 2
    assert report["changing_rooms"] == 4
    assert report["spectator_seats"] == 1000
    assert report["dugouts"] == 2
    assert report["balls_available"] == 24
    assert report["hurley_sets"] == 40
    assert report["helmet_sets"] == 40
    assert report["bib_sets"] == 40
    assert report["boot_pairs"] == 20
    assert report["players"] == 30
    assert report["balls_used"] == 12
    assert report["hurleys_used"] == 30
    assert report["helmets_used"] == 30
    assert report["bibs_used"] == 30
    assert report["boots_used"] == 10
    assert report["bookings_by_format"] == {
        "15-a-side": 1,
        "13-a-side": 0,
        "11-a-side": 0,
        "7-a-side": 0,
    }
    assert report["bookings_by_purpose"] == {
        "match": 1,
        "practice": 0,
        "coaching": 0,
        "tournament": 0,
    }
    assert report["bookings_by_division"] == {
        "men": 0,
        "camogie": 0,
        "mixed": 1,
        "junior": 0,
    }
    assert report["bookings_by_level"] == {
        "beginner": 0,
        "intermediate": 1,
        "advanced": 0,
        "all-levels": 0,
    }
    assert report["bookings_by_sliotar_type"] == {
        "first-touch": 0,
        "quick-touch": 0,
        "smart-touch": 0,
        "size-4": 0,
        "size-5": 1,
    }
    assert report["deposits_forfeited_cents"] == 10000


def test_cancelled_deposit_rules(seeded: sqlite3.Connection) -> None:
    make_pitch(seeded)
    book(seeded, "2027-03-01T17:00", "2027-03-01T18:30")
    hurling.transition_booking(seeded, ACTOR, 1, "cancelled")
    with pytest.raises(MoorwiseError) as exc:
        hurling.settle_deposit(seeded, ACTOR, 1, "forfeited")
    assert exc.value.code == "hurling_deposit_forfeit_needs_completed"
    hurling.settle_deposit(seeded, ACTOR, 1, "returned")
    with pytest.raises(MoorwiseError) as exc:
        hurling.settle_deposit(seeded, ACTOR, 1, "returned")
    assert exc.value.code == "hurling_deposit_already_settled"
    booking = hurling.book_pitch(
        seeded,
        ACTOR,
        pitch_id=1,
        customer_id=1,
        starts_at="2027-03-01T17:00",
        ends_at="2027-03-01T18:00",
        players=14,
        format="7-a-side",
        purpose="practice",
        half_minutes=15,
        balls_used=1,
        helmets_used=14,
    )
    assert booking["id"] == 2
    hurling.transition_booking(seeded, ACTOR, 2, "completed")
    invoice = hurling.invoice_booking(seeded, ACTOR, booking_id=2, due_date="2027-03-15")
    # One hour, one sliotar and fourteen helmets; no other hire.
    assert invoice["total_cents"] == 5000 + 250 + 14 * 700


def test_pitch_status_guard(seeded: sqlite3.Connection) -> None:
    make_pitch(seeded)
    book(seeded, "2999-03-01T17:00", "2999-03-01T18:30")
    with pytest.raises(MoorwiseError) as exc:
        hurling.set_pitch_status(seeded, ACTOR, 1, "maintenance")
    assert exc.value.code == "hurling_pitch_has_future_bookings"
    hurling.transition_booking(seeded, ACTOR, 1, "cancelled")
    assert hurling.set_pitch_status(seeded, ACTOR, 1, "maintenance")["status"] == "maintenance"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2999-03-02T17:00", "2999-03-02T18:30")
    assert exc.value.code == "hurling_pitch_not_available"
