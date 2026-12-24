import sqlite3

import pytest

from harborlog import tchoukball
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def make_court(
    conn: sqlite3.Connection,
    code: str = "TB1",
    kind: str = "indoor",
    court_size: str = "full",
    surface: str = "maple",
    capacity: int = 28,
    length_cm: int = 4000,
    width_cm: int = 2000,
    ceiling_cm: int = 900,
    rebound_frames: int = 2,
    forbidden_zone_cm: int = 300,
    spectator_seats: int = 500,
    floodlit: bool = False,
    scoreboard: bool = True,
    landing_mats: bool = True,
    balls_available: int = 24,
    bib_sets: int = 28,
    knee_pads: int = 28,
    shoe_pairs: int = 28,
) -> dict[str, object]:
    return tchoukball.create_court(
        conn,
        ACTOR,
        code=code,
        name="Harbour tchoukball court",
        kind=kind,
        court_size=court_size,
        surface=surface,
        capacity=capacity,
        length_cm=length_cm,
        width_cm=width_cm,
        ceiling_cm=ceiling_cm,
        rebound_frames=rebound_frames,
        forbidden_zone_cm=forbidden_zone_cm,
        spectator_seats=spectator_seats,
        floodlit=floodlit,
        scoreboard=scoreboard,
        landing_mats=landing_mats,
        balls_available=balls_available,
        bib_sets=bib_sets,
        knee_pads=knee_pads,
        shoe_pairs=shoe_pairs,
        hourly_cents=4000,
        deposit_cents=6000,
        ball_cents=250,
        bib_cents=150,
        knee_pad_cents=200,
        shoe_cents=300,
    )


def make_reduced_court(conn: sqlite3.Connection, code: str = "TB2") -> dict[str, object]:
    return make_court(
        conn,
        code=code,
        kind="outdoor",
        court_size="reduced",
        surface="acrylic",
        capacity=20,
        length_cm=3000,
        width_cm=1600,
        ceiling_cm=0,
        forbidden_zone_cm=250,
        spectator_seats=0,
        balls_available=12,
        bib_sets=12,
        knee_pads=12,
        shoe_pairs=12,
    )


def make_beach_court(conn: sqlite3.Connection, code: str = "TB3") -> dict[str, object]:
    return make_court(
        conn,
        code=code,
        kind="beach",
        court_size="reduced",
        surface="sand",
        capacity=16,
        length_cm=2800,
        width_cm=1600,
        ceiling_cm=0,
        spectator_seats=0,
        balls_available=12,
        bib_sets=16,
        knee_pads=16,
        shoe_pairs=0,
    )


def book(
    conn: sqlite3.Connection,
    starts: str,
    ends: str,
    players: int = 14,
    court_id: int = 1,
    format: str = "seven-a-side",
    purpose: str = "match",
    division: str = "mixed",
    level: str = "all-levels",
    coach: str = "",
    referee: str = "Rae Referee",
    second_referee: str = "",
    youngest_age: int = 0,
    ball_size: str = "size-2",
    periods: int = 3,
    period_minutes: int = 15,
    extra_time_minutes: int = 0,
    frames_used: int = 2,
    max_passes: int = 3,
    wind_knots: int = 0,
    balls_used: int = 2,
    bibs_used: int = 14,
    knee_pads_used: int = 10,
    shoes_used: int = 10,
) -> dict[str, object]:
    return tchoukball.book_court(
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
        periods=periods,
        period_minutes=period_minutes,
        extra_time_minutes=extra_time_minutes,
        frames_used=frames_used,
        max_passes=max_passes,
        wind_knots=wind_knots,
        balls_used=balls_used,
        bibs_used=bibs_used,
        knee_pads_used=knee_pads_used,
        shoes_used=shoes_used,
    )


def test_court_crud_and_duplicate_code(seeded: sqlite3.Connection) -> None:
    court = make_court(seeded)
    assert court["kind"] == "indoor"
    assert court["forbidden_zone_cm"] == 300
    assert tchoukball.get_court(seeded, 1)["code"] == "TB1"
    make_reduced_court(seeded)
    make_beach_court(seeded)
    assert [c["code"] for c in tchoukball.list_courts(seeded, kind="beach")] == ["TB3"]
    with pytest.raises(MoorwiseError) as exc:
        make_court(seeded)
    assert exc.value.code == "duplicate_tchoukball_code"


