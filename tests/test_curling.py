import sqlite3

import pytest

from harborlog import curling
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def make_sheet(conn: sqlite3.Connection, code: str = "CU1", **over: object) -> dict[str, object]:
    args: dict[str, object] = {
        "code": code,
        "name": "Harbour curling sheet",
        "kind": "indoor",
        "sheet_size": "championship",
        "surface": "artificial-ice",
        "capacity": 24,
        "length_cm": 4500,
        "width_cm": 500,
        "ceiling_cm": 900,
        "houses": 2,
        "spectator_seats": 2000,
        "changing_rooms": 4,
        "floodlit": False,
        "scoreboard": True,
        "pebbler": True,
        "hacks": True,
        "stones_available": 32,
        "broom_sets": 24,
        "shoe_pairs": 24,
        "slider_sets": 24,
        "gripper_sets": 24,
        "stabilizer_sets": 24,
        "helmet_sets": 24,
        "hourly_cents": 4000,
        "deposit_cents": 8000,
        "stone_cents": 200,
        "broom_cents": 300,
        "shoe_cents": 400,
        "slider_cents": 150,
        "gripper_cents": 100,
        "stabilizer_cents": 250,
        "helmet_cents": 350,
    }
    args.update(over)
    return curling.create_sheet(conn, ACTOR, **args)  # type: ignore[arg-type]


def make_outdoor(conn: sqlite3.Connection, code: str = "CU2", **over: object) -> dict[str, object]:
    args: dict[str, object] = {
        "kind": "outdoor",
        "sheet_size": "standard",
        "surface": "natural-ice",
        "capacity": 20,
        "length_cm": 4000,
        "width_cm": 400,
        "ceiling_cm": 0,
        "spectator_seats": 500,
        "changing_rooms": 2,
        "floodlit": True,
        "stones_available": 16,
        "broom_sets": 20,
        "shoe_pairs": 20,
        "slider_sets": 20,
        "gripper_sets": 20,
        "stabilizer_sets": 20,
        "helmet_sets": 20,
    }
    args.update(over)
    return make_sheet(conn, code=code, **args)


def make_training(conn: sqlite3.Connection, code: str = "CU3", **over: object) -> dict[str, object]:
    args: dict[str, object] = {
        "kind": "outdoor",
        "sheet_size": "training",
        "surface": "synthetic-ice",
        "capacity": 16,
        "length_cm": 3000,
        "width_cm": 350,
        "ceiling_cm": 0,
        "houses": 1,
        "spectator_seats": 0,
        "changing_rooms": 0,
        "floodlit": False,
        "scoreboard": False,
        "pebbler": False,
        "hacks": False,
        "stones_available": 16,
        "broom_sets": 16,
        "shoe_pairs": 16,
        "slider_sets": 16,
        "gripper_sets": 16,
        "stabilizer_sets": 16,
        "helmet_sets": 16,
    }
    args.update(over)
    return make_sheet(conn, code=code, **args)


def book(
    conn: sqlite3.Connection,
    starts: str = "2027-03-01T17:00",
    ends_at: str = "2027-03-01T20:00",
    **over: object,
) -> dict[str, object]:
    args: dict[str, object] = {
        "sheet_id": 1,
        "customer_id": 1,
        "starts_at": starts,
        "ends_at": ends_at,
        "players": 8,
        "format": "four-a-side",
        "purpose": "match",
        "division": "mixed",
        "level": "all-levels",
        "coach": "",
        "referee": "Rob Referee",
        "umpire": "",
        "youngest_age": 0,
        "game_ends": 8,
        "end_minutes": 15,
        "extra_ends": 0,
        "draw_shot": False,
        "ice_prepared": True,
        "houses_used": 2,
        "wind_knots": 0,
        "stones_used": 16,
        "brooms_used": 8,
        "shoes_used": 8,
        "sliders_used": 8,
        "grippers_used": 8,
        "stabilizers_used": 2,
        "helmets_used": 0,
    }
    args.update(over)
    return curling.book_sheet(conn, ACTOR, **args)  # type: ignore[arg-type]


