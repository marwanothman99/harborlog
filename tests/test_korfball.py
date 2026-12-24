import sqlite3

import pytest

from harborlog import korfball
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def make_court(
    conn: sqlite3.Connection,
    code: str = "KB1",
    kind: str = "indoor",
    court_size: str = "full",
    surface: str = "maple",
    capacity: int = 32,
    length_cm: int = 4000,
    width_cm: int = 2000,
    ceiling_cm: int = 900,
    korfs: int = 2,
    korf_height_cm: int = 350,
    spectator_seats: int = 500,
    floodlit: bool = False,
    scoreboard: bool = True,
    shot_clock: bool = True,
    post_padding: bool = True,
    balls_available: int = 24,
    bib_sets: int = 32,
    shoe_pairs: int = 32,
) -> dict[str, object]:
    return korfball.create_court(
        conn,
        ACTOR,
        code=code,
        name="Harbour korfball court",
        kind=kind,
        court_size=court_size,
        surface=surface,
        capacity=capacity,
        length_cm=length_cm,
        width_cm=width_cm,
        ceiling_cm=ceiling_cm,
        korfs=korfs,
        korf_height_cm=korf_height_cm,
        spectator_seats=spectator_seats,
        floodlit=floodlit,
        scoreboard=scoreboard,
        shot_clock=shot_clock,
        post_padding=post_padding,
        balls_available=balls_available,
        bib_sets=bib_sets,
        shoe_pairs=shoe_pairs,
        hourly_cents=4000,
        deposit_cents=6000,
        ball_cents=250,
        bib_cents=150,
        shoe_cents=300,
    )


def make_half_court(conn: sqlite3.Connection, code: str = "KB2") -> dict[str, object]:
    return make_court(
        conn,
        code=code,
        kind="outdoor",
        court_size="half",
        surface="acrylic",
        capacity=20,
        length_cm=2000,
        ceiling_cm=0,
        korfs=1,
        korf_height_cm=300,
        spectator_seats=0,
        scoreboard=True,
        shot_clock=False,
        post_padding=True,
        balls_available=12,
        bib_sets=12,
        shoe_pairs=12,
    )


def make_beach_court(conn: sqlite3.Connection, code: str = "KB3") -> dict[str, object]:
    return make_court(
        conn,
        code=code,
        kind="beach",
        court_size="half",
        surface="sand",
        capacity=16,
        length_cm=2000,
        ceiling_cm=0,
        korfs=1,
        spectator_seats=0,
        scoreboard=True,
        shot_clock=False,
        post_padding=True,
        balls_available=12,
        bib_sets=16,
        shoe_pairs=0,
    )


def book(
    conn: sqlite3.Connection,
    starts: str,
    ends: str,
    players: int = 16,
    court_id: int = 1,
    format: str = "eight-a-side",
    purpose: str = "match",
    division: str = "mixed",
    level: str = "all-levels",
    coach: str = "",
    referee: str = "Rae Referee",
    second_referee: str = "",
    youngest_age: int = 0,
    ball_size: str = "size-5",
    halves: int = 2,
    half_minutes: int = 25,
    extra_time_minutes: int = 0,
    korfs_used: int = 2,
    shot_clock_seconds: int = 0,
    wind_knots: int = 0,
    balls_used: int = 2,
    bibs_used: int = 16,
    shoes_used: int = 10,
) -> dict[str, object]:
    return korfball.book_court(
        conn,
        ACTOR,
        court_id=court_id,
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
        ball_size=ball_size,
        halves=halves,
        half_minutes=half_minutes,
        extra_time_minutes=extra_time_minutes,
        korfs_used=korfs_used,
        shot_clock_seconds=shot_clock_seconds,
        wind_knots=wind_knots,
        balls_used=balls_used,
        bibs_used=bibs_used,
        shoes_used=shoes_used,
    )


