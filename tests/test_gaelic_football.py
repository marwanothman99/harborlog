from __future__ import annotations

import sqlite3

import pytest

from harborlog import gaelic_football
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def make_pitch(
    conn: sqlite3.Connection,
    code: str = "GF1",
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
    balls_available: int = 12,
    bib_sets: int = 40,
    glove_sets: int = 40,
    mouthguards: int = 40,
    boot_pairs: int = 20,
) -> dict[str, object]:
    return gaelic_football.create_pitch(
        conn,
        ACTOR,
        code=code,
        name="Harbour gaelic football pitch",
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
        bib_sets=bib_sets,
        glove_sets=glove_sets,
        mouthguards=mouthguards,
        boot_pairs=boot_pairs,
        hourly_cents=5000,
        deposit_cents=10000,
        ball_cents=250,
        bib_cents=150,
        glove_cents=300,
        mouthguard_cents=200,
        boot_cents=800,
    )


def make_reduced_pitch(conn: sqlite3.Connection, code: str = "GF2") -> dict[str, object]:
    return make_pitch(
        conn,
        code=code,
        kind="reduced",
        surface="hybrid",
        capacity=32,
        length_cm=12000,
        width_cm=7500,
        bib_sets=32,
        glove_sets=32,
        mouthguards=32,
    )


def make_training_pitch(conn: sqlite3.Connection, code: str = "GF3") -> dict[str, object]:
    return make_pitch(
        conn,
        code=code,
        kind="training",
        surface="artificial",
        capacity=20,
        length_cm=9000,
        width_cm=6000,
        goals=1,
        bib_sets=20,
        glove_sets=20,
        mouthguards=20,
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
    timekeeper: str = "",
    youngest_age: int = 0,
    ball_size: str = "size-5",
    halves: int = 2,
    half_minutes: int = 30,
    extra_time_minutes: int = 0,
    advanced_mark: bool = False,
    sin_bin: bool = False,
    goals_used: int = 2,
    wind_knots: int = 0,
    balls_used: int = 2,
    bibs_used: int = 30,
    gloves_used: int = 20,
    mouthguards_used: int = 30,
    boots_used: int = 10,
) -> dict[str, object]:
    return gaelic_football.book_pitch(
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
        timekeeper=timekeeper,
        youngest_age=youngest_age,
        ball_size=ball_size,
        halves=halves,
        half_minutes=half_minutes,
        extra_time_minutes=extra_time_minutes,
        advanced_mark=advanced_mark,
        sin_bin=sin_bin,
        goals_used=goals_used,
        wind_knots=wind_knots,
        balls_used=balls_used,
        bibs_used=bibs_used,
        gloves_used=gloves_used,
        mouthguards_used=mouthguards_used,
        boots_used=boots_used,
    )


def test_pitch_crud_and_duplicate_code(seeded: sqlite3.Connection) -> None:
    pitch = make_pitch(seeded)
    assert pitch["kind"] == "full"
    assert pitch["goals"] == 2
    assert pitch["goal_nets"] == 1
    assert gaelic_football.get_pitch(seeded, 1)["code"] == "GF1"
    make_reduced_pitch(seeded)
    make_training_pitch(seeded)
    assert [p["code"] for p in gaelic_football.list_pitches(seeded, kind="reduced")] == ["GF2"]
    assert [p["code"] for p in gaelic_football.list_pitches(seeded, kind="training")] == ["GF3"]
    with pytest.raises(MoorwiseError) as exc:
        make_pitch(seeded)
    assert exc.value.code == "duplicate_gaelic_football_code"