def refused(conn: sqlite3.Connection, code: str, **over: object) -> None:
    with pytest.raises(MoorwiseError) as exc:
        book(conn, **over)
    assert exc.value.code == code


def test_sheet_crud_and_duplicate_code(seeded: sqlite3.Connection) -> None:
    sheet = make_sheet(seeded)
    assert sheet["kind"] == "indoor"
    assert sheet["sheet_size"] == "championship"
    assert curling.get_sheet(seeded, 1)["code"] == "CU1"
    make_outdoor(seeded)
    assert [s["code"] for s in curling.list_sheets(seeded, kind="outdoor")] == ["CU2"]
    with pytest.raises(MoorwiseError) as exc:
        make_sheet(seeded)
    assert exc.value.code == "duplicate_curling_code"


def test_sheet_validation(seeded: sqlite3.Connection) -> None:
    cases: list[tuple[dict[str, object], str]] = [
        ({"surface": "natural-ice"}, "curling_natural_ice_needs_outdoor"),
        ({"surface": "synthetic-ice"}, "curling_synthetic_ice_needs_small_sheet"),
        ({"houses": 1}, "invalid_curling_houses"),
        ({"houses": 3}, "invalid_curling_houses"),
        ({"hacks": False}, "curling_sheet_needs_hacks"),
        ({"capacity": 15}, "invalid_curling_capacity"),
        ({"length_cm": 4300}, "invalid_curling_length_cm"),
        ({"width_cm": 430}, "invalid_curling_width_cm"),
        ({"ceiling_cm": 400}, "invalid_curling_ceiling_cm"),
        ({"spectator_seats": 2001}, "invalid_curling_spectator_seats"),
        ({"stones_available": 33}, "invalid_curling_stones_available"),
        ({"broom_sets": 25}, "invalid_curling_broom_sets"),
        (
            {
                "kind": "outdoor",
                "ceiling_cm": 0,
                "floodlit": True,
                "surface": "natural-ice",
                "sheet_size": "standard",
                "capacity": 20,
                "length_cm": 4000,
                "width_cm": 400,
                "broom_sets": 20,
                "shoe_pairs": 20,
                "slider_sets": 20,
                "gripper_sets": 20,
                "stabilizer_sets": 20,
                "helmet_sets": 20,
                "houses": 1,
            },
            "invalid_curling_houses",
        ),
    ]
    for over, code in cases:
        with pytest.raises(MoorwiseError) as exc:
            make_sheet(seeded, **over)
        assert exc.value.code == code, over
    assert curling.list_sheets(seeded) == []
    # Training sheets may carry one house and no hacks.
    training = make_training(seeded)
    assert training["houses"] == 1
    assert training["hacks"] == 0