def test_court_crud_and_duplicate_code(seeded: sqlite3.Connection) -> None:
    court = make_court(seeded)
    assert court["kind"] == "indoor"
    assert court["korf_height_cm"] == 350
    assert korfball.get_court(seeded, 1)["code"] == "KB1"
    make_half_court(seeded)
    make_beach_court(seeded)
    assert [c["code"] for c in korfball.list_courts(seeded, kind="beach")] == ["KB3"]
    with pytest.raises(MoorwiseError) as exc:
        make_court(seeded)
    assert exc.value.code == "duplicate_korfball_code"


def test_court_validation(seeded: sqlite3.Connection) -> None:
    for kwargs, code in [
        ({"kind": "grass"}, "invalid_choice"),
        ({"court_size": "third"}, "invalid_choice"),
        ({"surface": "grass"}, "invalid_choice"),
        ({"kind": "outdoor", "ceiling_cm": 0}, "korfball_maple_floor_needs_indoor"),
        ({"surface": "acrylic"}, "korfball_hard_surface_needs_outdoor"),
        ({"surface": "artificial-grass"}, "korfball_hard_surface_needs_outdoor"),
        (
            {
                "kind": "beach",
                "court_size": "half",
                "surface": "synthetic",
                "capacity": 16,
                "length_cm": 2000,
                "ceiling_cm": 0,
                "korfs": 1,
            },
            "korfball_beach_needs_sand",
        ),
        ({"surface": "sand"}, "korfball_sand_needs_beach"),
        (
            {"kind": "beach", "surface": "sand", "ceiling_cm": 0},
            "korfball_beach_is_half_court",
        ),
        ({"capacity": 15}, "invalid_korfball_capacity"),
        ({"capacity": 33}, "invalid_korfball_capacity"),
        ({"capacity": True}, "invalid_korfball_capacity"),
        (
            {"court_size": "half", "capacity": 21, "length_cm": 2000, "korfs": 1},
            "invalid_korfball_capacity",
        ),
        ({"length_cm": 3799}, "invalid_korfball_length_cm"),
        ({"length_cm": 4001}, "invalid_korfball_length_cm"),
        (
            {"court_size": "half", "capacity": 20, "length_cm": 2200, "korfs": 1},
            "invalid_korfball_length_cm",
        ),
        ({"width_cm": 1799}, "invalid_korfball_width_cm"),
        ({"width_cm": 2101}, "invalid_korfball_width_cm"),
        ({"korfs": 1}, "invalid_korfball_korfs"),
        (
            {"court_size": "half", "capacity": 20, "length_cm": 2000, "korfs": 2},
            "invalid_korfball_korfs",
        ),
        ({"korf_height_cm": 249}, "invalid_korfball_korf_height_cm"),
        ({"korf_height_cm": 351}, "invalid_korfball_korf_height_cm"),
        ({"korf_height_cm": 325}, "invalid_korfball_korf_height_cm"),
        ({"ceiling_cm": 699}, "invalid_korfball_ceiling_cm"),
        ({"ceiling_cm": 1501}, "invalid_korfball_ceiling_cm"),
        (
            {"kind": "outdoor", "surface": "acrylic", "ceiling_cm": 100},
            "invalid_korfball_ceiling_cm",
        ),
        ({"spectator_seats": 501}, "invalid_korfball_spectator_seats"),
        ({"floodlit": True}, "korfball_indoor_not_floodlit"),
        (
            {
                "kind": "beach",
                "court_size": "half",
                "surface": "sand",
                "capacity": 16,
                "length_cm": 2000,
                "ceiling_cm": 0,
                "korfs": 1,
                "floodlit": True,
            },
            "korfball_beach_not_floodlit",
        ),
        ({"scoreboard": 1}, "invalid_korfball_scoreboard"),
        ({"shot_clock": 1}, "invalid_korfball_shot_clock"),
        ({"post_padding": 1}, "invalid_korfball_post_padding"),
        ({"scoreboard": False}, "korfball_shot_clock_needs_scoreboard"),
        ({"balls_available": 25}, "invalid_korfball_balls_available"),
        ({"bib_sets": 33}, "invalid_korfball_bib_sets"),
        ({"shoe_pairs": True}, "invalid_korfball_shoe_pairs"),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            make_court(seeded, **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code
    # Boundaries are allowed: smallest half court, lowest korf.
    court = make_court(
        seeded,
        kind="outdoor",
        court_size="half",
        surface="artificial-grass",
        capacity=8,
        length_cm=1800,
        width_cm=1800,
        ceiling_cm=0,
        korfs=1,
        korf_height_cm=250,
        spectator_seats=0,
        scoreboard=False,
        shot_clock=False,
        post_padding=False,
        balls_available=0,
        bib_sets=8,
        shoe_pairs=8,
    )
    assert court["capacity"] == 8


def test_booking_gates(seeded: sqlite3.Connection) -> None:
    make_court(seeded)
    make_half_court(seeded)
    make_beach_court(seeded)
    for kwargs, code in [
        ({"players": 15}, "invalid_korfball_players"),
        ({"players": True}, "invalid_korfball_players"),
        (
            {
                "format": "four-a-side",
                "players": 7,
                "half_minutes": 20,
                "korfs_used": 1,
                "bibs_used": 7,
            },
            "invalid_korfball_players",
        ),
        (
            {
                "format": "shooting-practice",
                "purpose": "practice",
                "players": 0,
                "korfs_used": 1,
                "bibs_used": 0,
                "shoes_used": 0,
            },
            "invalid_korfball_players",
        ),
        ({"format": "five-a-side"}, "invalid_choice"),
        ({"purpose": "league"}, "invalid_choice"),
        ({"division": "women"}, "invalid_choice"),
        ({"level": "pro"}, "invalid_choice"),
        ({"ball_size": "size-6"}, "invalid_choice"),
        (
            {"format": "shooting-practice", "korfs_used": 1},
            "korfball_shooting_practice_not_competitive",
        ),
        (
            {"format": "shooting-practice", "purpose": "tournament", "korfs_used": 1},
            "korfball_shooting_practice_not_competitive",
        ),
        ({"purpose": "coaching"}, "korfball_coaching_needs_coach"),
        ({"level": "advanced"}, "korfball_advanced_needs_coach"),
        ({"referee": ""}, "korfball_match_needs_referee"),
        (
            {"purpose": "tournament", "shot_clock_seconds": 25},
            "korfball_tournament_needs_second_referee",
        ),
        (
            {"purpose": "tournament", "second_referee": "rae referee", "shot_clock_seconds": 25},
            "korfball_second_referee_is_referee",
        ),
        (
            {
                "purpose": "tournament",
                "second_referee": "Sue Second",
                "level": "beginner",
                "shot_clock_seconds": 25,
            },
            "korfball_beginner_tournament",
        ),
        ({"coach": "x" * 121}, "invalid_korfball_coach"),
        ({"referee": "x" * 121}, "invalid_korfball_referee"),
        ({"second_referee": "x" * 121}, "invalid_korfball_second_referee"),
        (
            {"youngest_age": 5, "coach": "Sam Coach", "ball_size": "size-4", "half_minutes": 20},
            "korfball_too_young",
        ),
        ({"youngest_age": 121}, "invalid_korfball_youngest_age"),
        (
            {"youngest_age": 10, "ball_size": "size-4", "half_minutes": 20},
            "korfball_junior_needs_coach",
        ),
        ({"division": "junior"}, "korfball_junior_division_age"),
        ({"division": "junior", "youngest_age": 18}, "korfball_junior_division_age"),
        ({"division": "masters", "youngest_age": 34}, "korfball_masters_division_age"),
        (
            {"youngest_age": 10, "coach": "Sam Coach", "half_minutes": 20},
            "korfball_junior_ball_size",
        ),
        ({"youngest_age": 12, "ball_size": "size-4"}, "korfball_adult_ball_size"),
        ({"ball_size": "size-4"}, "korfball_adult_ball_size"),
        ({"halves": 1}, "invalid_korfball_halves"),
        ({"halves": 3}, "invalid_korfball_halves"),
        ({"half_minutes": 10}, "invalid_korfball_half_minutes"),
        ({"half_minutes": 35}, "invalid_korfball_half_minutes"),
        ({"half_minutes": 22}, "invalid_korfball_half_minutes"),
        ({"half_minutes": 20}, "invalid_korfball_half_minutes"),
        (
            {"format": "four-a-side", "players": 8, "korfs_used": 1, "bibs_used": 8},
            "invalid_korfball_half_minutes",
        ),
        (
            {"youngest_age": 10, "coach": "Sam Coach", "ball_size": "size-4"},
            "invalid_korfball_half_minutes",
        ),
        ({"extra_time_minutes": 3}, "invalid_korfball_extra_time_minutes"),
        ({"extra_time_minutes": 6}, "invalid_korfball_extra_time_minutes"),
        ({"extra_time_minutes": 5}, "korfball_extra_time_needs_tournament"),
        ({"korfs_used": 1}, "invalid_korfball_korfs_used"),
        ({"korfs_used": 3}, "invalid_korfball_korfs_used"),
        ({"shot_clock_seconds": 24}, "invalid_korfball_shot_clock_seconds"),
        ({"shot_clock_seconds": 30}, "invalid_korfball_shot_clock_seconds"),
        (
            {"purpose": "tournament", "second_referee": "Sue Second"},
            "korfball_tournament_needs_shot_clock",
        ),
        ({"wind_knots": 61}, "invalid_korfball_wind_knots"),
        ({"balls_used": 0}, "invalid_korfball_balls_used"),
        ({"balls_used": 13}, "invalid_korfball_balls_used"),
        ({"balls_used": 1}, "korfball_match_needs_balls"),
        ({"bibs_used": 17}, "invalid_korfball_bibs_used"),
        ({"shoes_used": 17}, "invalid_korfball_shoes_used"),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            book(seeded, "2027-03-01T17:00", "2027-03-01T19:00", **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code
    assert korfball.list_bookings(seeded) == []
    # A competitive window holds its halves plus breaks:
    # 2x25 needs 70 minutes for a match, 85 for a tournament
    # with extra time.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:09")
    assert exc.value.code == "korfball_window_too_short"
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T17:00",
            "2027-03-01T18:24",
            purpose="tournament",
            second_referee="Sue Second",
            extra_time_minutes=5,
            shot_clock_seconds=25,
        )
    assert exc.value.code == "korfball_window_too_short"
    # Eight-a-side needs the full court; the short formats
    # the half court, and mono-korfball never the beach.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T19:00", court_id=2)
    assert exc.value.code == "korfball_format_needs_full_court"
    short = {
        "format": "four-a-side",
        "players": 8,
        "half_minutes": 20,
        "korfs_used": 1,
        "bibs_used": 8,
        "shoes_used": 8,
    }
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T19:00", **short)  # type: ignore[arg-type]
    assert exc.value.code == "korfball_format_needs_half_court"
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T17:00",
            "2027-03-01T19:00",
            court_id=3,
            format="mono-korfball",
            players=8,
            half_minutes=20,
            korfs_used=1,
            bibs_used=8,
            shoes_used=0,
        )
    assert exc.value.code == "korfball_mono_not_on_beach"
    # Juniors shoot at the lowered korfs; a competitive
    # senior game at the senior korf.
    junior = {
        "division": "junior",
        "coach": "Sam Coach",
        "ball_size": "size-4",
        "half_minutes": 20,
        "format": "four-a-side",
        "players": 8,
        "korfs_used": 1,
        "bibs_used": 8,
        "shoes_used": 8,
    }
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T19:00", court_id=2, youngest_age=8, **junior)  # type: ignore[arg-type]
    assert exc.value.code == "korfball_junior_needs_lowest_korf"
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T17:00",
            "2027-03-01T19:00",
            court_id=3,
            youngest_age=10,
            **{**junior, "shoes_used": 0},
        )  # type: ignore[arg-type]
    assert exc.value.code == "korfball_junior_needs_lowered_korf"
    make_court(seeded, code="KB4", korf_height_cm=300)
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T19:00", court_id=4)
    assert exc.value.code == "korfball_match_needs_senior_korf"
    # A competitive game needs a scoreboard and padded posts;
    # a declared shot clock needs one fitted.
    make_court(seeded, code="KB5", scoreboard=False, shot_clock=False)
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T19:00", court_id=5)
    assert exc.value.code == "korfball_match_needs_scoreboard"
    make_court(seeded, code="KB6", post_padding=False)
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T19:00", court_id=6)
    assert exc.value.code == "korfball_match_needs_post_padding"
    make_court(seeded, code="KB7", shot_clock=False)
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T19:00", court_id=7, shot_clock_seconds=25)
    assert exc.value.code == "korfball_shot_clock_not_fitted"
    # Beach korfball is barefoot; no wind indoors; past the
    # limit outdoors play stops; an unlit court closes 19:00.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T19:00", court_id=3, **short)  # type: ignore[arg-type]
    assert exc.value.code == "korfball_beach_barefoot"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T19:00", wind_knots=10)
    assert exc.value.code == "korfball_indoor_wind"
    shooting = {
        "court_id": 2,
        "format": "shooting-practice",
        "purpose": "practice",
        "players": 6,
        "half_minutes": 20,
        "korfs_used": 1,
        "balls_used": 1,
        "bibs_used": 6,
        "shoes_used": 6,
    }
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:00", wind_knots=21, **shooting)  # type: ignore[arg-type]
    assert exc.value.code == "korfball_wind_too_strong"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T18:00", "2027-03-01T19:30", **shooting)  # type: ignore[arg-type]
    assert exc.value.code == "korfball_court_not_floodlit"
    assert korfball.list_bookings(seeded) == []
    # Inventory gates: balls, bibs, shoes.
    make_court(seeded, code="KB8", balls_available=2, bib_sets=2, shoe_pairs=2)
    for kwargs, code in [
        ({"balls_used": 12}, "korfball_balls_exceed_court"),
        ({"bibs_used": 16}, "korfball_bibs_exceed_court"),
        ({"bibs_used": 2, "shoes_used": 10}, "korfball_shoes_exceed_court"),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            book(seeded, "2027-03-01T17:00", "2027-03-01T19:00", court_id=8, **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code
    # Exactly the tournament window with extra time, two
    # referees named, shot clock running.
    booking = book(
        seeded,
        "2027-03-01T17:00",
        "2027-03-01T18:25",
        purpose="tournament",
        second_referee="Sue Second",
        extra_time_minutes=5,
        shot_clock_seconds=25,
    )
    assert booking["guests"] == 16
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T18:00", "2027-03-01T20:00")
    assert exc.value.code == "korfball_court_occupied"
    # Adjacent window does not clash; a junior four-a-side
    # match at the 300 cm korf; beach four-a-side barefoot at
    # exactly the wind limit, ending at close; masters from
    # thirty-five.
    book(seeded, "2027-03-01T18:25", "2027-03-01T20:00")
    book(seeded, "2027-03-01T17:00", "2027-03-01T18:00", court_id=2, youngest_age=10, **junior)  # type: ignore[arg-type]
    book(
        seeded,
        "2027-03-01T18:00",
        "2027-03-01T19:00",
        court_id=3,
        wind_knots=20,
        **{**short, "shoes_used": 0},
    )  # type: ignore[arg-type]
    book(seeded, "2027-03-02T17:00", "2027-03-02T19:00", division="masters", youngest_age=35)
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-03T17:00", "2027-03-03T21:01")
    assert exc.value.code == "korfball_booking_too_long"
    # Exactly four hours is allowed.
    book(seeded, "2027-03-03T17:00", "2027-03-03T21:00")


def test_invoice_deposit_and_report(seeded: sqlite3.Connection) -> None:
    make_court(seeded)
    booking = book(seeded, "2027-03-01T17:00", "2027-03-01T18:30")
    assert booking["ball_cents"] == 250
    assert booking["bib_cents"] == 150
    assert booking["shoe_cents"] == 300
    korfball.transition_booking(seeded, ACTOR, 1, "completed")
    invoice = korfball.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    # 1.5h bills 2 started hours at 4000, 2 balls at 250,
    # 16 bibs at 150, 10 shoes at 300.
    assert invoice["total_cents"] == 8000 + 500 + 2400 + 3000
    with pytest.raises(MoorwiseError) as exc:
        korfball.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    assert exc.value.code == "korfball_booking_already_invoiced"
    korfball.settle_deposit(seeded, ACTOR, 1, "forfeited")
    report = korfball.korfball_report(seeded)
    assert report["courts"] == 1
    assert report["courts_by_kind"] == {"indoor": 1, "outdoor": 0, "beach": 0}
    assert report["courts_by_court_size"] == {"full": 1, "half": 0}
    assert report["courts_by_surface"] == {
        "maple": 1,
        "synthetic": 0,
        "artificial-grass": 0,
        "acrylic": 0,
        "sand": 0,
    }
    assert report["floodlit_courts"] == 0
    assert report["scoreboard_courts"] == 1
    assert report["shot_clock_courts"] == 1
    assert report["post_padding_courts"] == 1
    assert report["korfs"] == 2
    assert report["spectator_seats"] == 500
    assert report["balls_available"] == 24
    assert report["bib_sets"] == 32
    assert report["shoe_pairs"] == 32
    assert report["players"] == 16
    assert report["balls_used"] == 2
    assert report["bibs_used"] == 16
    assert report["shoes_used"] == 10
    assert report["bookings_by_format"] == {
        "eight-a-side": 1,
        "four-a-side": 0,
        "mono-korfball": 0,
        "shooting-practice": 0,
    }
    assert report["bookings_by_purpose"] == {
        "match": 1,
        "practice": 0,
        "coaching": 0,
        "tournament": 0,
    }
    assert report["bookings_by_division"] == {"mixed": 1, "junior": 0, "masters": 0}
    assert report["bookings_by_level"] == {
        "beginner": 0,
        "intermediate": 0,
        "advanced": 0,
        "all-levels": 1,
    }
    assert report["bookings_by_ball_size"] == {"size-4": 0, "size-5": 1}
    assert report["deposits_forfeited_cents"] == 6000


def test_cancelled_deposit_rules(seeded: sqlite3.Connection) -> None:
    make_court(seeded)
    book(seeded, "2027-03-01T17:00", "2027-03-01T19:00")
    korfball.transition_booking(seeded, ACTOR, 1, "cancelled")
    with pytest.raises(MoorwiseError) as exc:
        korfball.settle_deposit(seeded, ACTOR, 1, "forfeited")
    assert exc.value.code == "korfball_deposit_forfeit_needs_completed"
    korfball.settle_deposit(seeded, ACTOR, 1, "returned")
    with pytest.raises(MoorwiseError) as exc:
        korfball.settle_deposit(seeded, ACTOR, 1, "returned")
    assert exc.value.code == "korfball_deposit_already_settled"
    # The cancelled window is free again; shooting practice
    # with no hire beyond one ball invoices hour plus ball.
    booking = korfball.book_court(
        seeded,
        ACTOR,
        court_id=1,
        customer_id=1,
        starts_at="2027-03-01T17:00",
        ends_at="2027-03-01T18:00",
        players=2,
        format="shooting-practice",
        purpose="practice",
        half_minutes=20,
        korfs_used=1,
        balls_used=1,
    )
    assert booking["id"] == 2
    korfball.transition_booking(seeded, ACTOR, 2, "completed")
    invoice = korfball.invoice_booking(seeded, ACTOR, booking_id=2, due_date="2027-03-15")
    assert invoice["total_cents"] == 4000 + 250


def test_court_status_guard(seeded: sqlite3.Connection) -> None:
    make_court(seeded)
    book(seeded, "2999-03-01T17:00", "2999-03-01T19:00")
    with pytest.raises(MoorwiseError) as exc:
        korfball.set_court_status(seeded, ACTOR, 1, "maintenance")
    assert exc.value.code == "korfball_court_has_future_bookings"
    korfball.transition_booking(seeded, ACTOR, 1, "cancelled")
    assert korfball.set_court_status(seeded, ACTOR, 1, "maintenance")["status"] == "maintenance"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2999-03-02T17:00", "2999-03-02T19:00")
    assert exc.value.code == "korfball_court_not_available"
