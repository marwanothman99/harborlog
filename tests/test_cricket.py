import sqlite3

import pytest

from harborlog import cricket
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def make_ground(
    conn: sqlite3.Connection,
    code: str = "CK1",
    kind: str = "oval",
    capacity: int = 40,
    boundary_m: int = 70,
    pitch_length_cm: int = 2012,
    surface: str = "grass",
    ceiling_cm: int = 0,
    spectator_seats: int = 1000,
    changing_rooms: int = 4,
    floodlit: bool = True,
    scoreboard: bool = True,
    pitch_covers: bool = True,
    sightscreens: int = 2,
    nets: int = 2,
    bat_sets: int = 24,
    pad_sets: int = 24,
    glove_pairs: int = 24,
    helmet_sets: int = 24,
    stump_sets: int = 4,
    balls_available: int = 36,
) -> dict[str, object]:
    return cricket.create_ground(
        conn,
        ACTOR,
        code=code,
        name="Harbour cricket ground",
        kind=kind,
        capacity=capacity,
        boundary_m=boundary_m,
        pitch_length_cm=pitch_length_cm,
        surface=surface,
        ceiling_cm=ceiling_cm,
        spectator_seats=spectator_seats,
        changing_rooms=changing_rooms,
        floodlit=floodlit,
        scoreboard=scoreboard,
        pitch_covers=pitch_covers,
        sightscreens=sightscreens,
        nets=nets,
        bat_sets=bat_sets,
        pad_sets=pad_sets,
        glove_pairs=glove_pairs,
        helmet_sets=helmet_sets,
        stump_sets=stump_sets,
        balls_available=balls_available,
        hourly_cents=4000,
        deposit_cents=8000,
        bat_cents=500,
        pad_cents=400,
        glove_cents=300,
        helmet_cents=350,
        stump_cents=600,
        ball_cents=250,
    )


def make_indoor(conn: sqlite3.Connection, code: str = "CK3") -> dict[str, object]:
    return make_ground(
        conn,
        code=code,
        kind="indoor",
        capacity=24,
        boundary_m=30,
        pitch_length_cm=1200,
        surface="synthetic",
        ceiling_cm=900,
        spectator_seats=100,
        floodlit=False,
        pitch_covers=False,
        sightscreens=0,
        nets=4,
    )


def book(
    conn: sqlite3.Connection,
    starts: str,
    ends: str,
    players: int = 22,
    ground_id: int = 1,
    format: str = "eleven-a-side",
    purpose: str = "match",
    division: str = "mixed",
    level: str = "all-levels",
    coach: str = "",
    umpire: str = "Uma Umpire",
    second_umpire: str = "",
    scorer: str = "",
    overs: int = 20,
    innings: int = 2,
    youngest_age: int = 0,
    ball_type: str = "leather",
    wind_knots: int = 0,
    nets_used: int = 0,
    bats_used: int = 4,
    pads_used: int = 4,
    gloves_used: int = 4,
    helmets_used: int = 4,
    stumps_used: int = 2,
    balls_used: int = 4,
) -> dict[str, object]:
    return cricket.book_ground(
        conn,
        ACTOR,
        ground_id=ground_id,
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
        scorer=scorer,
        overs=overs,
        innings=innings,
        youngest_age=youngest_age,
        ball_type=ball_type,
        wind_knots=wind_knots,
        nets_used=nets_used,
        bats_used=bats_used,
        pads_used=pads_used,
        gloves_used=gloves_used,
        helmets_used=helmets_used,
        stumps_used=stumps_used,
        balls_used=balls_used,
    )


