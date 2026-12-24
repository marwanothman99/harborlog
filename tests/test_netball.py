import sqlite3

import pytest

from harborlog import netball
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def make_court(
    conn: sqlite3.Connection,
    code: str = "NB1",
    kind: str = "indoor",
    court_size: str = "full",
    surface: str = "maple",
    capacity: int = 28,
    length_cm: int = 3050,
    width_cm: int = 1525,
    ceiling_cm: int = 900,
    goal_posts: int = 2,
    ring_height_cm: int = 305,
    spectator_seats: int = 500,
    floodlit: bool = False,
    scoreboard: bool = True,
    post_padding: bool = True,
    balls_available: int = 24,
    bib_sets: int = 28,
    shoe_pairs: int = 28,
) -> dict[str, object]:
    return netball.create_court(
        conn,
        ACTOR,
        code=code,
        name="Harbour netball court",
        kind=kind,
        court_size=court_size,
        surface=surface,
        capacity=capacity,
        length_cm=length_cm,
        width_cm=width_cm,
        ceiling_cm=ceiling_cm,
        goal_posts=goal_posts,
        ring_height_cm=ring_height_cm,
        spectator_seats=spectator_seats,
        floodlit=floodlit,
        scoreboard=scoreboard,
        post_padding=post_padding,
        balls_available=balls_available,
        bib_sets=bib_sets,
        shoe_pairs=shoe_pairs,
        hourly_cents=3500,
        deposit_cents=5000,
        ball_cents=200,
        bib_cents=150,
        shoe_cents=300,
    )


def make_half_court(conn: sqlite3.Connection, code: str = "NB2") -> dict[str, object]:
    return make_court(
        conn,
        code=code,
        kind="outdoor",
        court_size="half",
        surface="acrylic",
        capacity=20,
        length_cm=1525,
        ceiling_cm=0,
        goal_posts=1,
        ring_height_cm=260,
        spectator_seats=0,
        scoreboard=False,
        post_padding=False,
        balls_available=12,
        bib_sets=12,
        shoe_pairs=12,
    )


def book(
    conn: sqlite3.Connection,
    starts: str,
    ends: str,
    players: int = 14,
    court_id: int = 1,
    format: str = "seven-a-side",
    purpose: str = "match",
    division: str = "women",
    level: str = "all-levels",
    coach: str = "",
    umpire: str = "Uma Umpire",
    second_umpire: str = "",
    youngest_age: int = 0,
    ball_size: str = "size-5",
    quarters: int = 4,
    quarter_minutes: int = 15,
    extra_time_minutes: int = 0,
    goals_used: int = 2,
    wind_knots: int = 0,
    balls_used: int = 2,
    bibs_used: int = 14,
    shoes_used: int = 10,
) -> dict[str, object]:
    return netball.book_court(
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
        umpire=umpire,
        second_umpire=second_umpire,
        youngest_age=youngest_age,
        ball_size=ball_size,
        quarters=quarters,
        quarter_minutes=quarter_minutes,
        extra_time_minutes=extra_time_minutes,
        goals_used=goals_used,
        wind_knots=wind_knots,
        balls_used=balls_used,
        bibs_used=bibs_used,
        shoes_used=shoes_used,
    )


def test_court_crud_and_duplicate_code(seeded: sqlite3.Connection) -> None:
    court = make_court(seeded)
    assert court["kind"] == "indoor"
    assert court["ring_height_cm"] == 305
    assert netball.get_court(seeded, 1)["code"] == "NB1"
    make_half_court(seeded)
    assert [c["code"] for c in netball.list_courts(seeded, kind="outdoor")] == ["NB2"]
    with pytest.raises(MoorwiseError) as exc:
        make_court(seeded)
    assert exc.value.code == "duplicate_netball_code"