def test_booking_gates(seeded: sqlite3.Connection) -> None:
    make_sheet(seeded)
    refused(
        seeded,
        "curling_delivery_practice_not_competitive",
        format="delivery-practice",
        houses_used=1,
    )
    refused(
        seeded,
        "curling_mixed_doubles_division",
        format="mixed-doubles",
        division="men",
        players=4,
        stones_used=12,
        brooms_used=4,
        shoes_used=4,
        sliders_used=4,
        grippers_used=4,
    )
    refused(seeded, "curling_coaching_needs_coach", purpose="coaching", referee="")
    refused(seeded, "curling_advanced_needs_coach", level="advanced")
    refused(seeded, "curling_match_needs_referee", referee="")
    refused(seeded, "curling_tournament_needs_umpire", purpose="tournament")
    refused(seeded, "curling_umpire_is_referee", purpose="tournament", umpire="rob referee")
    refused(
        seeded,
        "curling_beginner_tournament",
        purpose="tournament",
        umpire="Uma Umpire",
        level="beginner",
    )
    refused(
        seeded,
        "invalid_curling_players",
        players=7,
        brooms_used=7,
        shoes_used=7,
        sliders_used=7,
        grippers_used=7,
    )
    refused(
        seeded,
        "invalid_curling_players",
        format="mixed-doubles",
        players=5,
        stones_used=12,
        brooms_used=5,
        shoes_used=5,
        sliders_used=5,
        grippers_used=5,
    )
    refused(seeded, "curling_too_young", youngest_age=5)
    refused(seeded, "curling_junior_needs_coach", youngest_age=10, game_ends=6, end_minutes=12)
    refused(seeded, "curling_junior_division_age", division="junior", youngest_age=18)
    refused(seeded, "curling_masters_division_age", division="masters", youngest_age=30)
    refused(seeded, "invalid_curling_ends", game_ends=9)
    refused(
        seeded,
        "invalid_curling_ends",
        format="mixed-doubles",
        players=4,
        game_ends=10,
        stones_used=12,
        brooms_used=4,
        shoes_used=4,
        sliders_used=4,
        grippers_used=4,
    )
    refused(
        seeded,
        "invalid_curling_ends",
        division="junior",
        youngest_age=12,
        game_ends=10,
        coach="Cal Coach",
    )
    refused(
        seeded,
        "invalid_curling_ends",
        youngest_age=10,
        coach="Cal Coach",
        game_ends=8,
        end_minutes=12,
        helmets_used=8,
    )
    refused(seeded, "invalid_curling_end_minutes", end_minutes=12)
    refused(
        seeded,
        "invalid_curling_end_minutes",
        format="mixed-doubles",
        players=4,
        end_minutes=18,
        stones_used=12,
        brooms_used=4,
        shoes_used=4,
        sliders_used=4,
        grippers_used=4,
    )
    refused(
        seeded,
        "invalid_curling_end_minutes",
        division="junior",
        youngest_age=12,
        end_minutes=18,
        coach="Cal Coach",
    )
    refused(
        seeded,
        "invalid_curling_end_minutes",
        purpose="practice",
        referee="",
        youngest_age=10,
        coach="Cal Coach",
        game_ends=6,
        end_minutes=15,
        helmets_used=8,
    )
    refused(seeded, "invalid_curling_end_minutes", end_minutes=14)
    refused(seeded, "curling_extra_end_needs_tournament", extra_ends=1)
    refused(seeded, "curling_draw_shot_needs_tournament", draw_shot=True)
    refused(
        seeded,
        "curling_draw_shot_needs_extra_end",
        purpose="tournament",
        umpire="Uma Umpire",
        draw_shot=True,
    )
    refused(seeded, "curling_match_needs_prepared_ice", ice_prepared=False)
    refused(seeded, "invalid_curling_goals_used", houses_used=1)
    refused(seeded, "invalid_curling_houses_used", houses_used=3)
    refused(seeded, "invalid_curling_stones_used", stones_used=15)
    refused(
        seeded,
        "invalid_curling_stones_used",
        format="mixed-doubles",
        players=4,
        stones_used=16,
        brooms_used=4,
        shoes_used=4,
        sliders_used=4,
        grippers_used=4,
    )
    refused(seeded, "invalid_curling_brooms_used", brooms_used=9)
    refused(seeded, "curling_match_needs_brooms", brooms_used=7)
    refused(seeded, "curling_match_needs_shoes", shoes_used=7)
    refused(
        seeded,
        "curling_junior_needs_helmets",
        purpose="practice",
        referee="",
        youngest_age=10,
        coach="Cal Coach",
        game_ends=6,
        end_minutes=12,
        helmets_used=7,
    )
    # Window too short for 8x15 + 20 breaks = 140 minutes.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T19:00")
    assert exc.value.code == "curling_window_too_short"
    assert curling.list_bookings(seeded) == []