def test_pitch_validation(seeded: sqlite3.Connection) -> None:
    cases: list[tuple[dict[str, object], str]] = [
        ({"kind": "beach"}, "invalid_choice"),
        ({"surface": "sand"}, "invalid_choice"),
        ({"capacity": 29}, "invalid_gaelic_football_capacity"),
        ({"capacity": 45}, "invalid_gaelic_football_capacity"),
        ({"capacity": True}, "invalid_gaelic_football_capacity"),
        ({"length_cm": 12999}, "invalid_gaelic_football_length_cm"),
        ({"length_cm": 14501}, "invalid_gaelic_football_length_cm"),
        ({"width_cm": 7999}, "invalid_gaelic_football_width_cm"),
        ({"width_cm": 9001}, "invalid_gaelic_football_width_cm"),
        ({"goals": 0}, "invalid_gaelic_football_goals"),
        ({"goals": 3}, "invalid_gaelic_football_goals"),
        ({"goals": 1}, "invalid_gaelic_football_goals"),
        ({"changing_rooms": 9}, "invalid_gaelic_football_changing_rooms"),
        ({"spectator_seats": 3001}, "invalid_gaelic_football_spectator_seats"),
        ({"floodlit": 1}, "invalid_gaelic_football_floodlit"),
        ({"scoreboard": 1}, "invalid_gaelic_football_scoreboard"),
        ({"goal_nets": 1}, "invalid_gaelic_football_goal_nets"),
        ({"dugouts": 5}, "invalid_gaelic_football_dugouts"),
        ({"balls_available": 25}, "invalid_gaelic_football_balls_available"),
        ({"bib_sets": 41}, "invalid_gaelic_football_bib_sets"),
        ({"glove_sets": 41}, "invalid_gaelic_football_glove_sets"),
        ({"mouthguards": 41}, "invalid_gaelic_football_mouthguards"),
        ({"boot_pairs": 41}, "invalid_gaelic_football_boot_pairs"),
        (
            {"kind": "reduced", "capacity": 21, "length_cm": 12000, "width_cm": 7500},
            "invalid_gaelic_football_capacity",
        ),
        (
            {"kind": "reduced", "capacity": 32, "length_cm": 9999, "width_cm": 7500},
            "invalid_gaelic_football_length_cm",
        ),
        (
            {"kind": "reduced", "capacity": 32, "length_cm": 12000, "width_cm": 7901},
            "invalid_gaelic_football_width_cm",
        ),
        (
            {"kind": "reduced", "capacity": 32, "length_cm": 12000, "width_cm": 7500, "goals": 1},
            "invalid_gaelic_football_goals",
        ),
        (
            {"kind": "training", "capacity": 29, "length_cm": 9000, "width_cm": 6000},
            "invalid_gaelic_football_capacity",
        ),
        (
            {"kind": "training", "capacity": 20, "length_cm": 9901, "width_cm": 6000},
            "invalid_gaelic_football_length_cm",
        ),
        (
            {"kind": "training", "capacity": 20, "length_cm": 9000, "width_cm": 6401},
            "invalid_gaelic_football_width_cm",
        ),
    ]
    for overrides, code in cases:
        with pytest.raises(MoorwiseError) as exc:
            make_pitch(seeded, **overrides)  # type: ignore[arg-type]
        assert exc.value.code == code, overrides
    assert gaelic_football.list_pitches(seeded) == []
    make_pitch(seeded, code="GF9", capacity=44, bib_sets=44, glove_sets=44, mouthguards=44)
    make_reduced_pitch(seeded, code="GF8")
    make_training_pitch(seeded, code="GF7")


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
    refused("invalid_choice", ball_size="size-6")
    refused("invalid_gaelic_football_coach", coach="x" * 121)
    refused("invalid_gaelic_football_referee", referee=7)
    refused("invalid_gaelic_football_linesman", linesman="x" * 121)
    refused("invalid_gaelic_football_timekeeper", timekeeper=7)
    refused("invalid_gaelic_football_advanced_mark", advanced_mark=1)
    refused("invalid_gaelic_football_sin_bin", sin_bin=1)
    refused("gaelic_football_coaching_needs_coach", purpose="coaching")
    refused("gaelic_football_advanced_needs_coach", level="advanced")
    refused("gaelic_football_match_needs_referee", referee="")
    refused("gaelic_football_match_needs_referee", purpose="tournament", referee="")
    refused("gaelic_football_tournament_needs_linesman", purpose="tournament")
    refused(
        "gaelic_football_linesman_is_referee",
        purpose="tournament",
        linesman="Rae Referee",
    )
    refused(
        "gaelic_football_tournament_not_beginner",
        purpose="tournament",
        level="beginner",
        linesman="Lou Linesman",
    )
    refused(
        "gaelic_football_tournament_format",
        purpose="tournament",
        format="11-a-side",
        players=22,
        half_minutes=25,
        linesman="Lou Linesman",
        bibs_used=22,
        gloves_used=22,
        mouthguards_used=22,
    )
    refused(
        "gaelic_football_advanced_mark_senior",
        format="13-a-side",
        players=26,
        half_minutes=30,
        advanced_mark=True,
        bibs_used=26,
        gloves_used=26,
        mouthguards_used=26,
    )
    refused(
        "gaelic_football_advanced_mark_senior",
        purpose="practice",
        referee="",
        advanced_mark=True,
    )
    refused(
        "gaelic_football_beginner_no_advanced_mark",
        level="beginner",
        advanced_mark=True,
    )
    refused(
        "gaelic_football_sin_bin_competitive",
        purpose="practice",
        referee="",
        sin_bin=True,
        timekeeper="Tim Timekeeper",
    )
    refused("gaelic_football_sin_bin_needs_timekeeper", sin_bin=True)
    refused("invalid_gaelic_football_players", players=29)
    refused("invalid_gaelic_football_players", players=45)
    refused("invalid_gaelic_football_players", players=True)
    refused(
        "invalid_gaelic_football_players",
        format="13-a-side",
        players=25,
        bibs_used=25,
        gloves_used=25,
        mouthguards_used=25,
    )
    refused("invalid_gaelic_football_youngest_age", youngest_age=121)
    refused("gaelic_football_junior_division_age", division="junior")
    refused("gaelic_football_junior_division_age", division="junior", youngest_age=18)
    refused("gaelic_football_player_too_young", youngest_age=5, ball_size="size-3")
    refused(
        "gaelic_football_junior_needs_size_3_ball",
        youngest_age=11,
        ball_size="size-4",
        half_minutes=30,
        coach="Sam Coach",
    )
    refused("gaelic_football_youth_needs_size_4_ball", youngest_age=12, ball_size="size-5")
    refused("gaelic_football_youth_needs_size_4_ball", youngest_age=15, ball_size="size-3")
    refused("gaelic_football_women_needs_size_4_ball", division="women")
    refused(
        "gaelic_football_senior_needs_size_5_ball",
        youngest_age=16,
        ball_size="size-4",
    )
    refused(
        "gaelic_football_junior_needs_coach",
        youngest_age=13,
        ball_size="size-4",
        format="13-a-side",
        players=26,
        half_minutes=25,
        bibs_used=26,
        gloves_used=26,
        mouthguards_used=26,
    )
    refused("invalid_gaelic_football_halves", halves=0)
    refused("invalid_gaelic_football_halves", halves=3)
    refused("invalid_gaelic_football_half_minutes", half_minutes=9)
    refused("invalid_gaelic_football_half_minutes", half_minutes=25)
    refused(
        "invalid_gaelic_football_half_minutes",
        format="7-a-side",
        players=14,
        half_minutes=20,
        bibs_used=14,
        gloves_used=14,
        mouthguards_used=14,
    )
    refused(
        "gaelic_football_junior_half_too_long",
        youngest_age=13,
        ball_size="size-4",
        coach="Sam Coach",
    )
    refused(
        "gaelic_football_youth_half_too_long",
        youngest_age=11,
        ball_size="size-3",
        coach="Sam Coach",
        format="11-a-side",
        players=22,
        half_minutes=25,
        bibs_used=22,
        gloves_used=22,
        mouthguards_used=22,
    )
    refused("invalid_gaelic_football_extra_time_minutes", extra_time_minutes=21)
    refused("invalid_gaelic_football_extra_time_minutes", extra_time_minutes=15)
    refused("gaelic_football_extra_time_tournament", extra_time_minutes=10)
    refused("invalid_gaelic_football_goals_used", goals_used=3)
    refused("invalid_gaelic_football_goals_used", goals_used=1)
    refused("invalid_gaelic_football_wind_knots", wind_knots=61)
    refused("invalid_gaelic_football_balls_used", balls_used=0)
    refused("invalid_gaelic_football_balls_used", balls_used=13)
    refused("invalid_gaelic_football_bibs_used", bibs_used=31)
    refused("invalid_gaelic_football_gloves_used", gloves_used=31)
    refused("invalid_gaelic_football_mouthguards_used", mouthguards_used=31)
    refused("invalid_gaelic_football_boots_used", boots_used=31)
    refused("gaelic_football_mouthguards_for_all", mouthguards_used=29)
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:00")
    assert exc.value.code == "gaelic_football_window_too_short"
    assert gaelic_football.list_bookings(seeded) == []


