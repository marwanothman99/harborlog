import sqlite3

import pytest

from harborlog import golf
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def make_bay(
    conn: sqlite3.Connection,
    code: str = "GS1",
    kind: str = "tour",
    capacity: int = 4,
    screen_width_cm: int = 600,
    launch_monitors: int = 2,
    spectator_seats: int = 20,
    auto_tee: bool = True,
    putting_green: bool = True,
    left_handed_sets: int = 2,
    right_handed_sets: int = 4,
    shoe_pairs: int = 4,
    ball_packs_available: int = 12,
) -> dict[str, object]:
    return golf.create_bay(
        conn,
        ACTOR,
        code=code,
        name="Harbour golf simulator bay",
        kind=kind,
        capacity=capacity,
        screen_width_cm=screen_width_cm,
        launch_monitors=launch_monitors,
        spectator_seats=spectator_seats,
        auto_tee=auto_tee,
        putting_green=putting_green,
        left_handed_sets=left_handed_sets,
        right_handed_sets=right_handed_sets,
        shoe_pairs=shoe_pairs,
        ball_packs_available=ball_packs_available,
        hourly_cents=4000,
        deposit_cents=6000,
        club_cents=900,
        shoe_cents=350,
        ball_pack_cents=500,
    )


def book(
    conn: sqlite3.Connection,
    starts: str,
    ends: str,
    golfers: int = 4,
    bay_id: int = 1,
    format: str = "scramble",
    purpose: str = "competition",
    level: str = "advanced",
    coach: str = "Sam Coach",
    holes: int = 18,
    tee: str = "championship",
    slope_rating: int = 140,
    youngest_age: int = 16,
    left_handed_golfers: int = 1,
    left_club_sets_used: int = 1,
    right_club_sets_used: int = 3,
    shoes_used: int = 2,
    ball_packs_used: int = 2,
    auto_tee_used: bool = True,
    putting_green_used: bool = True,
) -> dict[str, object]:
    return golf.book_bay(
        conn,
        ACTOR,
        bay_id=bay_id,
        customer_id=1,
        starts_at=starts,
        ends_at=ends,
        golfers=golfers,
        format=format,
        purpose=purpose,
        level=level,
        coach=coach,
        holes=holes,
        tee=tee,
        slope_rating=slope_rating,
        youngest_age=youngest_age,
        left_handed_golfers=left_handed_golfers,
        left_club_sets_used=left_club_sets_used,
        right_club_sets_used=right_club_sets_used,
        shoes_used=shoes_used,
        ball_packs_used=ball_packs_used,
        auto_tee_used=auto_tee_used,
        putting_green_used=putting_green_used,
    )


def test_bay_crud_and_duplicate_code(seeded: sqlite3.Connection) -> None:
    bay = make_bay(seeded)
    assert bay["kind"] == "tour"
    assert bay["screen_width_cm"] == 600
    assert bay["auto_tee"] == 1
    assert bay["putting_green"] == 1
    assert golf.get_bay(seeded, 1)["code"] == "GS1"
    make_bay(
        seeded,
        code="GS2",
        kind="standard",
        screen_width_cm=300,
        launch_monitors=1,
        auto_tee=False,
        putting_green=False,
    )
    assert [b["code"] for b in golf.list_bays(seeded, kind="standard")] == ["GS2"]
    with pytest.raises(MoorwiseError) as exc:
        make_bay(seeded)
    assert exc.value.code == "duplicate_golf_code"


