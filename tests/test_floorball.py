import sqlite3

import pytest

from harborlog import floorball
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def make_rink(
    conn: sqlite3.Connection,
    code: str = "FB1",
    kind: str = "full",
    surface: str = "parquet",
    capacity: int = 30,
    length_cm: int = 4000,
    width_cm: int = 2000,
    ceiling_cm: int = 900,
    goals: int = 2,
    board_height_cm: int = 50,
    spectator_seats: int = 1000,
    scoreboard: bool = True,
    penalty_benches: bool = True,
    balls_available: int = 36,
    stick_sets: int = 30,
    bib_sets: int = 30,
    keeper_kits: int = 4,
    eyewear_sets: int = 30,
) -> dict[str, object]:
    return floorball.create_rink(
        conn,
        ACTOR,
        code=code,
        name="Harbour floorball rink",
        kind=kind,
        surface=surface,
        capacity=capacity,
        length_cm=length_cm,
        width_cm=width_cm,
        ceiling_cm=ceiling_cm,
        goals=goals,
        board_height_cm=board_height_cm,
        spectator_seats=spectator_seats,
        scoreboard=scoreboard,
        penalty_benches=penalty_benches,
        balls_available=balls_available,
        stick_sets=stick_sets,
        bib_sets=bib_sets,
        keeper_kits=keeper_kits,
        eyewear_sets=eyewear_sets,
        hourly_cents=4000,
        deposit_cents=6000,
        ball_cents=250,
        stick_cents=500,
        bib_cents=150,
        keeper_kit_cents=1000,
        eyewear_cents=200,
    )


def make_small_rink(conn: sqlite3.Connection, code: str = "FB2") -> dict[str, object]:
    return make_rink(
        conn,
        code=code,
        kind="small",
        surface="synthetic",
        capacity=18,
        length_cm=2800,
        width_cm=1400,
        spectator_seats=100,
        balls_available=12,
        stick_sets=18,
        bib_sets=18,
        eyewear_sets=18,
    )


def make_training_rink(conn: sqlite3.Connection, code: str = "FB3") -> dict[str, object]:
    return make_rink(
        conn,
        code=code,
        kind="training",
        surface="sport-court",
        capacity=12,
        length_cm=2000,
        width_cm=1000,
        goals=1,
        spectator_seats=0,
        scoreboard=False,
        penalty_benches=False,
        balls_available=12,
        stick_sets=12,
        bib_sets=12,
        keeper_kits=2,
        eyewear_sets=12,
    )


def book(
    conn: sqlite3.Connection,
    starts: str,
    ends: str,
    players: int = 12,
    rink_id: int = 1,
    format: str = "six-a-side",
    purpose: str = "match",
    division: str = "mixed",
    level: str = "all-levels",
    coach: str = "",
    referee: str = "Rae Referee",
    second_referee: str = "",
    youngest_age: int = 0,
    ball_type: str = "standard",
    periods: int = 3,
    period_minutes: int = 20,
    extra_time_minutes: int = 0,
    penalty_shootout: bool = False,
    goals_used: int = 2,
    balls_used: int = 2,
    sticks_used: int = 10,
    bibs_used: int = 12,
    keeper_kits_used: int = 2,
    eyewear_used: int = 0,
) -> dict[str, object]:
    return floorball.book_rink(
        conn,
        ACTOR,
        rink_id=rink_id,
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
        second_referee=second_referee,
        youngest_age=youngest_age,
        ball_type=ball_type,
        periods=periods,
        period_minutes=period_minutes,
        extra_time_minutes=extra_time_minutes,
        penalty_shootout=penalty_shootout,
        goals_used=goals_used,
        balls_used=balls_used,
        sticks_used=sticks_used,
        bibs_used=bibs_used,
        keeper_kits_used=keeper_kits_used,
        eyewear_used=eyewear_used,
    )


def test_rink_crud_and_duplicate_code(seeded: sqlite3.Connection) -> None:
    rink = make_rink(seeded)
    assert rink["kind"] == "full"
    assert rink["board_height_cm"] == 50
    assert floorball.get_rink(seeded, 1)["code"] == "FB1"
    make_small_rink(seeded)
    make_training_rink(seeded)
    assert [r["code"] for r in floorball.list_rinks(seeded, kind="small")] == ["FB2"]
    with pytest.raises(MoorwiseError) as exc:
        make_rink(seeded)
    assert exc.value.code == "duplicate_floorball_code"