def test_booking_pitch_gates(seeded: sqlite3.Connection) -> None:
    make_pitch(seeded)
    make_reduced_pitch(seeded)
    make_training_pitch(seeded)
    make_pitch(
        seeded,
        code="GF4",
        floodlit=False,
        scoreboard=False,
        goal_nets=False,
        balls_available=1,
        bib_sets=1,
        glove_sets=1,
        mouthguards=1,
        boot_pairs=1,
    )
    make_pitch(seeded, code="GF5", scoreboard=False, goal_nets=True)
    make_pitch(
        seeded,
        code="GF6",
        kind="training",
        capacity=28,
        length_cm=9900,
        width_cm=6400,
        bib_sets=28,
        glove_sets=28,
        mouthguards=28,
    )

    def refused(code: str, **overrides: object) -> None:
        with pytest.raises(MoorwiseError) as exc:
            book(seeded, "2027-03-01T17:00", "2027-03-01T19:00", **overrides)  # type: ignore[arg-type]
        assert exc.value.code == code, overrides

    refused("gaelic_football_format_not_on_pitch", pitch_id=2)
    refused(
        "gaelic_football_format_not_on_pitch",
        pitch_id=6,
        format="13-a-side",
        players=26,
        bibs_used=26,
        gloves_used=20,
        mouthguards_used=26,
    )
    refused(
        "gaelic_football_goals_exceed_pitch",
        pitch_id=3,
        format="7-a-side",
        players=14,
        purpose="coaching",
        coach="Sam Coach",
        referee="",
        half_minutes=15,
        bibs_used=14,
        gloves_used=14,
        mouthguards_used=14,
    )
    refused("gaelic_football_match_needs_goal_nets", pitch_id=4)
    refused(
        "gaelic_football_tournament_needs_scoreboard",
        pitch_id=5,
        purpose="tournament",
        linesman="Lou Linesman",
    )
    refused("gaelic_football_wind_too_strong", wind_knots=26)
    for starts, ends in [
        ("2027-03-01T18:30", "2027-03-01T19:30"),
        ("2027-03-01T23:30", "2027-03-02T00:30"),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            book(
                seeded,
                starts,
                ends,
                pitch_id=4,
                purpose="practice",
                referee="",
                balls_used=1,
                bibs_used=1,
                gloves_used=1,
                mouthguards_used=1,
                boots_used=1,
            )
        assert exc.value.code == "gaelic_football_pitch_not_floodlit"
    for overrides, code in [
        ({"balls_used": 2}, "gaelic_football_balls_exceed_pitch"),
        ({"balls_used": 1, "bibs_used": 2}, "gaelic_football_bibs_exceed_pitch"),
        (
            {"balls_used": 1, "bibs_used": 1, "gloves_used": 2},
            "gaelic_football_gloves_exceed_pitch",
        ),
        (
            {"balls_used": 1, "bibs_used": 1, "gloves_used": 1, "mouthguards_used": 2},
            "gaelic_football_mouthguards_exceed_pitch",
        ),
        (
            {
                "balls_used": 1,
                "bibs_used": 1,
                "gloves_used": 1,
                "mouthguards_used": 1,
                "boots_used": 2,
            },
            "gaelic_football_boots_exceed_pitch",
        ),
    ]:
        refused(code, pitch_id=4, purpose="practice", referee="", **overrides)
    assert gaelic_football.list_bookings(seeded) == []

    # 13-a-side on the reduced pitch at exactly the wind limit, women's
    # size-4 ball, sin bin timed.
    booking = book(
        seeded,
        "2027-03-01T17:00",
        "2027-03-01T19:00",
        pitch_id=2,
        players=26,
        format="13-a-side",
        division="women",
        ball_size="size-4",
        half_minutes=25,
        sin_bin=True,
        timekeeper="Tim Timekeeper",
        wind_knots=25,
        bibs_used=26,
        gloves_used=26,
        mouthguards_used=26,
    )
    assert booking["guests"] == 26
    # 7-a-side coaching at one goal on the training pitch, juniors
    # coached with a size-3 ball.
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
        youngest_age=10,
        ball_size="size-3",
        half_minutes=15,
        goals_used=1,
        bibs_used=14,
        gloves_used=14,
        mouthguards_used=14,
    )
    assert booking["goals_used"] == 1
    # An unlit pitch booked to exactly closing time is allowed.
    book(
        seeded,
        "2027-03-01T18:00",
        "2027-03-01T19:00",
        pitch_id=4,
        purpose="practice",
        referee="",
        balls_used=1,
        bibs_used=1,
        gloves_used=1,
        mouthguards_used=1,
        boots_used=1,
    )


