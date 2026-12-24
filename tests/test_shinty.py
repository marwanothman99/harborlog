import sqlite3

import pytest

from harborlog import shinty
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def make_pitch(
    conn: sqlite3.Connection,
    code: str = "SH1",
    kind: str = "full",
    surface: str = "grass",
    capacity: int = 40,
    length_cm: int = 14000,
    width_cm: int = 7000,
    ceiling_cm: int = 0,
    goals: int = 2,
    spectator_seats: int = 1000,
    changing_rooms: int = 4,
    floodlit: bool = True,
    scoreboard: bool = True,
    goal_nets: bool = True,
    boards: bool = False,
    balls_available: int = 24,
    caman_sets: int = 40,
    helmet_sets: int = 40,
    bib_sets: int = 40,
    boot_pairs: int = 40,
    keeper_kits: int = 4,
) -> dict[str, object]:
    return shinty.create_pitch(
        conn,
        ACTOR,
        code=code,
        name="Harbour shinty pitch",
        kind=kind,
        surface=surface,
        capacity=capacity,
        length_cm=length_cm,
        width_cm=width_cm,
        ceiling_cm=ceiling_cm,
        goals=goals,
        spectator_seats=spectator_seats,
        changing_rooms=changing_rooms,
        floodlit=floodlit,
        scoreboard=scoreboard,
        goal_nets=goal_nets,
        boards=boards,
        balls_available=balls_available,
        caman_sets=caman_sets,
        helmet_sets=helmet_sets,
        bib_sets=bib_sets,
        boot_pairs=boot_pairs,
        keeper_kits=keeper_kits,
        hourly_cents=4000,
        deposit_cents=6000,
        ball_cents=250,
        caman_cents=500,
        helmet_cents=400,
        bib_cents=150,
        boot_cents=300,
        keeper_kit_cents=1000,
    )


def make_indoor(conn: sqlite3.Connection, code: str = "SH2") -> dict[str, object]:
    return make_pitch(
        conn,
        code=code,
        kind="indoor",
        surface="sport-court",
        capacity=20,
        length_cm=4000,
        width_cm=2000,
        ceiling_cm=800,
        spectator_seats=100,
        changing_rooms=2,
        floodlit=False,
        boards=True,
        balls_available=12,
        caman_sets=20,
        helmet_sets=20,
        bib_sets=20,
        boot_pairs=20,
        keeper_kits=2,
    )


def make_training(conn: sqlite3.Connection, code: str = "SH3") -> dict[str, object]:
    return make_pitch(
        conn,
        code=code,
        kind="training",
        surface="artificial",
        capacity=24,
        length_cm=8000,
        width_cm=4500,
        goals=1,
        spectator_seats=0,
        changing_rooms=0,
        floodlit=False,
        scoreboard=False,
        goal_nets=False,
        balls_available=12,
        caman_sets=24,
        helmet_sets=24,
        bib_sets=24,
        boot_pairs=24,
        keeper_kits=2,
    )


def book(
    conn: sqlite3.Connection,
    starts: str,
    ends: str,
    players: int = 24,
    pitch_id: int = 1,
    format: str = "twelve-a-side",
    purpose: str = "match",
    division: str = "men",
    level: str = "all-levels",
    coach: str = "",
    referee: str = "Rob Referee",
    goal_judge: str = "",
    youngest_age: int = 0,
    halves: int = 2,
    half_minutes: int = 45,
    extra_time_minutes: int = 0,
    goals_used: int = 2,
    wind_knots: int = 0,
    balls_used: int = 2,
    camans_used: int = 24,
    helmets_used: int = 10,
    bibs_used: int = 24,
    boots_used: int = 20,
    keeper_kits_used: int = 2,
) -> dict[str, object]:
    return shinty.book_pitch(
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
        goal_judge=goal_judge,
        youngest_age=youngest_age,
        halves=halves,
        half_minutes=half_minutes,
        extra_time_minutes=extra_time_minutes,
        goals_used=goals_used,
        wind_knots=wind_knots,
        balls_used=balls_used,
        camans_used=camans_used,
        helmets_used=helmets_used,
        bibs_used=bibs_used,
        boots_used=boots_used,
        keeper_kits_used=keeper_kits_used,
    )