def test_rink_validation(seeded: sqlite3.Connection) -> None:
    for kwargs, code in [
        ({"kind": "indoor"}, "invalid_choice"),
        ({"surface": "grass"}, "invalid_choice"),
        (
            {
                "kind": "training",
                "capacity": 12,
                "length_cm": 2000,
                "width_cm": 1000,
                "goals": 1,
                "stick_sets": 12,
                "bib_sets": 12,
                "eyewear_sets": 12,
            },
            "floorball_parquet_needs_bigger_rink",
        ),
        ({"capacity": 11}, "invalid_floorball_capacity"),
        ({"capacity": 31}, "invalid_floorball_capacity"),
        ({"capacity": True}, "invalid_floorball_capacity"),
        (
            {
                "kind": "small",
                "capacity": 19,
                "length_cm": 2800,
                "width_cm": 1400,
                "stick_sets": 18,
                "bib_sets": 18,
                "eyewear_sets": 18,
            },
            "invalid_floorball_capacity",
        ),
        ({"length_cm": 3599}, "invalid_floorball_length_cm"),
        ({"length_cm": 4401}, "invalid_floorball_length_cm"),
        ({"width_cm": 1799}, "invalid_floorball_width_cm"),
        ({"width_cm": 2201}, "invalid_floorball_width_cm"),
        ({"goals": 1}, "invalid_floorball_goals"),
        ({"goals": 3}, "invalid_floorball_goals"),
        ({"ceiling_cm": 499}, "invalid_floorball_ceiling_cm"),
        ({"ceiling_cm": 1501}, "invalid_floorball_ceiling_cm"),
        ({"ceiling_cm": 0}, "invalid_floorball_ceiling_cm"),
        ({"board_height_cm": 49}, "invalid_floorball_board_height_cm"),
        ({"board_height_cm": 51}, "invalid_floorball_board_height_cm"),
        ({"spectator_seats": 1001}, "invalid_floorball_spectator_seats"),
        ({"scoreboard": 1}, "invalid_floorball_scoreboard"),
        ({"penalty_benches": 1}, "invalid_floorball_penalty_benches"),
        ({"balls_available": 37}, "invalid_floorball_balls_available"),
        ({"keeper_kits": 5}, "invalid_floorball_keeper_kits"),
        ({"stick_sets": 31}, "invalid_floorball_stick_sets"),
        ({"bib_sets": 31}, "invalid_floorball_bib_sets"),
        ({"eyewear_sets": True}, "invalid_floorball_eyewear_sets"),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            make_rink(seeded, **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code
    # Boundaries are allowed: smallest training rink, one goal.
    rink = make_rink(
        seeded,
        kind="training",
        surface="synthetic",
        capacity=4,
        length_cm=1600,
        width_cm=800,
        ceiling_cm=500,
        goals=1,
        spectator_seats=0,
        scoreboard=False,
        penalty_benches=False,
        balls_available=0,
        stick_sets=4,
        bib_sets=4,
        keeper_kits=0,
        eyewear_sets=4,
    )
    assert rink["capacity"] == 4


def test_booking_gates(seeded: sqlite3.Connection) -> None:
    make_rink(seeded)
    make_small_rink(seeded)
    make_training_rink(seeded)
    for kwargs, code in [
        ({"format": "five-a-side"}, "invalid_choice"),
        ({"purpose": "friendly"}, "invalid_choice"),
        ({"division": "open"}, "invalid_choice"),
        ({"level": "elite"}, "invalid_choice"),
        ({"ball_type": "hard"}, "invalid_choice"),
        (
            {"format": "skills-practice", "goals_used": 1, "keeper_kits_used": 2},
            "floorball_skills_practice_not_competitive",
        ),
        ({"purpose": "coaching"}, "floorball_coaching_needs_coach"),
        ({"level": "advanced"}, "floorball_advanced_needs_coach"),
        ({"referee": ""}, "floorball_match_needs_referee"),
        (
            {"purpose": "tournament"},
            "floorball_tournament_needs_second_referee",
        ),
        (
            {
                "purpose": "tournament",
                "second_referee": "rae referee",
            },
            "floorball_second_referee_is_referee",
        ),
        (
            {
                "purpose": "tournament",
                "second_referee": "Sue Second",
                "level": "beginner",
            },
            "floorball_beginner_tournament",
        ),
        ({"players": 11}, "invalid_floorball_players"),
        ({"players": True}, "invalid_floorball_players"),
        (
            {"format": "three-a-side", "players": 5, "period_minutes": 15},
            "invalid_floorball_players",
        ),
        ({"youngest_age": 5}, "floorball_too_young"),
        ({"youngest_age": 121}, "invalid_floorball_youngest_age"),
        (
            {"youngest_age": 10, "ball_type": "soft", "period_minutes": 15, "eyewear_used": 12},
            "floorball_junior_needs_coach",
        ),
        ({"division": "junior"}, "floorball_junior_division_age"),
        (
            {"division": "junior", "youngest_age": 18, "eyewear_used": 12},
            "floorball_junior_division_age",
        ),
        ({"division": "masters", "youngest_age": 34}, "floorball_masters_division_age"),
        (
            {"youngest_age": 10, "coach": "Sam Coach", "period_minutes": 15, "eyewear_used": 12},
            "floorball_junior_ball_type",
        ),
        (
            {"youngest_age": 12, "ball_type": "soft", "eyewear_used": 12},
            "floorball_adult_ball_type",
        ),
        ({"ball_type": "soft"}, "floorball_adult_ball_type"),
        ({"periods": 0}, "invalid_floorball_periods"),
        ({"periods": 4}, "invalid_floorball_periods"),
        ({"periods": 2}, "invalid_floorball_periods"),
        ({"period_minutes": 9}, "invalid_floorball_period_minutes"),
        ({"period_minutes": 21}, "invalid_floorball_period_minutes"),
        ({"period_minutes": 12}, "invalid_floorball_period_minutes"),
        ({"period_minutes": 15}, "invalid_floorball_period_minutes"),
        (
            {"format": "three-a-side", "players": 6, "sticks_used": 4, "bibs_used": 6},
            "invalid_floorball_period_minutes",
        ),
        (
            {"youngest_age": 10, "coach": "Sam Coach", "ball_type": "soft", "eyewear_used": 12},
            "invalid_floorball_period_minutes",
        ),
        ({"extra_time_minutes": 11}, "invalid_floorball_extra_time_minutes"),
        ({"extra_time_minutes": 7}, "invalid_floorball_extra_time_minutes"),
        ({"extra_time_minutes": 5}, "floorball_extra_time_needs_tournament"),
        ({"penalty_shootout": 1}, "invalid_floorball_penalty_shootout"),
        ({"penalty_shootout": True}, "floorball_shootout_needs_tournament"),
        (
            {
                "purpose": "tournament",
                "second_referee": "Sue Second",
                "penalty_shootout": True,
            },
            "floorball_shootout_needs_extra_time",
        ),
        ({"goals_used": 0}, "invalid_floorball_goals_used"),
        ({"goals_used": 3}, "invalid_floorball_goals_used"),
        ({"goals_used": 1}, "invalid_floorball_goals_used"),
        ({"balls_used": 0}, "invalid_floorball_balls_used"),
        ({"balls_used": 13}, "invalid_floorball_balls_used"),
        ({"balls_used": 1}, "floorball_match_needs_balls"),
        ({"keeper_kits_used": 5}, "invalid_floorball_keeper_kits_used"),
        ({"keeper_kits_used": 1}, "floorball_match_needs_goalkeepers"),
        (
            {
                "format": "skills-practice",
                "purpose": "practice",
                "referee": "",
                "players": 4,
                "goals_used": 1,
                "balls_used": 1,
                "sticks_used": 4,
                "bibs_used": 4,
                "keeper_kits_used": 3,
            },
            "floorball_skills_goalkeeper_kits",
        ),
        ({"sticks_used": 13}, "invalid_floorball_sticks_used"),
        ({"bibs_used": 13}, "invalid_floorball_bibs_used"),
        ({"eyewear_used": 13}, "invalid_floorball_eyewear_used"),
        ({"sticks_used": 11}, "floorball_goalkeepers_carry_no_stick"),
        ({"youngest_age": 17}, "floorball_junior_eyewear"),
        ({"youngest_age": 17, "eyewear_used": 11}, "floorball_junior_eyewear"),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            book(seeded, "2027-03-01T17:00", "2027-03-01T19:00", **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code, kwargs
    assert floorball.list_bookings(seeded) == []


def test_rink_gates_and_window(seeded: sqlite3.Connection) -> None:
    make_rink(seeded)
    make_small_rink(seeded)
    make_training_rink(seeded)
    bare = make_rink(
        seeded,
        code="FB4",
        scoreboard=False,
        penalty_benches=False,
        balls_available=1,
        stick_sets=1,
        bib_sets=1,
        keeper_kits=1,
        eyewear_sets=1,
    )
    assert bare["id"] == 4
    for kwargs, code in [
        ({"rink_id": 2}, "floorball_format_needs_full_rink"),
        (
            {
                "rink_id": 1,
                "format": "three-a-side",
                "players": 6,
                "period_minutes": 15,
                "sticks_used": 4,
                "bibs_used": 6,
            },
            "floorball_format_needs_small_rink",
        ),
        (
            {
                "rink_id": 3,
                "format": "skills-practice",
                "purpose": "practice",
                "referee": "",
                "players": 4,
                "goals_used": 1,
                "balls_used": 1,
                "sticks_used": 4,
                "bibs_used": 4,
                "keeper_kits_used": 1,
            },
            None,
        ),
        ({"rink_id": 4}, "floorball_match_needs_scoreboard"),
    ]:
        if code is None:
            continue
        with pytest.raises(MoorwiseError) as exc:
            book(seeded, "2027-03-01T17:00", "2027-03-01T19:00", **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code
    # Penalty benches gate: scoreboard fitted, benches not.
    make_rink(seeded, code="FB5", penalty_benches=False)
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T19:00", rink_id=5)
    assert exc.value.code == "floorball_match_needs_penalty_benches"
    # Inventory gates, one item at a time.
    for field, kwargs in [
        ("balls", {"balls_available": 1}),
        ("sticks", {"stick_sets": 9}),
        ("bibs", {"bib_sets": 11}),
        ("keeper_kits", {"keeper_kits": 1}),
        ("eyewear", {"eyewear_sets": 11}),
    ]:
        rink = make_rink(seeded, code=f"FB-{field}", **kwargs)  # type: ignore[arg-type]
        with pytest.raises(MoorwiseError) as exc:
            book(
                seeded,
                "2027-03-01T17:00",
                "2027-03-01T19:00",
                rink_id=int(rink["id"]),  # type: ignore[arg-type]
                eyewear_used=12,
            )
        assert exc.value.code == f"floorball_{field}_exceed_rink"
    # Goals gate: skills practice at a one-goal training rink
    # is fine, but a two-goal ask there is refused by format
    # first; the fitted-goals gate covers a small rink built
    # with... every competitive rink carries two goals, so
    # exercise it through a training rink skills booking
    # asking for both goals.
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T17:00",
            "2027-03-01T18:00",
            rink_id=3,
            format="skills-practice",
            purpose="practice",
            referee="",
            players=4,
            goals_used=2,
            balls_used=1,
            sticks_used=4,
            bibs_used=4,
            keeper_kits_used=1,
        )
    assert exc.value.code == "invalid_floorball_goals_used"
    # Window gates: too short for the game clock plus breaks,
    # overlap refused, adjacency allowed, over four hours.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:19")
    assert exc.value.code == "floorball_window_too_short"
    first = book(seeded, "2027-03-01T17:00", "2027-03-01T18:20")
    assert first["id"] == 1
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T18:00", "2027-03-01T19:30")
    assert exc.value.code == "floorball_rink_occupied"
    adjacent = book(seeded, "2027-03-01T18:20", "2027-03-01T19:40")
    assert adjacent["id"] == 2
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-02T17:00",
            "2027-03-02T21:01",
            purpose="practice",
            referee="",
            balls_used=1,
            keeper_kits_used=0,
        )
    assert exc.value.code == "floorball_booking_too_long"
    exact = book(
        seeded,
        "2027-03-02T17:00",
        "2027-03-02T21:00",
        purpose="practice",
        referee="",
        balls_used=1,
        keeper_kits_used=0,
    )
    assert exact["id"] == 3


def test_invoice_deposit_and_report(seeded: sqlite3.Connection) -> None:
    make_rink(seeded)
    booking = book(
        seeded,
        "2027-03-01T17:00",
        "2027-03-01T18:40",
        purpose="tournament",
        level="advanced",
        coach="Sam Coach",
        second_referee="Sue Second",
        extra_time_minutes=10,
        penalty_shootout=True,
        eyewear_used=6,
    )
    assert booking["ball_cents"] == 250
    assert booking["stick_cents"] == 500
    assert booking["keeper_kit_cents"] == 1000
    floorball.transition_booking(seeded, ACTOR, 1, "completed")
    invoice = floorball.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    # 1.5h bills 2 started hours at 4000, 2 balls at 250,
    # 10 sticks at 500, 12 bibs at 150, 2 goalkeeper kits at
    # 1000, 6 eyewear at 200.
    assert invoice["total_cents"] == 8000 + 500 + 5000 + 1800 + 2000 + 1200
    with pytest.raises(MoorwiseError) as exc:
        floorball.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    assert exc.value.code == "floorball_booking_already_invoiced"
    floorball.settle_deposit(seeded, ACTOR, 1, "forfeited")
    report = floorball.floorball_report(seeded)
    assert report["rinks"] == 1
    assert report["rinks_by_kind"] == {"full": 1, "small": 0, "training": 0}
    assert report["rinks_by_surface"] == {
        "synthetic": 0,
        "parquet": 1,
        "sport-court": 0,
    }
    assert report["scoreboard_rinks"] == 1
    assert report["penalty_benches_rinks"] == 1
    assert report["goals"] == 2
    assert report["spectator_seats"] == 1000
    assert report["balls_available"] == 36
    assert report["stick_sets"] == 30
    assert report["bib_sets"] == 30
    assert report["keeper_kits"] == 4
    assert report["eyewear_sets"] == 30
    assert report["players"] == 12
    assert report["balls_used"] == 2
    assert report["sticks_used"] == 10
    assert report["bibs_used"] == 12
    assert report["keeper_kits_used"] == 2
    assert report["eyewear_used"] == 6
    assert report["bookings_by_format"] == {
        "six-a-side": 1,
        "three-a-side": 0,
        "skills-practice": 0,
    }
    assert report["bookings_by_purpose"] == {
        "match": 0,
        "practice": 0,
        "coaching": 0,
        "tournament": 1,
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
        "intermediate": 0,
        "advanced": 1,
        "all-levels": 0,
    }
    assert report["bookings_by_ball_type"] == {"standard": 1, "soft": 0}
    assert report["deposits_forfeited_cents"] == 6000


def test_cancelled_deposit_rules(seeded: sqlite3.Connection) -> None:
    make_rink(seeded)
    make_training_rink(seeded)
    book(seeded, "2027-03-01T17:00", "2027-03-01T19:00")
    floorball.transition_booking(seeded, ACTOR, 1, "cancelled")
    with pytest.raises(MoorwiseError) as exc:
        floorball.settle_deposit(seeded, ACTOR, 1, "forfeited")
    assert exc.value.code == "floorball_deposit_forfeit_needs_completed"
    floorball.settle_deposit(seeded, ACTOR, 1, "returned")
    with pytest.raises(MoorwiseError) as exc:
        floorball.settle_deposit(seeded, ACTOR, 1, "returned")
    assert exc.value.code == "floorball_deposit_already_settled"
    # The cancelled window is free again; junior skills
    # practice on the training rink with the soft ball and
    # eyewear for everyone invoices hour plus hire.
    booking = floorball.book_rink(
        seeded,
        ACTOR,
        rink_id=2,
        customer_id=1,
        starts_at="2027-03-01T17:00",
        ends_at="2027-03-01T18:00",
        players=4,
        format="skills-practice",
        purpose="coaching",
        division="junior",
        coach="Sam Coach",
        youngest_age=10,
        ball_type="soft",
        periods=2,
        period_minutes=15,
        goals_used=1,
        balls_used=1,
        sticks_used=3,
        bibs_used=4,
        keeper_kits_used=1,
        eyewear_used=4,
    )
    assert booking["id"] == 2
    floorball.transition_booking(seeded, ACTOR, 2, "completed")
    invoice = floorball.invoice_booking(seeded, ACTOR, booking_id=2, due_date="2027-03-15")
    assert invoice["total_cents"] == 4000 + 250 + 1500 + 600 + 1000 + 800


def test_rink_status_guard(seeded: sqlite3.Connection) -> None:
    make_rink(seeded)
    book(seeded, "2999-03-01T17:00", "2999-03-01T19:00")
    with pytest.raises(MoorwiseError) as exc:
        floorball.set_rink_status(seeded, ACTOR, 1, "maintenance")
    assert exc.value.code == "floorball_rink_has_future_bookings"
    floorball.transition_booking(seeded, ACTOR, 1, "cancelled")
    assert floorball.set_rink_status(seeded, ACTOR, 1, "maintenance")["status"] == "maintenance"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2999-03-02T17:00", "2999-03-02T19:00")
    assert exc.value.code == "floorball_rink_not_available"