def test_overlap_adjacency_and_max_window(seeded: sqlite3.Connection) -> None:
    make_pitch(seeded)
    # A tournament with extra time in exactly 105 minutes, advanced,
    # coached, advanced mark and sin bin declared.
    book(
        seeded,
        "2027-03-01T17:00",
        "2027-03-01T18:45",
        purpose="tournament",
        level="advanced",
        coach="Sam Coach",
        linesman="Lou Linesman",
        timekeeper="Tim Timekeeper",
        youngest_age=16,
        half_minutes=30,
        extra_time_minutes=20,
        advanced_mark=True,
        sin_bin=True,
    )
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:30", "2027-03-01T19:30")
    assert exc.value.code == "gaelic_football_pitch_occupied"
    book(seeded, "2027-03-01T18:45", "2027-03-01T20:00")
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-02T17:00", "2027-03-02T22:01")
    assert exc.value.code == "gaelic_football_booking_too_long"
    book(seeded, "2027-03-02T17:00", "2027-03-02T22:00")


def test_invoice_deposit_and_report(seeded: sqlite3.Connection) -> None:
    make_pitch(seeded)
    booking = book(seeded, "2027-03-01T17:00", "2027-03-01T18:30")
    assert booking["ball_cents"] == 250
    assert booking["bib_cents"] == 150
    assert booking["glove_cents"] == 300
    assert booking["mouthguard_cents"] == 200
    assert booking["boot_cents"] == 800
    gaelic_football.transition_booking(seeded, ACTOR, 1, "completed")
    invoice = gaelic_football.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    # 90 minutes bills 2 started hours at 5000, 2 balls at 250,
    # 30 bibs at 150, 20 glove pairs at 300, 30 mouthguards at 200,
    # 10 boot pairs at 800.
    assert invoice["total_cents"] == 10000 + 500 + 4500 + 6000 + 6000 + 8000
    with pytest.raises(MoorwiseError) as exc:
        gaelic_football.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    assert exc.value.code == "gaelic_football_booking_already_invoiced"
    gaelic_football.settle_deposit(seeded, ACTOR, 1, "forfeited")
    report = gaelic_football.gaelic_football_report(seeded)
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
    assert report["balls_available"] == 12
    assert report["bib_sets"] == 40
    assert report["glove_sets"] == 40
    assert report["mouthguards"] == 40
    assert report["boot_pairs"] == 20
    assert report["players"] == 30
    assert report["balls_used"] == 2
    assert report["bibs_used"] == 30
    assert report["gloves_used"] == 20
    assert report["mouthguards_used"] == 30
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
        "women": 0,
        "mixed": 1,
        "junior": 0,
    }
    assert report["bookings_by_level"] == {
        "beginner": 0,
        "intermediate": 1,
        "advanced": 0,
        "all-levels": 0,
    }
    assert report["bookings_by_ball_size"] == {"size-3": 0, "size-4": 0, "size-5": 1}
    assert report["deposits_forfeited_cents"] == 10000