def test_booking_sheet_gates(seeded: sqlite3.Connection) -> None:
    make_sheet(seeded)
    make_outdoor(seeded)
    make_training(seeded, houses=2, scoreboard=True, pebbler=True, hacks=True)
    refused(seeded, "curling_format_needs_full_sheet", sheet_id=3)
    refused(
        seeded,
        "curling_delivery_practice_needs_small_sheet",
        format="delivery-practice",
        purpose="practice",
        referee="",
        houses_used=1,
        players=2,
        game_ends=4,
        stones_used=4,
        brooms_used=2,
        shoes_used=2,
        sliders_used=2,
        grippers_used=2,
        stabilizers_used=2,
    )
    make_training(seeded, code="CU4")
    refused(
        seeded,
        "curling_houses_beyond_sheet",
        sheet_id=4,
        format="mixed-doubles",
        players=4,
        stones_used=12,
        brooms_used=4,
        shoes_used=4,
        sliders_used=4,
        grippers_used=4,
    )
    make_sheet(seeded, code="CU5", scoreboard=False)
    refused(seeded, "curling_match_needs_scoreboard", sheet_id=5)
    make_sheet(
        seeded,
        code="CU6",
        hacks=False,
        sheet_size="training",
        capacity=16,
        length_cm=3000,
        width_cm=350,
        houses=2,
        broom_sets=16,
        shoe_pairs=16,
        slider_sets=16,
        gripper_sets=16,
        stabilizer_sets=16,
        helmet_sets=16,
    )
    refused(
        seeded,
        "curling_match_needs_hacks",
        sheet_id=6,
        format="mixed-doubles",
        players=4,
        stones_used=12,
        brooms_used=4,
        shoes_used=4,
        sliders_used=4,
        grippers_used=4,
    )
    make_sheet(seeded, code="CU7", pebbler=False)
    refused(seeded, "curling_prepared_ice_needs_pebbler", sheet_id=7)
    refused(seeded, "curling_indoor_wind", wind_knots=5)
    refused(seeded, "curling_wind_too_strong", sheet_id=2, wind_knots=21)
    make_training(seeded, code="CU8", houses=2, scoreboard=True, pebbler=True, hacks=True)
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T18:00",
            "2027-03-01T20:30",
            sheet_id=8,
            format="mixed-doubles",
            players=4,
            stones_used=12,
            brooms_used=4,
            shoes_used=4,
            sliders_used=4,
            grippers_used=4,
        )
    assert exc.value.code == "curling_sheet_not_floodlit"
    make_sheet(seeded, code="CU9", stones_available=15)
    refused(seeded, "curling_stones_exceed_sheet", sheet_id=9)
    refused(
        seeded,
        "curling_sheet_too_small",
        players=25,
        purpose="practice",
        referee="",
        ice_prepared=False,
        brooms_used=24,
        shoes_used=24,
        sliders_used=24,
        grippers_used=24,
    )
    assert curling.list_bookings(seeded) == []

    first = book(seeded, sheet_id=2, wind_knots=20)
    assert first["wind_knots"] == 20
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T18:00", "2027-03-01T21:00", sheet_id=2)
    assert exc.value.code == "curling_sheet_occupied"
    second = book(seeded, "2027-03-01T20:00", "2027-03-01T23:00", sheet_id=2)
    assert second["id"] == 2


def test_invoice_deposit_and_report(seeded: sqlite3.Connection) -> None:
    make_sheet(seeded)
    booking = book(seeded, "2027-03-01T17:00", "2027-03-01T19:30")
    assert booking["stone_cents"] == 200
    assert booking["broom_cents"] == 300
    curling.transition_booking(seeded, ACTOR, 1, "completed")
    invoice = curling.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    # 2.5h -> 3 started hours at 4000, 16 stones at 200, 8 brooms
    # at 300, 8 shoes at 400, 8 sliders at 150, 8 grippers at 100,
    # 2 stabilizers at 250, no helmets.
    assert invoice["total_cents"] == 12000 + 3200 + 2400 + 3200 + 1200 + 800 + 500
    with pytest.raises(MoorwiseError) as exc:
        curling.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    assert exc.value.code == "curling_booking_already_invoiced"
    curling.settle_deposit(seeded, ACTOR, 1, "forfeited")
    report = curling.curling_report(seeded)
    assert report["sheets"] == 1
    assert report["sheets_by_kind"] == {"indoor": 1, "outdoor": 0}
    assert report["sheets_by_sheet_size"] == {"championship": 1, "standard": 0, "training": 0}
    assert report["sheets_by_surface"] == {
        "artificial-ice": 1,
        "natural-ice": 0,
        "synthetic-ice": 0,
    }
    assert report["floodlit_sheets"] == 0
    assert report["scoreboard_sheets"] == 1
    assert report["pebbler_sheets"] == 1
    assert report["hacks_sheets"] == 1
    assert report["houses"] == 2
    assert report["stones_available"] == 32
    assert report["players"] == 8
    assert report["stones_used"] == 16
    assert report["brooms_used"] == 8
    assert report["bookings_by_format"] == {
        "four-a-side": 1,
        "mixed-doubles": 0,
        "delivery-practice": 0,
    }
    assert report["bookings_by_purpose"] == {
        "match": 1,
        "practice": 0,
        "coaching": 0,
        "tournament": 0,
    }
    assert report["deposits_forfeited_cents"] == 8000