def test_pitch_crud_and_duplicate_code(seeded: sqlite3.Connection) -> None:
    pitch = make_pitch(seeded)
    assert pitch["kind"] == "full"
    assert pitch["goals"] == 2
    assert shinty.get_pitch(seeded, 1)["code"] == "SH1"
    make_indoor(seeded)
    assert [p["code"] for p in shinty.list_pitches(seeded, kind="indoor")] == ["SH2"]
    with pytest.raises(MoorwiseError) as exc:
        make_pitch(seeded)
    assert exc.value.code == "duplicate_shinty_code"


def test_pitch_validation(seeded: sqlite3.Connection) -> None:
    indoor = {
        "kind": "indoor",
        "surface": "synthetic",
        "capacity": 20,
        "length_cm": 4000,
        "width_cm": 2000,
        "ceiling_cm": 800,
        "floodlit": False,
        "caman_sets": 20,
        "helmet_sets": 20,
        "bib_sets": 20,
        "boot_pairs": 20,
    }
    for kwargs, code in [
        ({"kind": "beach"}, "invalid_choice"),
        ({"surface": "clay"}, "invalid_choice"),
        ({**indoor, "surface": "grass"}, "shinty_turf_needs_outdoor"),
        ({**indoor, "surface": "hybrid"}, "shinty_turf_needs_outdoor"),
        ({**indoor, "surface": "artificial"}, "shinty_turf_needs_outdoor"),
        ({"surface": "synthetic"}, "shinty_hall_surface_needs_small_pitch"),
        ({"surface": "sport-court"}, "shinty_hall_surface_needs_small_pitch"),
        ({"capacity": 23}, "invalid_shinty_capacity"),
        ({"capacity": 41}, "invalid_shinty_capacity"),
        ({"capacity": True}, "invalid_shinty_capacity"),
        ({**indoor, "capacity": 21}, "invalid_shinty_capacity"),
        ({"length_cm": 12799}, "invalid_shinty_length_cm"),
        ({"length_cm": 15501}, "invalid_shinty_length_cm"),
        ({**indoor, "length_cm": 2999}, "invalid_shinty_length_cm"),
        ({"width_cm": 6399}, "invalid_shinty_width_cm"),
        ({"width_cm": 7301}, "invalid_shinty_width_cm"),
        ({**indoor, "width_cm": 2501}, "invalid_shinty_width_cm"),
        ({"goals": 0}, "invalid_shinty_goals"),
        ({"goals": 3}, "invalid_shinty_goals"),
        ({"goals": 1}, "invalid_shinty_goals"),
        ({**indoor, "goals": 1}, "invalid_shinty_goals"),
        ({"ceiling_cm": 100}, "invalid_shinty_ceiling_cm"),
        ({**indoor, "ceiling_cm": 499}, "invalid_shinty_ceiling_cm"),
        ({**indoor, "ceiling_cm": 1201}, "invalid_shinty_ceiling_cm"),
        ({"spectator_seats": 1001}, "invalid_shinty_spectator_seats"),
        ({"changing_rooms": 9}, "invalid_shinty_changing_rooms"),
        ({"balls_available": 25}, "invalid_shinty_balls_available"),
        ({"keeper_kits": 5}, "invalid_shinty_keeper_kits"),
        ({**indoor, "floodlit": True}, "shinty_indoor_not_floodlit"),
        ({"scoreboard": 1}, "invalid_shinty_scoreboard"),
        ({"goal_nets": 1}, "invalid_shinty_goal_nets"),
        ({"boards": 1}, "invalid_shinty_boards"),
        ({"boards": True}, "shinty_boards_need_indoor"),
        ({"caman_sets": 41}, "invalid_shinty_caman_sets"),
        ({"helmet_sets": 41}, "invalid_shinty_helmet_sets"),
        ({"bib_sets": 41}, "invalid_shinty_bib_sets"),
        ({"boot_pairs": True}, "invalid_shinty_boot_pairs"),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            make_pitch(seeded, **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code
    # Boundaries are allowed: smallest training pitch, one
    # hail, hall surface outdoors.
    pitch = make_pitch(
        seeded,
        kind="training",
        surface="synthetic",
        capacity=12,
        length_cm=6000,
        width_cm=3500,
        goals=1,
        spectator_seats=0,
        changing_rooms=0,
        floodlit=False,
        scoreboard=False,
        goal_nets=False,
        balls_available=0,
        caman_sets=12,
        helmet_sets=12,
        bib_sets=12,
        boot_pairs=12,
        keeper_kits=0,
    )
    assert pitch["capacity"] == 12


def test_booking_gates(seeded: sqlite3.Connection) -> None:
    make_pitch(seeded)
    make_indoor(seeded)
    make_training(seeded)
    for kwargs, code in [
        ({"players": 23, "camans_used": 23, "bibs_used": 23}, "invalid_shinty_players"),
        ({"players": True}, "invalid_shinty_players"),
        (
            {
                "format": "six-a-side",
                "players": 11,
                "half_minutes": 30,
                "camans_used": 11,
                "bibs_used": 11,
                "boots_used": 11,
            },
            "invalid_shinty_players",
        ),
        (
            {
                "format": "skills-practice",
                "purpose": "practice",
                "players": 0,
                "goals_used": 1,
                "camans_used": 0,
                "helmets_used": 0,
                "bibs_used": 0,
                "boots_used": 0,
            },
            "invalid_shinty_players",
        ),
        ({"format": "nine-a-side"}, "invalid_choice"),
        ({"purpose": "league"}, "invalid_choice"),
        ({"division": "coed"}, "invalid_choice"),
        ({"level": "pro"}, "invalid_choice"),
        ({"format": "skills-practice"}, "shinty_skills_practice_not_competitive"),
        (
            {"format": "skills-practice", "purpose": "tournament"},
            "shinty_skills_practice_not_competitive",
        ),
        ({"purpose": "coaching"}, "shinty_coaching_needs_coach"),
        ({"level": "advanced"}, "shinty_advanced_needs_coach"),
        ({"referee": ""}, "shinty_match_needs_referee"),
        ({"purpose": "tournament"}, "shinty_tournament_needs_goal_judge"),
        (
            {"purpose": "tournament", "goal_judge": "rob referee"},
            "shinty_goal_judge_is_referee",
        ),
        (
            {"purpose": "tournament", "goal_judge": "Gail Judge", "level": "beginner"},
            "shinty_beginner_tournament",
        ),
        ({"coach": "x" * 121}, "invalid_shinty_coach"),
        ({"referee": "x" * 121}, "invalid_shinty_referee"),
        ({"goal_judge": "x" * 121}, "invalid_shinty_goal_judge"),
        (
            {"youngest_age": 6, "coach": "Sam Coach", "half_minutes": 25, "helmets_used": 24},
            "shinty_too_young",
        ),
        ({"youngest_age": 121}, "invalid_shinty_youngest_age"),
        (
            {"youngest_age": 10, "half_minutes": 25, "helmets_used": 24},
            "shinty_junior_needs_coach",
        ),
        ({"division": "junior", "half_minutes": 30}, "shinty_junior_division_age"),
        (
            {"division": "junior", "youngest_age": 18, "half_minutes": 30},
            "shinty_junior_division_age",
        ),
        ({"halves": 1}, "invalid_shinty_halves"),
        ({"halves": 3}, "invalid_shinty_halves"),
        ({"half_minutes": 22}, "invalid_shinty_half_minutes"),
        ({"half_minutes": 50}, "invalid_shinty_half_minutes"),
        ({"half_minutes": 35}, "invalid_shinty_half_minutes"),
        ({"division": "women"}, "invalid_shinty_half_minutes"),
        (
            {
                "format": "six-a-side",
                "players": 12,
                "camans_used": 12,
                "bibs_used": 12,
                "boots_used": 12,
            },
            "invalid_shinty_half_minutes",
        ),
        (
            {
                "format": "six-a-side",
                "youngest_age": 10,
                "coach": "Sam Coach",
                "half_minutes": 30,
                "helmets_used": 24,
            },
            "invalid_shinty_half_minutes",
        ),
        (
            {"division": "junior", "youngest_age": 15, "helmets_used": 24},
            "invalid_shinty_half_minutes",
        ),
        ({"extra_time_minutes": 5}, "invalid_shinty_extra_time_minutes"),
        ({"extra_time_minutes": 30}, "invalid_shinty_extra_time_minutes"),
        ({"extra_time_minutes": 10}, "shinty_extra_time_needs_tournament"),
        ({"goals_used": 1}, "invalid_shinty_goals_used"),
        ({"goals_used": 3}, "invalid_shinty_goals_used"),
        ({"wind_knots": 61}, "invalid_shinty_wind_knots"),
        ({"balls_used": 0}, "invalid_shinty_balls_used"),
        ({"balls_used": 13}, "invalid_shinty_balls_used"),
        ({"balls_used": 1}, "shinty_match_needs_balls"),
        ({"keeper_kits_used": 5}, "invalid_shinty_keeper_kits_used"),
        ({"keeper_kits_used": 1}, "shinty_match_needs_keeper_kits"),
        (
            {
                "format": "skills-practice",
                "purpose": "practice",
                "players": 6,
                "goals_used": 1,
                "camans_used": 6,
                "helmets_used": 6,
                "bibs_used": 6,
                "boots_used": 6,
                "keeper_kits_used": 3,
            },
            "invalid_shinty_keeper_kits_used",
        ),
        ({"camans_used": 25}, "invalid_shinty_camans_used"),
        ({"helmets_used": 25}, "invalid_shinty_helmets_used"),
        ({"bibs_used": 25}, "invalid_shinty_bibs_used"),
        ({"boots_used": 25}, "invalid_shinty_boots_used"),
        ({"camans_used": 23}, "shinty_match_needs_camans"),
        (
            {"youngest_age": 15, "helmets_used": 23},
            "shinty_junior_needs_helmets",
        ),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            book(seeded, "2027-03-01T17:00", "2027-03-01T19:30", **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code
    assert shinty.list_bookings(seeded) == []
    # A competitive window holds its halves plus breaks:
    # 2x45 needs 110 minutes for a match, 140 for a
    # tournament with twenty minutes of extra time.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:49")
    assert exc.value.code == "shinty_window_too_short"
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T17:00",
            "2027-03-01T19:19",
            purpose="tournament",
            goal_judge="Gail Judge",
            extra_time_minutes=20,
        )
    assert exc.value.code == "shinty_window_too_short"
    # Twelve-a-side needs the full pitch; six-a-side a small
    # one; a booking uses no more hails than the pitch has.
    six = {
        "format": "six-a-side",
        "players": 12,
        "half_minutes": 30,
        "camans_used": 12,
        "helmets_used": 12,
        "bibs_used": 12,
        "boots_used": 12,
    }
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T19:30", pitch_id=3)
    assert exc.value.code == "shinty_twelve_needs_full_pitch"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:30", **six)  # type: ignore[arg-type]
    assert exc.value.code == "shinty_six_needs_small_pitch"
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T17:00",
            "2027-03-01T18:00",
            pitch_id=3,
            format="skills-practice",
            purpose="practice",
            players=6,
            camans_used=6,
            helmets_used=6,
            bibs_used=6,
            boots_used=6,
            keeper_kits_used=0,
        )
    assert exc.value.code == "shinty_goals_beyond_pitch"
    # A competitive game needs a scoreboard and netted hails.
    make_pitch(seeded, code="SH4", scoreboard=False)
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T19:30", pitch_id=4)
    assert exc.value.code == "shinty_match_needs_scoreboard"
    make_pitch(seeded, code="SH5", goal_nets=False)
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T19:30", pitch_id=5)
    assert exc.value.code == "shinty_match_needs_goal_nets"
    # No wind indoors; past the limit outdoors play stops;
    # an unlit outdoor pitch closes at 19:00.
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T17:00",
            "2027-03-01T18:30",
            pitch_id=2,
            wind_knots=10,
            **six,  # type: ignore[arg-type]
        )
    assert exc.value.code == "shinty_indoor_wind"
    skills = {
        "pitch_id": 3,
        "format": "skills-practice",
        "purpose": "practice",
        "players": 6,
        "goals_used": 1,
        "balls_used": 1,
        "camans_used": 6,
        "helmets_used": 6,
        "bibs_used": 6,
        "boots_used": 6,
        "keeper_kits_used": 0,
    }
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:00", wind_knots=31, **skills)  # type: ignore[arg-type]
    assert exc.value.code == "shinty_wind_too_strong"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T18:00", "2027-03-01T19:30", **skills)  # type: ignore[arg-type]
    assert exc.value.code == "shinty_pitch_not_floodlit"
    assert shinty.list_bookings(seeded) == []
    # Inventory gates: balls, camans, helmets, bibs, boots,
    # goalkeeper kits.
    make_pitch(
        seeded,
        code="SH6",
        balls_available=2,
        caman_sets=24,
        helmet_sets=2,
        bib_sets=2,
        boot_pairs=2,
        keeper_kits=2,
    )
    for kwargs, code in [
        ({"balls_used": 12}, "shinty_balls_exceed_pitch"),
        (
            {"camans_used": 24, "players": 30, "bibs_used": 2, "boots_used": 2, "helmets_used": 2},
            "shinty_camans_exceed_pitch",
        ),
        ({"helmets_used": 10}, "shinty_helmets_exceed_pitch"),
        ({"helmets_used": 2, "bibs_used": 24}, "shinty_bibs_exceed_pitch"),
        ({"helmets_used": 2, "bibs_used": 2}, "shinty_boots_exceed_pitch"),
        (
            {"helmets_used": 2, "bibs_used": 2, "boots_used": 2, "keeper_kits_used": 4},
            "shinty_keeper_kits_exceed_pitch",
        ),
    ]:
        # The caman gate needs more players than camans held,
        # so that case asks for thirty players.
        if kwargs.get("players") == 30:
            kwargs = {**kwargs, "camans_used": 30}
        with pytest.raises(MoorwiseError) as exc:
            book(seeded, "2027-03-01T17:00", "2027-03-01T19:30", pitch_id=6, **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code
    # Exactly the tournament window with extra time, both
    # officials named, at the wind limit.
    booking = book(
        seeded,
        "2027-03-01T17:00",
        "2027-03-01T19:20",
        purpose="tournament",
        goal_judge="Gail Judge",
        extra_time_minutes=20,
        wind_knots=30,
    )
    assert booking["guests"] == 24
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T18:00", "2027-03-01T20:00")
    assert exc.value.code == "shinty_pitch_occupied"
    # Adjacent window does not clash; six-a-side indoors; a
    # junior match in helmets; skills practice outdoors at
    # exactly the wind limit, ending at close.
    book(seeded, "2027-03-01T19:20", "2027-03-01T21:20")
    book(seeded, "2027-03-02T17:00", "2027-03-02T18:20", pitch_id=2, **six)  # type: ignore[arg-type]
    book(
        seeded,
        "2027-03-03T17:00",
        "2027-03-03T18:30",
        division="junior",
        coach="Sam Coach",
        youngest_age=12,
        format="six-a-side",
        pitch_id=2,
        players=12,
        half_minutes=25,
        camans_used=12,
        helmets_used=12,
        bibs_used=12,
        boots_used=12,
    )
    book(seeded, "2027-03-01T18:00", "2027-03-01T19:00", wind_knots=30, **skills)  # type: ignore[arg-type]
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-04T17:00", "2027-03-04T22:01")
    assert exc.value.code == "shinty_booking_too_long"
    # Exactly five hours is allowed.
    book(seeded, "2027-03-04T17:00", "2027-03-04T22:00")


def test_invoice_deposit_and_report(seeded: sqlite3.Connection) -> None:
    make_pitch(seeded)
    booking = book(seeded, "2027-03-01T17:00", "2027-03-01T19:00")
    assert booking["ball_cents"] == 250
    assert booking["caman_cents"] == 500
    assert booking["keeper_kit_cents"] == 1000
    shinty.transition_booking(seeded, ACTOR, 1, "completed")
    invoice = shinty.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    # 2h bills 2 started hours at 4000, 2 balls at 250,
    # 24 camans at 500, 10 helmets at 400, 24 bibs at 150,
    # 20 boots at 300, 2 keeper kits at 1000.
    assert invoice["total_cents"] == 8000 + 500 + 12000 + 4000 + 3600 + 6000 + 2000
    with pytest.raises(MoorwiseError) as exc:
        shinty.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    assert exc.value.code == "shinty_booking_already_invoiced"
    shinty.settle_deposit(seeded, ACTOR, 1, "forfeited")
    report = shinty.shinty_report(seeded)
    assert report["pitches"] == 1
    assert report["pitches_by_kind"] == {"full": 1, "training": 0, "indoor": 0}
    assert report["pitches_by_surface"] == {
        "grass": 1,
        "hybrid": 0,
        "artificial": 0,
        "synthetic": 0,
        "sport-court": 0,
    }
    assert report["floodlit_pitches"] == 1
    assert report["scoreboard_pitches"] == 1
    assert report["goal_nets_pitches"] == 1
    assert report["boards_pitches"] == 0
    assert report["goals"] == 2
    assert report["spectator_seats"] == 1000
    assert report["changing_rooms"] == 4
    assert report["balls_available"] == 24
    assert report["caman_sets"] == 40
    assert report["helmet_sets"] == 40
    assert report["bib_sets"] == 40
    assert report["boot_pairs"] == 40
    assert report["keeper_kits"] == 4
    assert report["players"] == 24
    assert report["balls_used"] == 2
    assert report["camans_used"] == 24
    assert report["helmets_used"] == 10
    assert report["bibs_used"] == 24
    assert report["boots_used"] == 20
    assert report["keeper_kits_used"] == 2
    assert report["bookings_by_format"] == {
        "twelve-a-side": 1,
        "six-a-side": 0,
        "skills-practice": 0,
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
    assert report["bookings_by_level"] == {
        "beginner": 0,
        "intermediate": 0,
        "advanced": 0,
        "all-levels": 1,
    }
    assert report["deposits_forfeited_cents"] == 6000


def test_cancelled_deposit_rules(seeded: sqlite3.Connection) -> None:
    make_pitch(seeded)
    book(seeded, "2027-03-01T17:00", "2027-03-01T19:30")
    shinty.transition_booking(seeded, ACTOR, 1, "cancelled")
    with pytest.raises(MoorwiseError) as exc:
        shinty.settle_deposit(seeded, ACTOR, 1, "forfeited")
    assert exc.value.code == "shinty_deposit_forfeit_needs_completed"
    shinty.settle_deposit(seeded, ACTOR, 1, "returned")
    with pytest.raises(MoorwiseError) as exc:
        shinty.settle_deposit(seeded, ACTOR, 1, "returned")
    assert exc.value.code == "shinty_deposit_already_settled"
    # The cancelled window is free again; skills practice
    # with no hire beyond one ball invoices hour plus ball.
    booking = shinty.book_pitch(
        seeded,
        ACTOR,
        pitch_id=1,
        customer_id=1,
        starts_at="2027-03-01T17:00",
        ends_at="2027-03-01T18:00",
        players=2,
        format="skills-practice",
        purpose="practice",
        goals_used=1,
        balls_used=1,
    )
    assert booking["id"] == 2
    shinty.transition_booking(seeded, ACTOR, 2, "completed")
    invoice = shinty.invoice_booking(seeded, ACTOR, booking_id=2, due_date="2027-03-15")
    assert invoice["total_cents"] == 4000 + 250


def test_pitch_status_guard(seeded: sqlite3.Connection) -> None:
    make_pitch(seeded)
    book(seeded, "2999-03-01T17:00", "2999-03-01T19:30")
    with pytest.raises(MoorwiseError) as exc:
        shinty.set_pitch_status(seeded, ACTOR, 1, "maintenance")
    assert exc.value.code == "shinty_pitch_has_future_bookings"
    shinty.transition_booking(seeded, ACTOR, 1, "cancelled")
    assert shinty.set_pitch_status(seeded, ACTOR, 1, "maintenance")["status"] == "maintenance"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2999-03-02T17:00", "2999-03-02T19:30")
    assert exc.value.code == "shinty_pitch_not_available"