def test_bay_validation(seeded: sqlite3.Connection) -> None:
    for kwargs, code in [
        ({"kind": "deluxe"}, "invalid_choice"),
        ({"capacity": 0}, "invalid_golf_capacity"),
        ({"capacity": 7}, "invalid_golf_capacity"),
        # The screen is held to the grade sold.
        ({"screen_width_cm": 449}, "invalid_golf_screen_width_cm"),
        ({"screen_width_cm": 701}, "invalid_golf_screen_width_cm"),
        (
            {
                "kind": "standard",
                "screen_width_cm": 401,
                "launch_monitors": 1,
                "auto_tee": False,
                "putting_green": False,
            },
            "invalid_golf_screen_width_cm",
        ),
        (
            {"kind": "premium", "screen_width_cm": 349, "putting_green": False},
            "invalid_golf_screen_width_cm",
        ),
        ({"launch_monitors": 0}, "invalid_golf_launch_monitors"),
        ({"launch_monitors": 3}, "invalid_golf_launch_monitors"),
        # A tour bay reads every shot twice; a standard bay once.
        ({"launch_monitors": 1}, "golf_tour_needs_two_monitors"),
        (
            {"kind": "standard", "screen_width_cm": 300, "auto_tee": False, "putting_green": False},
            "golf_standard_one_monitor",
        ),
        ({"spectator_seats": 41}, "invalid_golf_spectator_seats"),
        ({"auto_tee": 1}, "invalid_golf_auto_tee"),
        (
            {
                "kind": "standard",
                "screen_width_cm": 300,
                "launch_monitors": 1,
                "putting_green": False,
            },
            "golf_auto_tee_needs_premium",
        ),
        ({"putting_green": 1}, "invalid_golf_putting_green"),
        (
            {"kind": "premium", "screen_width_cm": 450},
            "golf_putting_green_needs_tour",
        ),
        ({"left_handed_sets": 5}, "invalid_golf_left_handed_sets"),
        ({"right_handed_sets": True}, "invalid_golf_right_handed_sets"),
        ({"shoe_pairs": 5}, "invalid_golf_shoe_pairs"),
        ({"ball_packs_available": 49}, "invalid_golf_ball_packs_available"),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            make_bay(seeded, **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code
    # Boundaries are allowed: a premium bay at its widest screen
    # with either monitor count, and a standard bay at its narrowest.
    premium = make_bay(
        seeded,
        code="GS2",
        kind="premium",
        screen_width_cm=550,
        launch_monitors=1,
        putting_green=False,
    )
    assert premium["launch_monitors"] == 1
    standard = make_bay(
        seeded,
        code="GS3",
        kind="standard",
        screen_width_cm=250,
        launch_monitors=1,
        auto_tee=False,
        putting_green=False,
        spectator_seats=0,
    )
    assert standard["screen_width_cm"] == 250


def test_booking_gates(seeded: sqlite3.Connection) -> None:
    make_bay(seeded)
    make_bay(
        seeded,
        code="GS2",
        kind="standard",
        screen_width_cm=300,
        launch_monitors=1,
        auto_tee=False,
        putting_green=False,
        left_handed_sets=0,
        right_handed_sets=1,
        shoe_pairs=1,
        ball_packs_available=1,
    )
    for kwargs, code in [
        ({"format": "stableford"}, "invalid_choice"),
        ({"purpose": "social"}, "invalid_choice"),
        ({"level": "pro"}, "invalid_choice"),
        ({"tee": "tips"}, "invalid_choice"),
        ({"coach": "x" * 121}, "invalid_golf_coach"),
        (
            {"purpose": "coaching", "coach": "", "holes": 9, "slope_rating": 0},
            "golf_coaching_needs_coach",
        ),
        ({"golfers": True}, "invalid_golf_golfers"),
        ({"golfers": 0}, "invalid_golf_golfers"),
        # Team formats need a team; match play is singles or doubles.
        (
            {
                "golfers": 1,
                "left_handed_golfers": 0,
                "left_club_sets_used": 0,
                "right_club_sets_used": 1,
                "shoes_used": 1,
            },
            "golf_team_format_needs_team",
        ),
        (
            {
                "format": "best-ball",
                "golfers": 1,
                "left_handed_golfers": 0,
                "left_club_sets_used": 0,
                "right_club_sets_used": 1,
                "shoes_used": 1,
            },
            "golf_team_format_needs_team",
        ),
        ({"format": "match-play", "golfers": 3, "right_club_sets_used": 2}, "invalid_golf_golfers"),
        ({"holes": 19}, "invalid_golf_holes"),
        ({"holes": 12}, "invalid_golf_holes"),
        ({"holes": 0}, "golf_round_needs_holes"),
        ({"purpose": "round", "holes": 0}, "golf_round_needs_holes"),
        ({"purpose": "practice", "holes": 9, "slope_rating": 0}, "golf_practice_no_holes"),
        ({"purpose": "coaching", "slope_rating": 0}, "golf_coaching_no_full_round"),
        ({"slope_rating": 54}, "invalid_golf_slope_rating"),
        ({"slope_rating": 156}, "invalid_golf_slope_rating"),
        ({"purpose": "practice", "holes": 0}, "invalid_golf_slope_rating"),
        ({"purpose": "coaching", "holes": 9}, "invalid_golf_slope_rating"),
        # Beginners stay off the championship tee and steep slopes.
        ({"level": "beginner", "slope_rating": 120}, "golf_beginner_championship_tee"),
        ({"level": "beginner", "tee": "forward"}, "golf_beginner_slope_too_steep"),
        ({"youngest_age": 121}, "invalid_golf_youngest_age"),
        ({"youngest_age": 5}, "golf_too_young"),
        ({"youngest_age": 11, "coach": ""}, "golf_junior_needs_coach"),
        # Handedness: sets go to the golfers who swing that way.
        ({"left_handed_golfers": 5}, "invalid_golf_left_handed_used"),
        ({"left_club_sets_used": 2}, "invalid_golf_left_club_sets_used"),
        ({"right_club_sets_used": 4}, "invalid_golf_right_club_sets_used"),
        ({"shoes_used": 5}, "invalid_golf_shoes_used"),
        ({"ball_packs_used": 0}, "invalid_golf_ball_packs_used"),
        ({"ball_packs_used": 49}, "invalid_golf_ball_packs_used"),
        ({"auto_tee_used": 1}, "invalid_golf_auto_tee_used"),
        ({"putting_green_used": 1}, "invalid_golf_putting_green_used"),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            book(seeded, "2027-03-01T17:00", "2027-03-01T19:00", **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code
    assert golf.list_bookings(seeded) == []
    # Fittings the bay does not have are refused whole.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T19:00", bay_id=2, putting_green_used=False)
    assert exc.value.code == "golf_bay_has_no_auto_tee"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T19:00", bay_id=2, auto_tee_used=False)
    assert exc.value.code == "golf_bay_has_no_putting_green"
    # Inventory gates, in order, on the standard bay.
    plain = {
        "bay_id": 2,
        "auto_tee_used": False,
        "putting_green_used": False,
    }
    for kwargs, code in [
        ({}, "golf_left_club_sets_exceed_bay"),
        ({"left_club_sets_used": 0}, "golf_right_club_sets_exceed_bay"),
        ({"left_club_sets_used": 0, "right_club_sets_used": 1}, "golf_shoes_exceed_bay"),
        (
            {"left_club_sets_used": 0, "right_club_sets_used": 1, "shoes_used": 1},
            "golf_ball_packs_exceed_bay",
        ),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            book(seeded, "2027-03-01T17:00", "2027-03-01T19:00", **plain, **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code
    assert golf.list_bookings(seeded) == []
    # A party beyond the bay's capacity is refused, never clamped.
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T17:00",
            "2027-03-01T19:00",
            golfers=5,
            right_club_sets_used=3,
            shoes_used=2,
        )
    assert exc.value.code == "guests_exceed_capacity"
    # Holes need their minutes: 18 in an hour, 9 in half an hour.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:00")
    assert exc.value.code == "golf_holes_too_short"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T17:30", holes=9)
    assert exc.value.code == "golf_holes_too_short"
    # Exactly 90 minutes for 18 holes, juniors coached, is allowed.
    booking = book(seeded, "2027-03-01T17:00", "2027-03-01T18:30", youngest_age=11)
    assert booking["guests"] == 4
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T18:00", "2027-03-01T20:00")
    assert exc.value.code == "golf_bay_occupied"
    # Adjacent window does not clash; practice declares no holes.
    book(
        seeded,
        "2027-03-01T18:30",
        "2027-03-01T19:15",
        purpose="practice",
        format="stroke-play",
        level="beginner",
        coach="",
        holes=0,
        tee="forward",
        slope_rating=0,
        youngest_age=0,
    )
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-02T17:00", "2027-03-02T22:01")
    assert exc.value.code == "golf_booking_too_long"
    # Exactly five hours is allowed.
    book(seeded, "2027-03-02T17:00", "2027-03-02T22:00")


def test_invoice_deposit_and_report(seeded: sqlite3.Connection) -> None:
    make_bay(seeded)
    booking = book(seeded, "2027-03-01T17:00", "2027-03-01T18:30")
    assert booking["club_cents"] == 900
    assert booking["shoe_cents"] == 350
    assert booking["ball_pack_cents"] == 500
    golf.transition_booking(seeded, ACTOR, 1, "completed")
    invoice = golf.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    # 1.5h bills 2 started hours at 4000, 1 left-handed and 3
    # right-handed club sets at 900, 2 shoe pairs at 350, 2 ball
    # packs at 500.
    assert invoice["total_cents"] == 8000 + 900 + 2700 + 700 + 1000
    with pytest.raises(MoorwiseError) as exc:
        golf.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    assert exc.value.code == "golf_booking_already_invoiced"
    golf.settle_deposit(seeded, ACTOR, 1, "forfeited")
    report = golf.golf_sim_report(seeded)
    assert report["bays"] == 1
    assert report["bays_by_kind"] == {"standard": 0, "premium": 0, "tour": 1}
    assert report["auto_tee_bays"] == 1
    assert report["putting_green_bays"] == 1
    assert report["launch_monitors"] == 2
    assert report["spectator_seats"] == 20
    assert report["left_handed_sets"] == 2
    assert report["right_handed_sets"] == 4
    assert report["shoe_pairs"] == 4
    assert report["ball_packs_available"] == 12
    assert report["golfers"] == 4
    assert report["holes"] == 18
    assert report["left_handed_golfers"] == 1
    assert report["left_club_sets_used"] == 1
    assert report["right_club_sets_used"] == 3
    assert report["shoes_used"] == 2
    assert report["ball_packs_used"] == 2
    assert report["bookings_by_format"] == {
        "stroke-play": 0,
        "match-play": 0,
        "scramble": 1,
        "best-ball": 0,
    }
    assert report["bookings_by_purpose"] == {
        "round": 0,
        "practice": 0,
        "coaching": 0,
        "competition": 1,
    }
    assert report["bookings_by_level"] == {
        "beginner": 0,
        "intermediate": 0,
        "advanced": 1,
        "all-levels": 0,
    }
    assert report["bookings_by_tee"] == {
        "championship": 1,
        "regular": 0,
        "forward": 0,
    }
    assert report["deposits_forfeited_cents"] == 6000


def test_cancelled_deposit_rules(seeded: sqlite3.Connection) -> None:
    make_bay(seeded)
    book(seeded, "2027-03-01T17:00", "2027-03-01T19:00")
    golf.transition_booking(seeded, ACTOR, 1, "cancelled")
    with pytest.raises(MoorwiseError) as exc:
        golf.settle_deposit(seeded, ACTOR, 1, "forfeited")
    assert exc.value.code == "golf_deposit_forfeit_needs_completed"
    golf.settle_deposit(seeded, ACTOR, 1, "returned")
    with pytest.raises(MoorwiseError) as exc:
        golf.settle_deposit(seeded, ACTOR, 1, "returned")
    assert exc.value.code == "golf_deposit_already_settled"
    # The cancelled window is free again; a hire-free practice
    # hour invoices as the hour plus its one ball pack.
    booking = golf.book_bay(
        seeded,
        ACTOR,
        bay_id=1,
        customer_id=1,
        starts_at="2027-03-01T17:00",
        ends_at="2027-03-01T18:00",
        golfers=1,
        purpose="practice",
        holes=0,
        slope_rating=0,
        ball_packs_used=1,
    )
    assert booking["id"] == 2
    golf.transition_booking(seeded, ACTOR, 2, "completed")
    invoice = golf.invoice_booking(seeded, ACTOR, booking_id=2, due_date="2027-03-15")
    assert invoice["total_cents"] == 4000 + 500


def test_bay_status_guard(seeded: sqlite3.Connection) -> None:
    make_bay(seeded)
    book(seeded, "2999-03-01T17:00", "2999-03-01T19:00")
    with pytest.raises(MoorwiseError) as exc:
        golf.set_bay_status(seeded, ACTOR, 1, "maintenance")
    assert exc.value.code == "golf_bay_has_future_bookings"
    golf.transition_booking(seeded, ACTOR, 1, "cancelled")
    assert golf.set_bay_status(seeded, ACTOR, 1, "maintenance")["status"] == "maintenance"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2999-03-02T17:00", "2999-03-02T19:00")
    assert exc.value.code == "golf_bay_not_available"