def test_court_validation(seeded: sqlite3.Connection) -> None:
    for kwargs, code in [
        ({"kind": "grass"}, "invalid_choice"),
        ({"court_size": "half"}, "invalid_choice"),
        ({"surface": "grass"}, "invalid_choice"),
        ({"kind": "outdoor", "ceiling_cm": 0}, "tchoukball_maple_floor_needs_indoor"),
        ({"surface": "acrylic"}, "tchoukball_hard_surface_needs_outdoor"),
        ({"surface": "artificial-grass"}, "tchoukball_hard_surface_needs_outdoor"),
        (
            {
                "kind": "beach",
                "court_size": "reduced",
                "surface": "synthetic",
                "capacity": 16,
                "length_cm": 2800,
                "width_cm": 1600,
                "ceiling_cm": 0,
            },
            "tchoukball_beach_needs_sand",
        ),
        ({"surface": "sand"}, "tchoukball_sand_needs_beach"),
        (
            {"kind": "beach", "surface": "sand", "ceiling_cm": 0},
            "tchoukball_beach_is_reduced_court",
        ),
        ({"capacity": 13}, "invalid_tchoukball_capacity"),
        ({"capacity": 29}, "invalid_tchoukball_capacity"),
        ({"capacity": True}, "invalid_tchoukball_capacity"),
        (
            {"court_size": "reduced", "capacity": 21, "length_cm": 3000, "width_cm": 1600},
            "invalid_tchoukball_capacity",
        ),
        ({"length_cm": 3799}, "invalid_tchoukball_length_cm"),
        ({"length_cm": 4201}, "invalid_tchoukball_length_cm"),
        (
            {"court_size": "reduced", "capacity": 20, "length_cm": 3500, "width_cm": 1600},
            "invalid_tchoukball_length_cm",
        ),
        ({"width_cm": 1799}, "invalid_tchoukball_width_cm"),
        ({"width_cm": 2201}, "invalid_tchoukball_width_cm"),
        (
            {"court_size": "reduced", "capacity": 20, "length_cm": 3000, "width_cm": 1900},
            "invalid_tchoukball_width_cm",
        ),
        ({"rebound_frames": 1}, "invalid_tchoukball_rebound_frames"),
        ({"rebound_frames": 3}, "invalid_tchoukball_rebound_frames"),
        ({"forbidden_zone_cm": 199}, "invalid_tchoukball_forbidden_zone_cm"),
        ({"forbidden_zone_cm": 301}, "invalid_tchoukball_forbidden_zone_cm"),
        ({"forbidden_zone_cm": 275}, "invalid_tchoukball_forbidden_zone_cm"),
        ({"ceiling_cm": 599}, "invalid_tchoukball_ceiling_cm"),
        ({"ceiling_cm": 1501}, "invalid_tchoukball_ceiling_cm"),
        (
            {"kind": "outdoor", "surface": "acrylic", "ceiling_cm": 100},
            "invalid_tchoukball_ceiling_cm",
        ),
        ({"spectator_seats": 501}, "invalid_tchoukball_spectator_seats"),
        ({"floodlit": True}, "tchoukball_indoor_not_floodlit"),
        (
            {
                "kind": "beach",
                "court_size": "reduced",
                "surface": "sand",
                "capacity": 16,
                "length_cm": 2800,
                "width_cm": 1600,
                "ceiling_cm": 0,
                "floodlit": True,
            },
            "tchoukball_beach_not_floodlit",
        ),
        ({"scoreboard": 1}, "invalid_tchoukball_scoreboard"),
        ({"landing_mats": 1}, "invalid_tchoukball_landing_mats"),
        ({"balls_available": 25}, "invalid_tchoukball_balls_available"),
        ({"bib_sets": 29}, "invalid_tchoukball_bib_sets"),
        ({"knee_pads": 29}, "invalid_tchoukball_knee_pads"),
        ({"shoe_pairs": True}, "invalid_tchoukball_shoe_pairs"),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            make_court(seeded, **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code
    # Boundaries are allowed: smallest reduced court, one
    # frame, smallest forbidden zone.
    court = make_court(
        seeded,
        kind="outdoor",
        court_size="reduced",
        surface="artificial-grass",
        capacity=10,
        length_cm=2400,
        width_cm=1400,
        ceiling_cm=0,
        rebound_frames=1,
        forbidden_zone_cm=200,
        spectator_seats=0,
        scoreboard=False,
        landing_mats=False,
        balls_available=0,
        bib_sets=10,
        knee_pads=10,
        shoe_pairs=10,
    )
    assert court["capacity"] == 10


def test_booking_gates(seeded: sqlite3.Connection) -> None:
    make_court(seeded)
    make_reduced_court(seeded)
    make_beach_court(seeded)
    five = {
        "format": "five-a-side",
        "players": 10,
        "period_minutes": 12,
        "bibs_used": 10,
        "knee_pads_used": 10,
        "shoes_used": 10,
    }
    for kwargs, code in [
        ({"players": 13}, "invalid_tchoukball_players"),
        ({"players": True}, "invalid_tchoukball_players"),
        (
            {**five, "players": 9, "bibs_used": 9, "knee_pads_used": 9, "shoes_used": 9},
            "invalid_tchoukball_players",
        ),
        (
            {
                "format": "frame-practice",
                "purpose": "practice",
                "players": 0,
                "frames_used": 1,
                "bibs_used": 0,
                "knee_pads_used": 0,
                "shoes_used": 0,
            },
            "invalid_tchoukball_players",
        ),
        ({"format": "nine-a-side"}, "invalid_choice"),
        ({"purpose": "league"}, "invalid_choice"),
        ({"division": "women"}, "invalid_choice"),
        ({"level": "pro"}, "invalid_choice"),
        ({"ball_size": "size-3"}, "invalid_choice"),
        (
            {"format": "frame-practice", "frames_used": 1},
            "tchoukball_frame_practice_not_competitive",
        ),
        (
            {"format": "frame-practice", "purpose": "tournament", "frames_used": 1},
            "tchoukball_frame_practice_not_competitive",
        ),
        ({"purpose": "coaching"}, "tchoukball_coaching_needs_coach"),
        ({"level": "advanced"}, "tchoukball_advanced_needs_coach"),
        ({"referee": ""}, "tchoukball_match_needs_referee"),
        ({"purpose": "tournament"}, "tchoukball_tournament_needs_second_referee"),
        (
            {"purpose": "tournament", "second_referee": "rae referee"},
            "tchoukball_second_referee_is_referee",
        ),
        (
            {"purpose": "tournament", "second_referee": "Sue Second", "level": "beginner"},
            "tchoukball_beginner_tournament",
        ),
        ({"coach": "x" * 121}, "invalid_tchoukball_coach"),
        ({"referee": "x" * 121}, "invalid_tchoukball_referee"),
        ({"second_referee": "x" * 121}, "invalid_tchoukball_second_referee"),
        (
            {"youngest_age": 5, "coach": "Sam Coach", "ball_size": "size-0", "period_minutes": 12},
            "tchoukball_too_young",
        ),
        ({"youngest_age": 121}, "invalid_tchoukball_youngest_age"),
        (
            {"youngest_age": 10, "ball_size": "size-1", "period_minutes": 12},
            "tchoukball_junior_needs_coach",
        ),
        ({"division": "junior"}, "tchoukball_junior_division_age"),
        ({"division": "junior", "youngest_age": 18}, "tchoukball_junior_division_age"),
        ({"division": "masters", "youngest_age": 34}, "tchoukball_masters_division_age"),
        (
            {"youngest_age": 8, "coach": "Sam Coach", "ball_size": "size-1", "period_minutes": 12},
            "tchoukball_junior_ball_size",
        ),
        (
            {"youngest_age": 10, "coach": "Sam Coach", "period_minutes": 12},
            "tchoukball_junior_ball_size",
        ),
        ({"youngest_age": 12, "ball_size": "size-1"}, "tchoukball_adult_ball_size"),
        ({"ball_size": "size-1"}, "tchoukball_adult_ball_size"),
        ({"periods": 2}, "invalid_tchoukball_periods"),
        ({"periods": 4}, "invalid_tchoukball_periods"),
        ({"period_minutes": 9}, "invalid_tchoukball_period_minutes"),
        ({"period_minutes": 16}, "invalid_tchoukball_period_minutes"),
        ({"period_minutes": 13}, "invalid_tchoukball_period_minutes"),
        ({"period_minutes": 12}, "invalid_tchoukball_period_minutes"),
        ({**five, "period_minutes": 15}, "invalid_tchoukball_period_minutes"),
        (
            {
                "format": "frame-practice",
                "purpose": "coaching",
                "coach": "Sam Coach",
                "players": 6,
                "frames_used": 1,
                "youngest_age": 10,
                "ball_size": "size-1",
                "bibs_used": 6,
                "knee_pads_used": 6,
                "shoes_used": 6,
            },
            "invalid_tchoukball_period_minutes",
        ),
        ({"extra_time_minutes": 3}, "invalid_tchoukball_extra_time_minutes"),
        ({"extra_time_minutes": 6}, "invalid_tchoukball_extra_time_minutes"),
        ({"extra_time_minutes": 5}, "tchoukball_extra_time_needs_tournament"),
        ({"frames_used": 1}, "invalid_tchoukball_frames_used"),
        ({"frames_used": 3}, "invalid_tchoukball_frames_used"),
        ({"max_passes": 0}, "invalid_tchoukball_max_passes"),
        ({"max_passes": 4}, "invalid_tchoukball_max_passes"),
        ({"max_passes": 2}, "tchoukball_competitive_pass_limit"),
        ({"wind_knots": 61}, "invalid_tchoukball_wind_knots"),
        ({"balls_used": 0}, "invalid_tchoukball_balls_used"),
        ({"balls_used": 13}, "invalid_tchoukball_balls_used"),
        ({"balls_used": 1}, "tchoukball_match_needs_balls"),
        ({"bibs_used": 15}, "invalid_tchoukball_bibs_used"),
        ({"knee_pads_used": 15}, "invalid_tchoukball_knee_pads_used"),
        ({"shoes_used": 15}, "invalid_tchoukball_shoes_used"),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            book(seeded, "2027-03-01T17:00", "2027-03-01T19:00", **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code
    assert tchoukball.list_bookings(seeded) == []
    # A competitive window holds its periods plus breaks:
    # 3x15 needs 65 minutes for a match, 80 for a tournament
    # with extra time.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:04")
    assert exc.value.code == "tchoukball_window_too_short"
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T17:00",
            "2027-03-01T18:19",
            purpose="tournament",
            second_referee="Sue Second",
            extra_time_minutes=5,
        )
    assert exc.value.code == "tchoukball_window_too_short"
    # Seven-a-side needs the full court, five-a-side the
    # reduced court, and five-a-side both frames.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T19:00", court_id=2)
    assert exc.value.code == "tchoukball_format_needs_full_court"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T19:00", **five)  # type: ignore[arg-type]
    assert exc.value.code == "tchoukball_format_needs_reduced_court"
    make_court(
        seeded,
        code="TB4",
        kind="outdoor",
        court_size="reduced",
        surface="acrylic",
        capacity=20,
        length_cm=3000,
        width_cm=1600,
        ceiling_cm=0,
        rebound_frames=1,
        forbidden_zone_cm=250,
        bib_sets=12,
        knee_pads=12,
        shoe_pairs=12,
    )
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T19:00", court_id=4, **five)  # type: ignore[arg-type]
    assert exc.value.code == "tchoukball_frames_beyond_court"
    # Juniors shoot over the reduced zones; a competitive
    # senior game over the senior zone.
    junior = {
        **five,
        "division": "junior",
        "coach": "Sam Coach",
        "ball_size": "size-1",
    }
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T17:00",
            "2027-03-01T19:00",
            court_id=2,
            youngest_age=8,
            **{**junior, "ball_size": "size-0"},
        )  # type: ignore[arg-type]
    assert exc.value.code == "tchoukball_junior_needs_smallest_zone"
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T17:00",
            "2027-03-01T19:00",
            court_id=3,
            youngest_age=10,
            **{**junior, "shoes_used": 0},
        )  # type: ignore[arg-type]
    assert exc.value.code == "tchoukball_junior_needs_reduced_zone"
    make_court(seeded, code="TB5", forbidden_zone_cm=250)
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T19:00", court_id=5)
    assert exc.value.code == "tchoukball_match_needs_senior_zone"
    # A competitive game needs a scoreboard and landing mats.
    make_court(seeded, code="TB6", scoreboard=False)
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T19:00", court_id=6)
    assert exc.value.code == "tchoukball_match_needs_scoreboard"
    make_court(seeded, code="TB7", landing_mats=False)
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T19:00", court_id=7)
    assert exc.value.code == "tchoukball_match_needs_landing_mats"
    # Beach tchoukball is barefoot; no wind indoors; past
    # the limit outdoors play stops; an unlit court closes
    # at 19:00.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T19:00", court_id=3, **five)  # type: ignore[arg-type]
    assert exc.value.code == "tchoukball_beach_barefoot"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T19:00", wind_knots=10)
    assert exc.value.code == "tchoukball_indoor_wind"
    practice = {
        "court_id": 2,
        "format": "frame-practice",
        "purpose": "practice",
        "players": 6,
        "period_minutes": 12,
        "frames_used": 1,
        "max_passes": 2,
        "balls_used": 1,
        "bibs_used": 6,
        "knee_pads_used": 6,
        "shoes_used": 6,
    }
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:00", wind_knots=21, **practice)  # type: ignore[arg-type]
    assert exc.value.code == "tchoukball_wind_too_strong"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T18:00", "2027-03-01T19:30", **practice)  # type: ignore[arg-type]
    assert exc.value.code == "tchoukball_court_not_floodlit"
    assert tchoukball.list_bookings(seeded) == []
    # Inventory gates: balls, bibs, knee pads, shoes.
    make_court(seeded, code="TB8", balls_available=2, bib_sets=2, knee_pads=2, shoe_pairs=2)
    for kwargs, code in [
        ({"balls_used": 12}, "tchoukball_balls_exceed_court"),
        ({"bibs_used": 14}, "tchoukball_bibs_exceed_court"),
        ({"bibs_used": 2, "knee_pads_used": 10}, "tchoukball_knee_pads_exceed_court"),
        ({"bibs_used": 2, "knee_pads_used": 2, "shoes_used": 10}, "tchoukball_shoes_exceed_court"),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            book(seeded, "2027-03-01T17:00", "2027-03-01T19:00", court_id=8, **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code
    # Exactly the tournament window with extra time, two
    # referees named.
    booking = book(
        seeded,
        "2027-03-01T17:00",
        "2027-03-01T18:20",
        purpose="tournament",
        second_referee="Sue Second",
        extra_time_minutes=5,
    )
    assert booking["guests"] == 14
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T18:00", "2027-03-01T20:00")
    assert exc.value.code == "tchoukball_court_occupied"
    # Adjacent window does not clash; a junior five-a-side
    # match over the 250 cm zone; under-nines at the 200 cm
    # zone; beach five-a-side barefoot at exactly the wind
    # limit, ending at close; masters from thirty-five.
    book(seeded, "2027-03-01T18:20", "2027-03-01T20:00")
    book(seeded, "2027-03-01T17:00", "2027-03-01T18:00", court_id=2, youngest_age=10, **junior)  # type: ignore[arg-type]
    make_court(
        seeded,
        code="TB9",
        kind="outdoor",
        court_size="reduced",
        surface="acrylic",
        capacity=20,
        length_cm=3000,
        width_cm=1600,
        ceiling_cm=0,
        rebound_frames=1,
        forbidden_zone_cm=200,
        bib_sets=12,
        knee_pads=12,
        shoe_pairs=12,
    )
    book(
        seeded,
        "2027-03-01T17:00",
        "2027-03-01T18:00",
        court_id=9,
        format="frame-practice",
        purpose="coaching",
        coach="Sam Coach",
        division="junior",
        players=6,
        youngest_age=8,
        ball_size="size-0",
        period_minutes=10,
        frames_used=1,
        max_passes=1,
        balls_used=1,
        bibs_used=6,
        knee_pads_used=6,
        shoes_used=6,
    )
    book(
        seeded,
        "2027-03-01T18:00",
        "2027-03-01T19:00",
        court_id=3,
        wind_knots=20,
        **{**five, "shoes_used": 0},
    )  # type: ignore[arg-type]
    book(seeded, "2027-03-02T17:00", "2027-03-02T19:00", division="masters", youngest_age=35)
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-03T17:00", "2027-03-03T21:01")
    assert exc.value.code == "tchoukball_booking_too_long"
    # Exactly four hours is allowed.
    book(seeded, "2027-03-03T17:00", "2027-03-03T21:00")


def test_invoice_deposit_and_report(seeded: sqlite3.Connection) -> None:
    make_court(seeded)
    booking = book(seeded, "2027-03-01T17:00", "2027-03-01T18:30")
    assert booking["ball_cents"] == 250
    assert booking["bib_cents"] == 150
    assert booking["knee_pad_cents"] == 200
    assert booking["shoe_cents"] == 300
    tchoukball.transition_booking(seeded, ACTOR, 1, "completed")
    invoice = tchoukball.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    # 1.5h bills 2 started hours at 4000, 2 balls at 250,
    # 14 bibs at 150, 10 knee pads at 200, 10 shoes at 300.
    assert invoice["total_cents"] == 8000 + 500 + 2100 + 2000 + 3000
    with pytest.raises(MoorwiseError) as exc:
        tchoukball.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    assert exc.value.code == "tchoukball_booking_already_invoiced"
    tchoukball.settle_deposit(seeded, ACTOR, 1, "forfeited")
    report = tchoukball.tchoukball_report(seeded)
    assert report["courts"] == 1
    assert report["courts_by_kind"] == {"indoor": 1, "outdoor": 0, "beach": 0}
    assert report["courts_by_court_size"] == {"full": 1, "reduced": 0}
    assert report["courts_by_surface"] == {
        "maple": 1,
        "synthetic": 0,
        "artificial-grass": 0,
        "acrylic": 0,
        "sand": 0,
    }
    assert report["floodlit_courts"] == 0
    assert report["scoreboard_courts"] == 1
    assert report["landing_mats_courts"] == 1
    assert report["rebound_frames"] == 2
    assert report["spectator_seats"] == 500
    assert report["balls_available"] == 24
    assert report["bib_sets"] == 28
    assert report["knee_pads"] == 28
    assert report["shoe_pairs"] == 28
    assert report["players"] == 14
    assert report["balls_used"] == 2
    assert report["bibs_used"] == 14
    assert report["knee_pads_used"] == 10
    assert report["shoes_used"] == 10
    assert report["bookings_by_format"] == {
        "seven-a-side": 1,
        "five-a-side": 0,
        "frame-practice": 0,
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
    assert report["bookings_by_ball_size"] == {"size-0": 0, "size-1": 0, "size-2": 1}
    assert report["deposits_forfeited_cents"] == 6000


def test_cancelled_deposit_rules(seeded: sqlite3.Connection) -> None:
    make_court(seeded)
    book(seeded, "2027-03-01T17:00", "2027-03-01T19:00")
    tchoukball.transition_booking(seeded, ACTOR, 1, "cancelled")
    with pytest.raises(MoorwiseError) as exc:
        tchoukball.settle_deposit(seeded, ACTOR, 1, "forfeited")
    assert exc.value.code == "tchoukball_deposit_forfeit_needs_completed"
    tchoukball.settle_deposit(seeded, ACTOR, 1, "returned")
    with pytest.raises(MoorwiseError) as exc:
        tchoukball.settle_deposit(seeded, ACTOR, 1, "returned")
    assert exc.value.code == "tchoukball_deposit_already_settled"
    # The cancelled window is free again; frame practice
    # with no hire beyond one ball invoices hour plus ball.
    booking = tchoukball.book_court(
        seeded,
        ACTOR,
        court_id=1,
        customer_id=1,
        starts_at="2027-03-01T17:00",
        ends_at="2027-03-01T18:00",
        players=2,
        format="frame-practice",
        purpose="practice",
        period_minutes=12,
        frames_used=1,
        max_passes=2,
        balls_used=1,
    )
    assert booking["id"] == 2
    tchoukball.transition_booking(seeded, ACTOR, 2, "completed")
    invoice = tchoukball.invoice_booking(seeded, ACTOR, booking_id=2, due_date="2027-03-15")
    assert invoice["total_cents"] == 4000 + 250


def test_court_status_guard(seeded: sqlite3.Connection) -> None:
    make_court(seeded)
    book(seeded, "2999-03-01T17:00", "2999-03-01T19:00")
    with pytest.raises(MoorwiseError) as exc:
        tchoukball.set_court_status(seeded, ACTOR, 1, "maintenance")
    assert exc.value.code == "tchoukball_court_has_future_bookings"
    tchoukball.transition_booking(seeded, ACTOR, 1, "cancelled")
    assert tchoukball.set_court_status(seeded, ACTOR, 1, "maintenance")["status"] == "maintenance"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2999-03-02T17:00", "2999-03-02T19:00")
    assert exc.value.code == "tchoukball_court_not_available"