def test_cancelled_deposit_rules(seeded: sqlite3.Connection) -> None:
    make_pitch(seeded)
    book(seeded, "2027-03-01T17:00", "2027-03-01T18:30")
    gaelic_football.transition_booking(seeded, ACTOR, 1, "cancelled")
    with pytest.raises(MoorwiseError) as exc:
        gaelic_football.settle_deposit(seeded, ACTOR, 1, "forfeited")
    assert exc.value.code == "gaelic_football_deposit_forfeit_needs_completed"
    gaelic_football.settle_deposit(seeded, ACTOR, 1, "returned")
    with pytest.raises(MoorwiseError) as exc:
        gaelic_football.settle_deposit(seeded, ACTOR, 1, "returned")
    assert exc.value.code == "gaelic_football_deposit_already_settled"
    booking = gaelic_football.book_pitch(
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
    )
    assert booking["id"] == 2
    gaelic_football.transition_booking(seeded, ACTOR, 2, "completed")
    invoice = gaelic_football.invoice_booking(seeded, ACTOR, booking_id=2, due_date="2027-03-15")
    assert invoice["total_cents"] == 5000 + 250


def test_pitch_status_guard(seeded: sqlite3.Connection) -> None:
    make_pitch(seeded)
    book(seeded, "2999-03-01T17:00", "2999-03-01T18:30")
    with pytest.raises(MoorwiseError) as exc:
        gaelic_football.set_pitch_status(seeded, ACTOR, 1, "maintenance")
    assert exc.value.code == "gaelic_football_pitch_has_future_bookings"
    gaelic_football.transition_booking(seeded, ACTOR, 1, "cancelled")
    assert (
        gaelic_football.set_pitch_status(seeded, ACTOR, 1, "maintenance")["status"] == "maintenance"
    )
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2999-03-02T17:00", "2999-03-02T18:30")
    assert exc.value.code == "gaelic_football_pitch_not_available"