def test_ground_crud_and_duplicate_code(seeded: sqlite3.Connection) -> None:
    ground = make_ground(seeded)
    assert ground["kind"] == "oval"
    assert ground["boundary_m"] == 70
    assert ground["pitch_length_cm"] == 2012
    assert cricket.get_ground(seeded, 1)["code"] == "CK1"
    make_ground(
        seeded,
        code="CK2",
        kind="junior",
        capacity=28,
        boundary_m=45,
        pitch_length_cm=1600,
        surface="artificial",
    )
    make_indoor(seeded)
    assert [row["code"] for row in cricket.list_grounds(seeded, kind="indoor")] == ["CK3"]
    assert len(cricket.list_grounds(seeded)) == 3
    with pytest.raises(MoorwiseError) as exc:
        make_ground(seeded)
    assert exc.value.code == "duplicate_cricket_code"


def test_ground_validation(seeded: sqlite3.Connection) -> None:
    indoor = {
        "kind": "indoor",
        "capacity": 24,
        "boundary_m": 30,
        "pitch_length_cm": 1200,
        "surface": "synthetic",
        "ceiling_cm": 900,
        "spectator_seats": 100,
        "floodlit": False,
        "pitch_covers": False,
        "sightscreens": 0,
        "nets": 4,
    }
    cases: list[tuple[dict[str, object], str]] = [
        ({"kind": "stadium"}, "invalid_choice"),
        ({"surface": "clay"}, "invalid_choice"),
        ({"capacity": 21}, "invalid_cricket_capacity"),
        ({"capacity": 41}, "invalid_cricket_capacity"),
        ({"boundary_m": 54}, "invalid_cricket_boundary_m"),
        ({"boundary_m": 91}, "invalid_cricket_boundary_m"),
        ({"pitch_length_cm": 1899}, "invalid_cricket_pitch_length_cm"),
        ({"pitch_length_cm": 2101}, "invalid_cricket_pitch_length_cm"),
        ({**indoor, "surface": "grass"}, "cricket_indoor_surface"),
        ({"surface": "synthetic"}, "cricket_outdoor_surface"),
        ({**indoor, "ceiling_cm": 599}, "invalid_cricket_ceiling_cm"),
        ({"ceiling_cm": 900}, "invalid_cricket_ceiling_cm"),
        ({"spectator_seats": 2001}, "invalid_cricket_spectator_seats"),
        ({**indoor, "spectator_seats": 501}, "cricket_indoor_seats"),
        ({"changing_rooms": 9}, "invalid_cricket_changing_rooms"),
        ({**indoor, "floodlit": True}, "cricket_indoor_not_floodlit"),
        ({"scoreboard": 1}, "invalid_cricket_scoreboard"),
        ({**indoor, "pitch_covers": True}, "cricket_indoor_pitch_covers"),
        ({"sightscreens": 3}, "invalid_cricket_sightscreens"),
        ({**indoor, "sightscreens": 1}, "cricket_indoor_sightscreens"),
        ({"nets": 7}, "invalid_cricket_nets"),
        ({**indoor, "nets": 0}, "cricket_indoor_needs_nets"),
        ({"bat_sets": 41}, "invalid_cricket_bat_sets"),
        ({"pad_sets": 41}, "invalid_cricket_pad_sets"),
        ({"stump_sets": 5}, "invalid_cricket_stump_sets"),
        ({"balls_available": 37}, "invalid_cricket_balls_available"),
    ]
    for index, (kwargs, code) in enumerate(cases):
        with pytest.raises(MoorwiseError) as exc:
            make_ground(seeded, code=f"CKX{index}", **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code, kwargs
    assert cricket.list_grounds(seeded) == []
    # Boundary values at each kind's edges are accepted.
    make_ground(
        seeded,
        code="CKMIN",
        capacity=22,
        boundary_m=55,
        pitch_length_cm=1900,
        bat_sets=22,
        pad_sets=22,
        glove_pairs=22,
        helmet_sets=22,
    )
    make_ground(
        seeded,
        code="CKJ",
        kind="junior",
        capacity=12,
        boundary_m=35,
        pitch_length_cm=1400,
        bat_sets=12,
        pad_sets=12,
        glove_pairs=12,
        helmet_sets=12,
    )
    make_ground(
        seeded,
        code="CKI",
        kind="indoor",
        capacity=6,
        boundary_m=10,
        pitch_length_cm=1000,
        surface="synthetic",
        ceiling_cm=600,
        spectator_seats=500,
        floodlit=False,
        pitch_covers=False,
        sightscreens=0,
        nets=1,
        bat_sets=6,
        pad_sets=6,
        glove_pairs=6,
        helmet_sets=6,
    )


def test_booking_gates(seeded: sqlite3.Connection) -> None:
    make_ground(seeded)
    cases: list[tuple[dict[str, object], str]] = [
        (
            {
                "format": "nets-practice",
                "players": 4,
                "overs": 10,
                "innings": 1,
                "nets_used": 1,
                "stumps_used": 1,
            },
            "cricket_nets_not_competitive",
        ),
        ({"purpose": "coaching"}, "cricket_coaching_needs_coach"),
        ({"level": "advanced"}, "cricket_advanced_needs_instructor"),
        ({"umpire": ""}, "cricket_match_needs_umpire"),
        (
            {"purpose": "tournament", "second_umpire": "", "scorer": "Sue Score"},
            "cricket_tournament_needs_second_umpire",
        ),
        (
            {"purpose": "tournament", "second_umpire": "Sid Second", "scorer": ""},
            "cricket_tournament_needs_scorer",
        ),
        (
            {"purpose": "tournament", "second_umpire": "uma umpire", "scorer": "Sue Score"},
            "cricket_second_umpire_is_umpire",
        ),
        (
            {"purpose": "tournament", "second_umpire": "Sid Second", "scorer": "Uma Umpire"},
            "cricket_scorer_is_umpire",
        ),
        (
            {"purpose": "tournament", "second_umpire": "Sid Second", "scorer": "sid second"},
            "cricket_scorer_is_second_umpire",
        ),
        (
            {
                "purpose": "tournament",
                "second_umpire": "Sid Second",
                "scorer": "Sue Score",
                "level": "beginner",
                "ball_type": "synthetic",
            },
            "cricket_beginner_tournament",
        ),
        ({"overs": 30}, "invalid_cricket_overs"),
        ({"overs": 10}, "cricket_format_overs"),
        ({"innings": 1}, "cricket_competitive_innings"),
        (
            {
                "format": "nets-practice",
                "purpose": "practice",
                "players": 4,
                "overs": 10,
                "innings": 2,
                "nets_used": 1,
                "stumps_used": 1,
            },
            "cricket_nets_innings",
        ),
        ({"players": 21}, "invalid_cricket_players"),
        ({"youngest_age": 5}, "cricket_too_young"),
        ({"youngest_age": 10, "ball_type": "synthetic"}, "cricket_junior_needs_coach"),
        ({"division": "junior", "youngest_age": 18}, "cricket_junior_division_age"),
        ({"youngest_age": 8, "coach": "Sam Coach"}, "cricket_young_ball_type"),
        ({"youngest_age": 12, "ball_type": "leather"}, "cricket_junior_ball_type"),
        ({"youngest_age": 16, "ball_type": "synthetic"}, "cricket_adult_ball_type"),
        ({"level": "beginner"}, "cricket_beginner_leather_ball"),
        ({"wind_knots": 61}, "invalid_cricket_wind_knots"),
        ({"nets_used": 7}, "invalid_cricket_nets_used"),
        (
            {
                "format": "nets-practice",
                "purpose": "practice",
                "players": 4,
                "overs": 10,
                "innings": 1,
                "stumps_used": 1,
            },
            "cricket_nets_practice_needs_net",
        ),
        ({"nets_used": 1}, "cricket_competitive_nets"),
        ({"stumps_used": 3}, "invalid_cricket_stumps_used"),
        ({"stumps_used": 1}, "cricket_match_needs_stumps"),
        (
            {
                "format": "nets-practice",
                "purpose": "practice",
                "players": 4,
                "overs": 10,
                "innings": 1,
                "nets_used": 1,
            },
            "cricket_nets_stumps",
        ),
        ({"balls_used": 0}, "invalid_cricket_balls_used"),
        ({"balls_used": 1}, "cricket_match_needs_balls"),
        (
            {
                "purpose": "tournament",
                "second_umpire": "Sid Second",
                "scorer": "Sue Score",
                "balls_used": 3,
            },
            "cricket_tournament_needs_balls",
        ),
        ({"helmets_used": 1}, "cricket_leather_needs_helmets"),
        ({"bats_used": 1}, "cricket_match_needs_bats"),
        ({"pads_used": 1}, "cricket_match_needs_pads"),
        ({"bats_used": 23}, "invalid_cricket_bats_used"),
        ({"coach": "x" * 121}, "invalid_cricket_coach"),
    ]
    for kwargs, code in cases:
        with pytest.raises(MoorwiseError) as exc:
            book(seeded, "2027-03-01T10:00", "2027-03-01T13:30", **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code, kwargs
    assert cricket.list_bookings(seeded) == []
    # A window too short for twenty overs a side plus breaks.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T10:00", "2027-03-01T12:59")
    assert exc.value.code == "cricket_window_too_short"


def test_ground_booking_gates(seeded: sqlite3.Connection) -> None:
    make_ground(seeded)
    make_ground(
        seeded,
        code="CK2",
        kind="junior",
        capacity=28,
        boundary_m=45,
        pitch_length_cm=1600,
        sightscreens=1,
    )
    make_indoor(seeded)
    make_ground(seeded, code="CK4", sightscreens=2, scoreboard=False)
    make_ground(seeded, code="CK5", floodlit=False)
    make_ground(
        seeded,
        code="CK6",
        bat_sets=2,
        pad_sets=2,
        glove_pairs=2,
        helmet_sets=2,
        stump_sets=1,
        balls_available=3,
        nets=0,
    )
    cases: list[tuple[dict[str, object], str]] = [
        ({"ground_id": 2}, "cricket_format_ground_mismatch"),
        (
            {"ground_id": 2, "format": "eight-a-side", "players": 16, "overs": 10},
            "cricket_match_needs_sightscreens",
        ),
        (
            {"ground_id": 3, "format": "six-a-side", "players": 12, "overs": 10},
            "cricket_indoor_leather_ball",
        ),
        (
            {
                "ground_id": 4,
                "purpose": "tournament",
                "second_umpire": "Sid Second",
                "scorer": "Sue Score",
            },
            "cricket_tournament_needs_scoreboard",
        ),
        ({"wind_knots": 31}, "cricket_wind_too_strong"),
        (
            {
                "ground_id": 3,
                "format": "six-a-side",
                "players": 12,
                "overs": 10,
                "ball_type": "synthetic",
                "wind_knots": 5,
            },
            "cricket_indoor_wind",
        ),
        ({"ground_id": 6, "bats_used": 4}, "cricket_bats_exceed_ground"),
        ({"ground_id": 6, "bats_used": 2, "pads_used": 4}, "cricket_pads_exceed_ground"),
        (
            {"ground_id": 6, "bats_used": 2, "pads_used": 2, "gloves_used": 4},
            "cricket_gloves_exceed_ground",
        ),
        (
            {"ground_id": 6, "bats_used": 2, "pads_used": 2, "gloves_used": 2, "helmets_used": 4},
            "cricket_helmets_exceed_ground",
        ),
        (
            {"ground_id": 6, "bats_used": 2, "pads_used": 2, "gloves_used": 2, "helmets_used": 2},
            "cricket_stumps_exceed_ground",
        ),
        (
            {
                "ground_id": 6,
                "bats_used": 2,
                "pads_used": 2,
                "gloves_used": 2,
                "helmets_used": 2,
                "stumps_used": 2,
                "balls_used": 4,
            },
            "cricket_stumps_exceed_ground",
        ),
    ]
    for kwargs, code in cases:
        with pytest.raises(MoorwiseError) as exc:
            book(seeded, "2027-03-01T10:00", "2027-03-01T13:30", **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code, kwargs
    # Balls beyond inventory, asked on a ground with stumps.
    make_ground(seeded, code="CK7", balls_available=3)
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T10:00", "2027-03-01T13:30", ground_id=7)
    assert exc.value.code == "cricket_balls_exceed_ground"
    # Nets beyond inventory in nets practice.
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T10:00",
            "2027-03-01T11:00",
            ground_id=6,
            format="nets-practice",
            purpose="practice",
            players=4,
            overs=10,
            innings=1,
            nets_used=1,
            stumps_used=1,
            balls_used=2,
            bats_used=2,
            pads_used=2,
            gloves_used=2,
            helmets_used=2,
        )
    assert exc.value.code == "cricket_nets_exceed_ground"
    # An unlit ground closes at 19:00; exactly 19:00 is allowed,
    # and exactly the wind limit still plays.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T16:00", "2027-03-01T19:01", ground_id=5)
    assert exc.value.code == "cricket_ground_not_floodlit"
    booking = book(seeded, "2027-03-01T16:00", "2027-03-01T19:00", ground_id=5, wind_knots=30)
    assert booking["wind_knots"] == 30
    # Indoor six-a-side on the synthetic ball, junior coaching
    # on the junior ground with the synthetic ball.
    indoor = book(
        seeded,
        "2027-03-01T10:00",
        "2027-03-01T12:00",
        ground_id=3,
        format="six-a-side",
        players=12,
        overs=10,
        ball_type="synthetic",
    )
    assert indoor["format"] == "six-a-side"
    junior = book(
        seeded,
        "2027-03-01T10:00",
        "2027-03-01T11:30",
        ground_id=2,
        format="eight-a-side",
        purpose="coaching",
        division="junior",
        players=16,
        overs=10,
        innings=1,
        coach="Sam Coach",
        youngest_age=12,
        ball_type="synthetic",
        stumps_used=1,
        balls_used=2,
    )
    assert junior["division"] == "junior"


def test_overlap_adjacency_and_max_window(seeded: sqlite3.Connection) -> None:
    make_ground(seeded)
    book(seeded, "2027-03-01T10:00", "2027-03-01T13:00")
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T12:00", "2027-03-01T15:00")
    assert exc.value.code == "cricket_ground_occupied"
    # Adjacent window does not clash.
    book(seeded, "2027-03-01T13:00", "2027-03-01T16:00")
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-02T09:00", "2027-03-02T17:01", overs=50)
    assert exc.value.code == "cricket_booking_too_long"
    # Exactly eight hours holds a fifty-over match.
    booking = book(seeded, "2027-03-02T09:00", "2027-03-02T17:00", overs=50)
    assert booking["overs"] == 50


def test_invoice_deposit_and_report(seeded: sqlite3.Connection) -> None:
    make_ground(seeded)
    booking = book(
        seeded,
        "2027-03-01T10:00",
        "2027-03-01T13:30",
        purpose="tournament",
        second_umpire="Sid Second",
        scorer="Sue Score",
    )
    assert booking["bat_cents"] == 500
    assert booking["pad_cents"] == 400
    assert booking["stump_cents"] == 600
    cricket.transition_booking(seeded, ACTOR, 1, "completed")
    invoice = cricket.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    # 3.5h bills 4 started hours at 4000, 4 bats at 500, 4 pads
    # at 400, 4 gloves at 300, 4 helmets at 350, 2 stump sets
    # at 600, 4 balls at 250.
    assert invoice["total_cents"] == 16000 + 2000 + 1600 + 1200 + 1400 + 1200 + 1000
    with pytest.raises(MoorwiseError) as exc:
        cricket.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    assert exc.value.code == "cricket_booking_already_invoiced"
    cricket.settle_deposit(seeded, ACTOR, 1, "forfeited")
    report = cricket.cricket_report(seeded)
    assert report["grounds"] == 1
    assert report["grounds_by_kind"] == {"oval": 1, "junior": 0, "indoor": 0}
    assert report["grounds_by_surface"] == {
        "grass": 1,
        "hybrid": 0,
        "artificial": 0,
        "synthetic": 0,
    }
    assert report["floodlit_grounds"] == 1
    assert report["scoreboard_grounds"] == 1
    assert report["covered_grounds"] == 1
    assert report["spectator_seats"] == 1000
    assert report["sightscreens"] == 2
    assert report["nets"] == 2
    assert report["bat_sets"] == 24
    assert report["pad_sets"] == 24
    assert report["stump_sets"] == 4
    assert report["balls_available"] == 36
    assert report["players"] == 22
    assert report["bats_used"] == 4
    assert report["pads_used"] == 4
    assert report["stumps_used"] == 2
    assert report["balls_used"] == 4
    assert report["bookings_by_format"] == {
        "eleven-a-side": 1,
        "eight-a-side": 0,
        "six-a-side": 0,
        "nets-practice": 0,
    }
    assert report["bookings_by_purpose"] == {
        "match": 0,
        "practice": 0,
        "coaching": 0,
        "tournament": 1,
    }
    assert report["bookings_by_ball_type"] == {"leather": 1, "synthetic": 0, "tennis": 0}
    assert report["deposits_forfeited_cents"] == 8000


def test_cancelled_deposit_rules(seeded: sqlite3.Connection) -> None:
    make_ground(seeded)
    book(seeded, "2027-03-01T10:00", "2027-03-01T13:00")
    cricket.transition_booking(seeded, ACTOR, 1, "cancelled")
    with pytest.raises(MoorwiseError) as exc:
        cricket.settle_deposit(seeded, ACTOR, 1, "forfeited")
    assert exc.value.code == "cricket_deposit_forfeit_needs_completed"
    cricket.settle_deposit(seeded, ACTOR, 1, "returned")
    with pytest.raises(MoorwiseError) as exc:
        cricket.settle_deposit(seeded, ACTOR, 1, "returned")
    assert exc.value.code == "cricket_deposit_already_settled"
    # The cancelled window is free again; nets practice with no
    # hire beyond one ball invoices hour plus ball.
    booking = cricket.book_ground(
        seeded,
        ACTOR,
        ground_id=1,
        customer_id=1,
        starts_at="2027-03-01T10:00",
        ends_at="2027-03-01T11:00",
        players=4,
        format="nets-practice",
        purpose="practice",
        division="women",
        overs=10,
        innings=1,
        ball_type="synthetic",
        nets_used=1,
        balls_used=1,
    )
    assert booking["id"] == 2
    cricket.transition_booking(seeded, ACTOR, 2, "completed")
    invoice = cricket.invoice_booking(seeded, ACTOR, booking_id=2, due_date="2027-03-15")
    assert invoice["total_cents"] == 4000 + 250


def test_ground_status_guard(seeded: sqlite3.Connection) -> None:
    make_ground(seeded)
    book(seeded, "2999-03-01T10:00", "2999-03-01T13:00")
    with pytest.raises(MoorwiseError) as exc:
        cricket.set_ground_status(seeded, ACTOR, 1, "maintenance")
    assert exc.value.code == "cricket_ground_has_future_bookings"
    cricket.transition_booking(seeded, ACTOR, 1, "cancelled")
    assert cricket.set_ground_status(seeded, ACTOR, 1, "maintenance")["status"] == "maintenance"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2999-03-02T10:00", "2999-03-02T13:00")
    assert exc.value.code == "cricket_ground_not_available"