def test_court_validation(seeded: sqlite3.Connection) -> None:
    for kwargs, code in [
        ({"kind": "beach"}, "invalid_choice"),
        ({"court_size": "third"}, "invalid_choice"),
        ({"surface": "grass"}, "invalid_choice"),
        ({"kind": "outdoor", "ceiling_cm": 0}, "netball_maple_floor_needs_indoor"),
        ({"surface": "acrylic"}, "netball_hard_surface_needs_outdoor"),
        ({"surface": "asphalt"}, "netball_hard_surface_needs_outdoor"),
        ({"capacity": 13}, "invalid_netball_capacity"),
        ({"capacity": 29}, "invalid_netball_capacity"),
        ({"capacity": True}, "invalid_netball_capacity"),
        (
            {"court_size": "half", "capacity": 21, "length_cm": 1525, "goal_posts": 1},
            "invalid_netball_capacity",
        ),
        ({"length_cm": 2899}, "invalid_netball_length_cm"),
        ({"length_cm": 3101}, "invalid_netball_length_cm"),
        (
            {"court_size": "half", "capacity": 20, "length_cm": 1700, "goal_posts": 1},
            "invalid_netball_length_cm",
        ),
        ({"width_cm": 1399}, "invalid_netball_width_cm"),
        ({"width_cm": 1601}, "invalid_netball_width_cm"),
        ({"goal_posts": 1}, "invalid_netball_goal_posts"),
        (
            {"court_size": "half", "capacity": 20, "length_cm": 1525, "goal_posts": 2},
            "invalid_netball_goal_posts",
        ),
        ({"ring_height_cm": 259}, "invalid_netball_ring_height_cm"),
        ({"ring_height_cm": 306}, "invalid_netball_ring_height_cm"),
        ({"ring_height_cm": 280}, "invalid_netball_ring_height_cm"),
        ({"ceiling_cm": 699}, "invalid_netball_ceiling_cm"),
        ({"ceiling_cm": 1501}, "invalid_netball_ceiling_cm"),
        (
            {"kind": "outdoor", "surface": "acrylic", "ceiling_cm": 100},
            "invalid_netball_ceiling_cm",
        ),
        ({"spectator_seats": 501}, "invalid_netball_spectator_seats"),
        ({"floodlit": True}, "netball_indoor_not_floodlit"),
        ({"scoreboard": 1}, "invalid_netball_scoreboard"),
        ({"post_padding": 1}, "invalid_netball_post_padding"),
        ({"balls_available": 25}, "invalid_netball_balls_available"),
        ({"bib_sets": 29}, "invalid_netball_bib_sets"),
        ({"shoe_pairs": True}, "invalid_netball_shoe_pairs"),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            make_court(seeded, **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code
    # Boundaries are allowed: smallest half court, lowered ring.
    court = make_court(
        seeded,
        kind="outdoor",
        court_size="half",
        surface="asphalt",
        capacity=8,
        length_cm=1400,
        width_cm=1400,
        ceiling_cm=0,
        goal_posts=1,
        ring_height_cm=260,
        spectator_seats=0,
        scoreboard=False,
        post_padding=False,
        balls_available=0,
        bib_sets=8,
        shoe_pairs=8,
    )
    assert court["capacity"] == 8


def test_booking_gates(seeded: sqlite3.Connection) -> None:
    make_court(seeded)
    make_half_court(seeded)
    for kwargs, code in [
        ({"players": 13}, "invalid_netball_players"),
        ({"players": True}, "invalid_netball_players"),
        (
            {"format": "fast5", "players": 9, "quarter_minutes": 6, "bibs_used": 9},
            "invalid_netball_players",
        ),
        (
            {
                "format": "shooting-practice",
                "purpose": "practice",
                "players": 0,
                "goals_used": 1,
                "bibs_used": 0,
                "shoes_used": 0,
            },
            "invalid_netball_players",
        ),
        ({"format": "five-a-side"}, "invalid_choice"),
        ({"purpose": "league"}, "invalid_choice"),
        ({"division": "coed"}, "invalid_choice"),
        ({"level": "pro"}, "invalid_choice"),
        ({"ball_size": "size-6"}, "invalid_choice"),
        (
            {"format": "shooting-practice", "goals_used": 1},
            "netball_shooting_practice_not_competitive",
        ),
        (
            {"format": "shooting-practice", "purpose": "tournament", "goals_used": 1},
            "netball_shooting_practice_not_competitive",
        ),
        ({"purpose": "coaching"}, "netball_coaching_needs_coach"),
        ({"level": "advanced"}, "netball_advanced_needs_coach"),
        ({"umpire": ""}, "netball_match_needs_umpire"),
        ({"purpose": "tournament"}, "netball_tournament_needs_second_umpire"),
        (
            {"purpose": "tournament", "second_umpire": "uma umpire"},
            "netball_second_umpire_is_umpire",
        ),
        (
            {"purpose": "tournament", "second_umpire": "Sue Second", "level": "beginner"},
            "netball_beginner_tournament",
        ),
        ({"coach": "x" * 121}, "invalid_netball_coach"),
        ({"umpire": "x" * 121}, "invalid_netball_umpire"),
        ({"second_umpire": "x" * 121}, "invalid_netball_second_umpire"),
        (
            {"youngest_age": 6, "coach": "Sam Coach", "ball_size": "size-4", "quarter_minutes": 12},
            "netball_too_young",
        ),
        ({"youngest_age": 121}, "invalid_netball_youngest_age"),
        (
            {"youngest_age": 10, "ball_size": "size-4", "quarter_minutes": 12},
            "netball_junior_needs_coach",
        ),
        ({"division": "junior"}, "netball_junior_division_age"),
        ({"division": "junior", "youngest_age": 18}, "netball_junior_division_age"),
        (
            {"youngest_age": 10, "coach": "Sam Coach", "quarter_minutes": 12},
            "netball_junior_ball_size",
        ),
        ({"youngest_age": 12, "ball_size": "size-4"}, "netball_adult_ball_size"),
        ({"ball_size": "size-4"}, "netball_adult_ball_size"),
        ({"quarters": 3}, "invalid_netball_quarters"),
        ({"quarters": 5}, "invalid_netball_quarters"),
        ({"quarter_minutes": 7}, "invalid_netball_quarter_minutes"),
        ({"quarter_minutes": 16}, "invalid_netball_quarter_minutes"),
        (
            {"format": "fast5", "players": 10, "quarter_minutes": 10, "bibs_used": 10},
            "invalid_netball_quarter_minutes",
        ),
        ({"quarter_minutes": 6}, "invalid_netball_quarter_minutes"),
        (
            {"youngest_age": 10, "coach": "Sam Coach", "ball_size": "size-4"},
            "invalid_netball_quarter_minutes",
        ),
        ({"extra_time_minutes": 3}, "invalid_netball_extra_time_minutes"),
        ({"extra_time_minutes": 6}, "invalid_netball_extra_time_minutes"),
        ({"extra_time_minutes": 5}, "netball_extra_time_needs_tournament"),
        ({"goals_used": 1}, "invalid_netball_goals_used"),
        ({"goals_used": 3}, "invalid_netball_goals_used"),
        ({"wind_knots": 61}, "invalid_netball_wind_knots"),
        ({"balls_used": 0}, "invalid_netball_balls_used"),
        ({"balls_used": 13}, "invalid_netball_balls_used"),
        ({"balls_used": 1}, "netball_match_needs_balls"),
        ({"bibs_used": 15}, "invalid_netball_bibs_used"),
        ({"shoes_used": 15}, "invalid_netball_shoes_used"),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            book(seeded, "2027-03-01T17:00", "2027-03-01T19:00", **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code
    assert netball.list_bookings(seeded) == []
    # A competitive window holds its quarters plus breaks:
    # 4x15 needs 80 minutes for a match, 95 for a tournament
    # with extra time.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:19")
    assert exc.value.code == "netball_window_too_short"
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T17:00",
            "2027-03-01T18:34",
            purpose="tournament",
            second_umpire="Sue Second",
            extra_time_minutes=5,
        )
    assert exc.value.code == "netball_window_too_short"
    # Seven-a-side and Fast5 need the full court.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T19:00", court_id=2)
    assert exc.value.code == "netball_format_needs_full_court"
    # Under-elevens shoot at the lowered ring; a competitive
    # senior game at the senior ring.
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T17:00",
            "2027-03-01T19:00",
            division="junior",
            coach="Sam Coach",
            youngest_age=10,
            ball_size="size-4",
            quarter_minutes=12,
        )
    assert exc.value.code == "netball_junior_needs_lowered_ring"
    make_court(seeded, code="NB3", ring_height_cm=260)
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T19:00", court_id=3)
    assert exc.value.code == "netball_match_needs_senior_ring"
    # A competitive game needs a scoreboard and padded posts.
    make_court(seeded, code="NB4", scoreboard=False)
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T19:00", court_id=4)
    assert exc.value.code == "netball_match_needs_scoreboard"
    make_court(seeded, code="NB5", post_padding=False)
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T19:00", court_id=5)
    assert exc.value.code == "netball_match_needs_post_padding"
    # No wind indoors; past the limit outdoors play stops;
    # an unlit outdoor court closes at 19:00.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T19:00", wind_knots=10)
    assert exc.value.code == "netball_indoor_wind"
    shooting = {
        "court_id": 2,
        "format": "shooting-practice",
        "purpose": "practice",
        "players": 6,
        "goals_used": 1,
        "balls_used": 1,
        "bibs_used": 6,
        "shoes_used": 6,
    }
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:00", wind_knots=21, **shooting)  # type: ignore[arg-type]
    assert exc.value.code == "netball_wind_too_strong"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T18:00", "2027-03-01T19:30", **shooting)  # type: ignore[arg-type]
    assert exc.value.code == "netball_court_not_floodlit"
    assert netball.list_bookings(seeded) == []
    # Inventory gates: balls, bibs, shoes.
    make_court(seeded, code="NB6", balls_available=2, bib_sets=2, shoe_pairs=2)
    for kwargs, code in [
        ({"balls_used": 12}, "netball_balls_exceed_court"),
        ({"bibs_used": 14}, "netball_bibs_exceed_court"),
        ({"bibs_used": 2, "shoes_used": 10}, "netball_shoes_exceed_court"),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            book(seeded, "2027-03-01T17:00", "2027-03-01T19:00", court_id=6, **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code
    # Exactly the tournament window with extra time, two
    # umpires named.
    booking = book(
        seeded,
        "2027-03-01T17:00",
        "2027-03-01T18:35",
        purpose="tournament",
        second_umpire="Sue Second",
        extra_time_minutes=5,
    )
    assert booking["guests"] == 14
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T18:00", "2027-03-01T20:00")
    assert exc.value.code == "netball_court_occupied"
    # Adjacent window does not clash; Fast5 in 44 minutes;
    # a junior match at the lowered ring; shooting practice
    # outdoors at exactly the wind limit, ending at close.
    book(seeded, "2027-03-01T18:35", "2027-03-01T20:00")
    book(
        seeded,
        "2027-03-02T17:00",
        "2027-03-02T17:44",
        format="fast5",
        players=10,
        quarter_minutes=6,
        bibs_used=10,
        shoes_used=10,
    )
    book(
        seeded,
        "2027-03-01T17:00",
        "2027-03-01T18:30",
        court_id=3,
        division="junior",
        coach="Sam Coach",
        youngest_age=10,
        ball_size="size-4",
        quarter_minutes=12,
    )
    book(seeded, "2027-03-01T18:00", "2027-03-01T19:00", wind_knots=20, **shooting)  # type: ignore[arg-type]
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-03T17:00", "2027-03-03T21:01")
    assert exc.value.code == "netball_booking_too_long"
    # Exactly four hours is allowed.
    book(seeded, "2027-03-03T17:00", "2027-03-03T21:00")


def test_invoice_deposit_and_report(seeded: sqlite3.Connection) -> None:
    make_court(seeded)
    booking = book(seeded, "2027-03-01T17:00", "2027-03-01T18:30")
    assert booking["ball_cents"] == 200
    assert booking["bib_cents"] == 150
    assert booking["shoe_cents"] == 300
    netball.transition_booking(seeded, ACTOR, 1, "completed")
    invoice = netball.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    # 1.5h bills 2 started hours at 3500, 2 balls at 200,
    # 14 bibs at 150, 10 shoes at 300.
    assert invoice["total_cents"] == 7000 + 400 + 2100 + 3000
    with pytest.raises(MoorwiseError) as exc:
        netball.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    assert exc.value.code == "netball_booking_already_invoiced"
    netball.settle_deposit(seeded, ACTOR, 1, "forfeited")
    report = netball.netball_report(seeded)
    assert report["courts"] == 1
    assert report["courts_by_kind"] == {"indoor": 1, "outdoor": 0}
    assert report["courts_by_court_size"] == {"full": 1, "half": 0}
    assert report["courts_by_surface"] == {
        "maple": 1,
        "synthetic": 0,
        "acrylic": 0,
        "asphalt": 0,
    }
    assert report["floodlit_courts"] == 0
    assert report["scoreboard_courts"] == 1
    assert report["post_padding_courts"] == 1
    assert report["goal_posts"] == 2
    assert report["spectator_seats"] == 500
    assert report["balls_available"] == 24
    assert report["bib_sets"] == 28
    assert report["shoe_pairs"] == 28
    assert report["players"] == 14
    assert report["balls_used"] == 2
    assert report["bibs_used"] == 14
    assert report["shoes_used"] == 10
    assert report["bookings_by_format"] == {
        "seven-a-side": 1,
        "fast5": 0,
        "shooting-practice": 0,
    }
    assert report["bookings_by_purpose"] == {
        "match": 1,
        "practice": 0,
        "coaching": 0,
        "tournament": 0,
    }
    assert report["bookings_by_division"] == {
        "women": 1,
        "men": 0,
        "mixed": 0,
        "junior": 0,
    }
    assert report["bookings_by_level"] == {
        "beginner": 0,
        "intermediate": 0,
        "advanced": 0,
        "all-levels": 1,
    }
    assert report["bookings_by_ball_size"] == {"size-4": 0, "size-5": 1}
    assert report["deposits_forfeited_cents"] == 5000


def test_cancelled_deposit_rules(seeded: sqlite3.Connection) -> None:
    make_court(seeded)
    book(seeded, "2027-03-01T17:00", "2027-03-01T19:00")
    netball.transition_booking(seeded, ACTOR, 1, "cancelled")
    with pytest.raises(MoorwiseError) as exc:
        netball.settle_deposit(seeded, ACTOR, 1, "forfeited")
    assert exc.value.code == "netball_deposit_forfeit_needs_completed"
    netball.settle_deposit(seeded, ACTOR, 1, "returned")
    with pytest.raises(MoorwiseError) as exc:
        netball.settle_deposit(seeded, ACTOR, 1, "returned")
    assert exc.value.code == "netball_deposit_already_settled"
    # The cancelled window is free again; shooting practice
    # with no hire beyond one ball invoices hour plus ball.
    booking = netball.book_court(
        seeded,
        ACTOR,
        court_id=1,
        customer_id=1,
        starts_at="2027-03-01T17:00",
        ends_at="2027-03-01T18:00",
        players=2,
        format="shooting-practice",
        purpose="practice",
        goals_used=1,
        balls_used=1,
    )
    assert booking["id"] == 2
    netball.transition_booking(seeded, ACTOR, 2, "completed")
    invoice = netball.invoice_booking(seeded, ACTOR, booking_id=2, due_date="2027-03-15")
    assert invoice["total_cents"] == 3500 + 200


def test_court_status_guard(seeded: sqlite3.Connection) -> None:
    make_court(seeded)
    book(seeded, "2999-03-01T17:00", "2999-03-01T19:00")
    with pytest.raises(MoorwiseError) as exc:
        netball.set_court_status(seeded, ACTOR, 1, "maintenance")
    assert exc.value.code == "netball_court_has_future_bookings"
    netball.transition_booking(seeded, ACTOR, 1, "cancelled")
    assert netball.set_court_status(seeded, ACTOR, 1, "maintenance")["status"] == "maintenance"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2999-03-02T17:00", "2999-03-02T19:00")
    assert exc.value.code == "netball_court_not_available"