def test_cancelled_deposit_rules(seeded: sqlite3.Connection) -> None:
    make_sheet(seeded)
    make_training(seeded)
    book(seeded)
    curling.transition_booking(seeded, ACTOR, 1, "cancelled")
    with pytest.raises(MoorwiseError) as exc:
        curling.settle_deposit(seeded, ACTOR, 1, "forfeited")
    assert exc.value.code == "curling_deposit_forfeit_needs_completed"
    curling.settle_deposit(seeded, ACTOR, 1, "returned")
    with pytest.raises(MoorwiseError) as exc:
        curling.settle_deposit(seeded, ACTOR, 1, "returned")
    assert exc.value.code == "curling_deposit_already_settled"
    practice = curling.book_sheet(
        seeded,
        ACTOR,
        sheet_id=2,
        customer_id=1,
        starts_at="2027-03-01T17:00",
        ends_at="2027-03-01T18:00",
        players=2,
        format="delivery-practice",
        purpose="practice",
        houses_used=1,
        game_ends=4,
        stones_used=4,
    )
    assert practice["id"] == 2
    curling.transition_booking(seeded, ACTOR, 2, "completed")
    invoice = curling.invoice_booking(seeded, ACTOR, booking_id=2, due_date="2027-03-15")
    assert invoice["total_cents"] == 4000 + 4 * 200


def test_tournament_and_mixed_doubles(seeded: sqlite3.Connection) -> None:
    make_sheet(seeded)
    make_outdoor(seeded)
    # Tournament: 10 ends x 18 + extra end 18 + 30 breaks = 228 min.
    tourney = book(
        seeded,
        "2027-03-01T17:00",
        "2027-03-01T20:48",
        purpose="tournament",
        level="advanced",
        coach="Cal Coach",
        umpire="Uma Umpire",
        game_ends=10,
        end_minutes=18,
        extra_ends=1,
        draw_shot=True,
    )
    assert tourney["draw_shot"] == 1
    doubles = book(
        seeded,
        "2027-03-01T17:00",
        "2027-03-01T19:20",
        sheet_id=2,
        format="mixed-doubles",
        division="junior",
        coach="Cal Coach",
        youngest_age=12,
        players=4,
        stones_used=12,
        brooms_used=4,
        shoes_used=4,
        sliders_used=4,
        grippers_used=4,
        stabilizers_used=0,
        helmets_used=4,
        wind_knots=20,
    )
    assert doubles["format"] == "mixed-doubles"


def test_sheet_status_guard(seeded: sqlite3.Connection) -> None:
    make_sheet(seeded)
    book(seeded, "2999-03-01T17:00", "2999-03-01T20:00")
    with pytest.raises(MoorwiseError) as exc:
        curling.set_sheet_status(seeded, ACTOR, 1, "maintenance")
    assert exc.value.code == "curling_sheet_has_future_bookings"
    curling.transition_booking(seeded, ACTOR, 1, "cancelled")
    assert curling.set_sheet_status(seeded, ACTOR, 1, "maintenance")["status"] == "maintenance"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2999-03-02T17:00", "2999-03-02T20:00")
    assert exc.value.code == "curling_sheet_not_available"
