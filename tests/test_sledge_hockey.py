import sqlite3

import pytest

from harborlog import sledge_hockey
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def make_rink(conn: sqlite3.Connection, code: str = "SH1", **over: object) -> dict[str, object]:
    args: dict[str, object] = {
        "name": "Harbour sledge hockey rink",
        "kind": "indoor",
        "rink_size": "championship",
        "surface": "artificial-ice",
        "capacity": 36,
        "length_cm": 6000,
        "width_cm": 3000,
        "ceiling_cm": 900,
        "goals": 2,
        "spectator_seats": 3000,
        "changing_rooms": 4,
        "accessible_changing_rooms": 2,
        "penalty_boxes": 2,
        "floodlit": False,
        "scoreboard": True,
        "goal_nets": True,
        "boards": True,
        "glass": True,
        "accessible_benches": True,
        "resurfacer": True,
        "pucks_available": 36,
        "sledge_sets": 36,
        "stick_pair_sets": 36,
        "helmet_sets": 36,
        "glove_sets": 36,
        "pad_sets": 36,
        "keeper_kits": 4,
        "hourly_cents": 5000,
        "deposit_cents": 10000,
        "puck_cents": 150,
        "sledge_cents": 900,
        "stick_pair_cents": 600,
        "helmet_cents": 500,
        "glove_cents": 400,
        "pad_cents": 600,
        "keeper_kit_cents": 1500,
    }
    args.update(over)
    return sledge_hockey.create_rink(conn, ACTOR, code=code, **args)  # type: ignore[arg-type]


def make_outdoor(conn: sqlite3.Connection, code: str = "SH2", **over: object) -> dict[str, object]:
    args: dict[str, object] = {
        "kind": "outdoor",
        "rink_size": "standard",
        "surface": "natural-ice",
        "capacity": 30,
        "length_cm": 5000,
        "width_cm": 2400,
        "ceiling_cm": 0,
        "spectator_seats": 500,
        "changing_rooms": 2,
        "accessible_changing_rooms": 1,
        "floodlit": True,
        "pucks_available": 24,
        "sledge_sets": 30,
        "stick_pair_sets": 30,
        "helmet_sets": 30,
        "glove_sets": 30,
        "pad_sets": 30,
        "keeper_kits": 2,
    }
    args.update(over)
    return make_rink(conn, code=code, **args)


def make_training(conn: sqlite3.Connection, code: str = "SH3", **over: object) -> dict[str, object]:
    args: dict[str, object] = {
        "kind": "outdoor",
        "rink_size": "training",
        "surface": "synthetic-ice",
        "capacity": 22,
        "length_cm": 4000,
        "width_cm": 2000,
        "ceiling_cm": 0,
        "goals": 1,
        "spectator_seats": 0,
        "changing_rooms": 0,
        "accessible_changing_rooms": 0,
        "penalty_boxes": 0,
        "floodlit": False,
        "scoreboard": False,
        "goal_nets": False,
        "boards": False,
        "glass": False,
        "accessible_benches": False,
        "resurfacer": False,
        "pucks_available": 12,
        "sledge_sets": 22,
        "stick_pair_sets": 22,
        "helmet_sets": 22,
        "glove_sets": 22,
        "pad_sets": 22,
        "keeper_kits": 2,
    }
    args.update(over)
    return make_rink(conn, code=code, **args)


def book(conn: sqlite3.Connection, starts: str, ends: str, **over: object) -> dict[str, object]:
    args: dict[str, object] = {
        "rink_id": 1,
        "customer_id": 1,
        "starts_at": starts,
        "ends_at": ends,
        "players": 24,
        "format": "six-a-side",
        "purpose": "match",
        "division": "open",
        "level": "all-levels",
        "coach": "",
        "referee": "Rob Referee",
        "linesman": "",
        "youngest_age": 0,
        "periods": 3,
        "period_minutes": 15,
        "overtime_minutes": 0,
        "penalty_shootout": False,
        "ice_resurfaced": True,
        "goals_used": 2,
        "wind_knots": 0,
        "pucks_used": 6,
        "sledges_used": 24,
        "stick_pairs_used": 24,
        "helmets_used": 24,
        "gloves_used": 24,
        "pads_used": 12,
        "keeper_kits_used": 2,
    }
    args.update(over)
    return sledge_hockey.book_rink(conn, ACTOR, **args)  # type: ignore[arg-type]


def test_rink_crud_and_duplicate_code(seeded: sqlite3.Connection) -> None:
    rink = make_rink(seeded)
    assert rink["kind"] == "indoor"
    assert rink["accessible_benches"] == 1
    assert sledge_hockey.get_rink(seeded, 1)["code"] == "SH1"
    make_outdoor(seeded)
    assert [r["code"] for r in sledge_hockey.list_rinks(seeded, kind="outdoor")] == ["SH2"]
    with pytest.raises(MoorwiseError) as exc:
        make_rink(seeded)
    assert exc.value.code == "duplicate_sledge_hockey_code"


def test_rink_validation(seeded: sqlite3.Connection) -> None:
    outdoor = {
        "kind": "outdoor",
        "rink_size": "standard",
        "surface": "natural-ice",
        "capacity": 30,
        "length_cm": 5000,
        "width_cm": 2400,
        "ceiling_cm": 0,
        "floodlit": True,
        "sledge_sets": 30,
        "stick_pair_sets": 30,
        "helmet_sets": 30,
        "glove_sets": 30,
        "pad_sets": 30,
    }
    training = {
        "kind": "outdoor",
        "rink_size": "training",
        "surface": "synthetic-ice",
        "capacity": 22,
        "length_cm": 4000,
        "width_cm": 2000,
        "ceiling_cm": 0,
        "boards": False,
        "glass": False,
        "sledge_sets": 22,
        "stick_pair_sets": 22,
        "helmet_sets": 22,
        "glove_sets": 22,
        "pad_sets": 22,
    }
    for kwargs, code in [
        ({"kind": "beach"}, "invalid_choice"),
        ({"rink_size": "olympic"}, "invalid_choice"),
        ({"surface": "grass"}, "invalid_choice"),
        ({"surface": "natural-ice"}, "sledge_hockey_natural_ice_needs_outdoor"),
        ({"surface": "synthetic-ice"}, "sledge_hockey_synthetic_ice_needs_small_rink"),
        ({"capacity": 23}, "invalid_sledge_hockey_capacity"),
        ({"capacity": 37}, "invalid_sledge_hockey_capacity"),
        ({**outdoor, "capacity": 31}, "invalid_sledge_hockey_capacity"),
        ({**training, "capacity": 9}, "invalid_sledge_hockey_capacity"),
        ({"length_cm": 5599}, "invalid_sledge_hockey_length_cm"),
        ({"length_cm": 6101}, "invalid_sledge_hockey_length_cm"),
        ({**outdoor, "length_cm": 5501}, "invalid_sledge_hockey_length_cm"),
        ({**training, "length_cm": 4401}, "invalid_sledge_hockey_length_cm"),
        ({"width_cm": 2599}, "invalid_sledge_hockey_width_cm"),
        ({"width_cm": 3001}, "invalid_sledge_hockey_width_cm"),
        ({**outdoor, "width_cm": 2501}, "invalid_sledge_hockey_width_cm"),
        ({**training, "width_cm": 2101}, "invalid_sledge_hockey_width_cm"),
        ({"goals": 0}, "invalid_sledge_hockey_goals"),
        ({"goals": 3}, "invalid_sledge_hockey_goals"),
        ({"goals": 1}, "invalid_sledge_hockey_goals"),
        ({**outdoor, "goals": 1}, "invalid_sledge_hockey_goals"),
        ({**outdoor, "ceiling_cm": 100}, "invalid_sledge_hockey_ceiling_cm"),
        ({"ceiling_cm": 599}, "invalid_sledge_hockey_ceiling_cm"),
        ({"ceiling_cm": 1501}, "invalid_sledge_hockey_ceiling_cm"),
        ({"spectator_seats": 3001}, "invalid_sledge_hockey_spectator_seats"),
        ({"changing_rooms": 9}, "invalid_sledge_hockey_changing_rooms"),
        (
            {"accessible_changing_rooms": 9},
            "invalid_sledge_hockey_accessible_changing_rooms",
        ),
        (
            {"changing_rooms": 1, "accessible_changing_rooms": 2},
            "sledge_hockey_accessible_changing_rooms_exceed_rink",
        ),
        ({"penalty_boxes": 3}, "invalid_sledge_hockey_penalty_boxes"),
        ({"pucks_available": 37}, "invalid_sledge_hockey_pucks_available"),
        ({"keeper_kits": 5}, "invalid_sledge_hockey_keeper_kits"),
        ({"floodlit": True}, "sledge_hockey_indoor_not_floodlit"),
        ({"scoreboard": 1}, "invalid_sledge_hockey_scoreboard"),
        ({"accessible_benches": "yes"}, "invalid_sledge_hockey_accessible_benches"),
        ({"boards": False, "glass": False}, "sledge_hockey_rink_needs_boards"),
        ({**outdoor, "boards": False, "glass": False}, "sledge_hockey_rink_needs_boards"),
        ({**training, "glass": True}, "sledge_hockey_glass_needs_boards"),
        ({"sledge_sets": 37}, "invalid_sledge_hockey_sledge_sets"),
        ({"stick_pair_sets": 37}, "invalid_sledge_hockey_stick_pair_sets"),
        ({"helmet_sets": -1}, "invalid_sledge_hockey_helmet_sets"),
        ({"glove_sets": 37}, "invalid_sledge_hockey_glove_sets"),
        ({"pad_sets": 37}, "invalid_sledge_hockey_pad_sets"),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            make_rink(seeded, **kwargs)
        assert exc.value.code == code, kwargs
    assert sledge_hockey.list_rinks(seeded) == []


def test_booking_gates(seeded: sqlite3.Connection) -> None:
    make_rink(seeded)
    start, end = "2027-03-01T17:00", "2027-03-01T19:00"
    for kwargs, code in [
        ({"format": "five-a-side"}, "invalid_choice"),
        ({"purpose": "friendly"}, "invalid_choice"),
        ({"division": "seniors"}, "invalid_choice"),
        ({"level": "elite"}, "invalid_choice"),
        ({"coach": 3}, "invalid_sledge_hockey_coach"),
        ({"referee": "x" * 121}, "invalid_sledge_hockey_referee"),
        ({"linesman": 3}, "invalid_sledge_hockey_linesman"),
        ({"penalty_shootout": 1}, "invalid_sledge_hockey_penalty_shootout"),
        ({"ice_resurfaced": "yes"}, "invalid_sledge_hockey_ice_resurfaced"),
        (
            {"format": "goalie-practice", "goals_used": 1},
            "sledge_hockey_goalie_practice_not_competitive",
        ),
        ({"purpose": "coaching"}, "sledge_hockey_coaching_needs_coach"),
        ({"level": "advanced"}, "sledge_hockey_advanced_needs_coach"),
        ({"referee": ""}, "sledge_hockey_match_needs_referee"),
        ({"purpose": "tournament"}, "sledge_hockey_tournament_needs_linesman"),
        (
            {"purpose": "tournament", "linesman": "Rob Referee"},
            "sledge_hockey_linesman_is_referee",
        ),
        (
            {"purpose": "tournament", "linesman": "Lou Linesman", "level": "beginner"},
            "sledge_hockey_beginner_tournament",
        ),
        ({"players": 11}, "invalid_sledge_hockey_players"),
        (
            {"format": "three-on-three", "players": 19, "period_minutes": 12},
            "invalid_sledge_hockey_players",
        ),
        ({"youngest_age": 5}, "sledge_hockey_too_young"),
        ({"youngest_age": 11}, "sledge_hockey_junior_needs_coach"),
        ({"division": "junior"}, "sledge_hockey_junior_division_age"),
        ({"division": "junior", "youngest_age": 18}, "sledge_hockey_junior_division_age"),
        ({"division": "masters", "youngest_age": 34}, "sledge_hockey_masters_division_age"),
        ({"periods": 2}, "invalid_sledge_hockey_periods"),
        ({"period_minutes": 20}, "invalid_sledge_hockey_period_minutes"),
        ({"period_minutes": 12}, "invalid_sledge_hockey_period_minutes"),
        (
            {
                "format": "three-on-three",
                "players": 12,
                "sledges_used": 12,
                "stick_pairs_used": 12,
                "helmets_used": 12,
                "gloves_used": 12,
            },
            "invalid_sledge_hockey_period_minutes",
        ),
        (
            {"division": "junior", "youngest_age": 14, "coach": "Kim Coach"},
            "invalid_sledge_hockey_period_minutes",
        ),
        (
            {"division": "junior", "youngest_age": 11, "coach": "Kim Coach", "period_minutes": 12},
            "invalid_sledge_hockey_period_minutes",
        ),
        ({"overtime_minutes": 5}, "sledge_hockey_overtime_needs_tournament"),
        (
            {"purpose": "tournament", "linesman": "Lou Linesman", "penalty_shootout": True},
            "sledge_hockey_shootout_needs_overtime",
        ),
        ({"ice_resurfaced": False}, "sledge_hockey_match_needs_resurfaced_ice"),
        ({"goals_used": 0}, "invalid_sledge_hockey_goals_used"),
        ({"goals_used": 1}, "invalid_sledge_hockey_goals_used"),
        ({"wind_knots": 61}, "invalid_sledge_hockey_wind_knots"),
        ({"pucks_used": 0}, "invalid_sledge_hockey_pucks_used"),
        ({"pucks_used": 25}, "invalid_sledge_hockey_pucks_used"),
        ({"pucks_used": 2}, "sledge_hockey_match_needs_pucks"),
        ({"keeper_kits_used": 5}, "invalid_sledge_hockey_keeper_kits_used"),
        ({"keeper_kits_used": 1}, "sledge_hockey_match_needs_keeper_kits"),
        ({"sledges_used": 25}, "invalid_sledge_hockey_sledges_used"),
        ({"stick_pairs_used": 25}, "invalid_sledge_hockey_stick_pairs_used"),
        ({"helmets_used": 25}, "invalid_sledge_hockey_helmets_used"),
        ({"gloves_used": 25}, "invalid_sledge_hockey_gloves_used"),
        ({"pads_used": 25}, "invalid_sledge_hockey_pads_used"),
        ({"sledges_used": 23}, "sledge_hockey_match_needs_sledges"),
        ({"stick_pairs_used": 23}, "sledge_hockey_match_needs_stick_pairs"),
        ({"helmets_used": 23}, "sledge_hockey_match_needs_helmets"),
        (
            {"purpose": "practice", "referee": "", "youngest_age": 14, "helmets_used": 23},
            "sledge_hockey_junior_needs_helmets",
        ),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            book(seeded, start, end, **kwargs)
        assert exc.value.code == code, kwargs
    assert sledge_hockey.list_bookings(seeded) == []
    # Window too short for 3x15 plus breaks, and over the 4-hour cap.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, start, "2027-03-01T18:00")
    assert exc.value.code == "sledge_hockey_window_too_short"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, start, "2027-03-01T21:01")
    assert exc.value.code == "sledge_hockey_booking_too_long"


def test_booking_rink_gates(seeded: sqlite3.Connection) -> None:
    make_rink(seeded)
    make_outdoor(seeded)
    make_training(seeded)
    start, end = "2027-03-01T17:00", "2027-03-01T19:00"
    for kwargs, code in [
        ({"rink_id": 3}, "sledge_hockey_format_needs_full_ice"),
        (
            {
                "format": "three-on-three",
                "players": 12,
                "period_minutes": 12,
                "sledges_used": 12,
                "stick_pairs_used": 12,
                "helmets_used": 12,
                "gloves_used": 12,
            },
            "sledge_hockey_three_on_three_needs_small_ice",
        ),
        (
            {
                "players": 37,
                "sledges_used": 37,
                "stick_pairs_used": 37,
                "helmets_used": 37,
                "gloves_used": 37,
            },
            "sledge_hockey_rink_too_small",
        ),
        (
            {
                "rink_id": 3,
                "format": "goalie-practice",
                "purpose": "practice",
                "referee": "",
                "players": 4,
                "period_minutes": 12,
                "goals_used": 2,
                "sledges_used": 4,
                "stick_pairs_used": 4,
                "helmets_used": 4,
                "gloves_used": 4,
                "pads_used": 0,
                "keeper_kits_used": 1,
                "ice_resurfaced": False,
            },
            "invalid_sledge_hockey_goals_used",
        ),
        ({"wind_knots": 5}, "sledge_hockey_indoor_wind"),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            book(seeded, start, end, **kwargs)
        assert exc.value.code == code, kwargs
    # Goals beyond a one-goal training rink, asked as practice at two goals
    # is refused by the format gate first, so use three-on-three there.
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            start,
            end,
            rink_id=3,
            format="three-on-three",
            players=12,
            period_minutes=12,
            sledges_used=12,
            stick_pairs_used=12,
            helmets_used=12,
            gloves_used=12,
            pads_used=0,
        )
    assert exc.value.code == "sledge_hockey_goals_beyond_rink"
    # Fittings: scoreboard, goal nets, accessible benches, changing room.
    make_rink(seeded, code="SH4", scoreboard=False)
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, start, end, rink_id=4)
    assert exc.value.code == "sledge_hockey_match_needs_scoreboard"
    make_rink(seeded, code="SH5", goal_nets=False)
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, start, end, rink_id=5)
    assert exc.value.code == "sledge_hockey_match_needs_goal_nets"
    make_rink(seeded, code="SH6", accessible_benches=False)
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, start, end, rink_id=6)
    assert exc.value.code == "sledge_hockey_match_needs_accessible_benches"
    make_rink(seeded, code="SH7", accessible_changing_rooms=0)
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, start, end, rink_id=7)
    assert exc.value.code == "sledge_hockey_match_needs_accessible_changing_room"
    make_rink(seeded, code="SH8", resurfacer=False)
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, start, end, rink_id=8)
    assert exc.value.code == "sledge_hockey_resurfaced_needs_resurfacer"
    # Outdoor wind limit and unlit close.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, start, end, rink_id=2, wind_knots=26)
    assert exc.value.code == "sledge_hockey_wind_too_strong"
    make_training(seeded, code="SH9", goals=2)
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T17:00",
            "2027-03-01T19:30",
            rink_id=9,
            format="three-on-three",
            purpose="practice",
            referee="",
            players=12,
            period_minutes=12,
            sledges_used=12,
            stick_pairs_used=12,
            helmets_used=12,
            gloves_used=12,
            pads_used=0,
            keeper_kits_used=0,
            ice_resurfaced=False,
        )
    assert exc.value.code == "sledge_hockey_rink_not_floodlit"
    # Inventory beyond the rink.
    make_rink(seeded, code="SH10", sledge_sets=10)
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, start, end, rink_id=10)
    assert exc.value.code == "sledge_hockey_sledges_exceed_rink"
    assert sledge_hockey.list_bookings(seeded) == []


def test_invoice_deposit_and_report(seeded: sqlite3.Connection) -> None:
    make_rink(seeded)
    booking = book(seeded, "2027-03-01T17:00", "2027-03-01T19:00")
    assert booking["status"] == "booked"
    assert booking["deposit_status"] == "held"
    # Overlap refused, adjacent allowed.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T18:00", "2027-03-01T20:00")
    assert exc.value.code == "sledge_hockey_rink_occupied"
    adjacent = book(seeded, "2027-03-01T19:00", "2027-03-01T21:00")
    sledge_hockey.transition_booking(seeded, ACTOR, int(adjacent["id"]), "cancelled")
    returned = sledge_hockey.settle_deposit(seeded, ACTOR, int(adjacent["id"]), "returned")
    assert returned["deposit_status"] == "returned"
    done = sledge_hockey.transition_booking(seeded, ACTOR, int(booking["id"]), "completed")
    assert done["status"] == "completed"
    invoice = sledge_hockey.invoice_booking(
        seeded, ACTOR, booking_id=int(booking["id"]), due_date="2027-03-15"
    )
    # 2h x 5000 + 6 pucks x 150 + 24 sledges x 900 + 24 stick pairs x 600
    # + 24 helmets x 500 + 24 gloves x 400 + 12 pads x 600 + 2 kits x 1500.
    assert invoice["total_cents"] == 78700
    with pytest.raises(MoorwiseError) as exc:
        sledge_hockey.invoice_booking(
            seeded, ACTOR, booking_id=int(booking["id"]), due_date="2027-03-15"
        )
    assert exc.value.code == "sledge_hockey_booking_already_invoiced"
    forfeited = sledge_hockey.settle_deposit(seeded, ACTOR, int(booking["id"]), "forfeited")
    assert forfeited["deposit_status"] == "forfeited"
    with pytest.raises(MoorwiseError) as exc:
        sledge_hockey.settle_deposit(seeded, ACTOR, int(booking["id"]), "returned")
    assert exc.value.code == "sledge_hockey_deposit_already_settled"
    report = sledge_hockey.sledge_hockey_report(seeded)
    assert report["rinks"] == 1
    assert report["accessible_benches_rinks"] == 1
    assert report["sledges_used"] == 24
    assert report["bookings_by_format"]["six-a-side"] == 1
    assert report["deposits_forfeited_cents"] == 10000


def test_cancelled_deposit_and_hire_free_invoice(seeded: sqlite3.Connection) -> None:
    make_training(seeded)
    practice = book(
        seeded,
        "2027-03-01T10:00",
        "2027-03-01T11:00",
        rink_id=1,
        format="goalie-practice",
        purpose="practice",
        referee="",
        players=2,
        period_minutes=12,
        goals_used=1,
        pucks_used=1,
        sledges_used=0,
        stick_pairs_used=0,
        helmets_used=0,
        gloves_used=0,
        pads_used=0,
        keeper_kits_used=1,
        ice_resurfaced=False,
    )
    sledge_hockey.transition_booking(seeded, ACTOR, int(practice["id"]), "completed")
    invoice = sledge_hockey.invoice_booking(
        seeded, ACTOR, booking_id=int(practice["id"]), due_date="2027-03-15"
    )
    assert invoice["total_cents"] == 5000 + 150 + 1500
    cancelled = book(
        seeded,
        "2027-03-01T12:00",
        "2027-03-01T13:00",
        rink_id=1,
        format="goalie-practice",
        purpose="practice",
        referee="",
        players=2,
        period_minutes=12,
        goals_used=1,
        pucks_used=1,
        sledges_used=0,
        stick_pairs_used=0,
        helmets_used=0,
        gloves_used=0,
        pads_used=0,
        keeper_kits_used=0,
        ice_resurfaced=False,
    )
    sledge_hockey.transition_booking(seeded, ACTOR, int(cancelled["id"]), "cancelled")
    with pytest.raises(MoorwiseError) as exc:
        sledge_hockey.settle_deposit(seeded, ACTOR, int(cancelled["id"]), "forfeited")
    assert exc.value.code == "sledge_hockey_deposit_forfeit_needs_completed"


def test_tournament_and_three_on_three(seeded: sqlite3.Connection) -> None:
    make_rink(seeded)
    make_outdoor(seeded)
    tournament = book(
        seeded,
        "2027-03-01T17:00",
        "2027-03-01T19:00",
        purpose="tournament",
        level="advanced",
        coach="Kim Coach",
        linesman="Lou Linesman",
        overtime_minutes=10,
        penalty_shootout=True,
        division="women",
    )
    assert tournament["purpose"] == "tournament"
    three = book(
        seeded,
        "2027-03-02T17:00",
        "2027-03-02T18:30",
        rink_id=2,
        format="three-on-three",
        players=12,
        period_minutes=12,
        wind_knots=25,
        sledges_used=12,
        stick_pairs_used=12,
        helmets_used=12,
        gloves_used=12,
        pads_used=6,
    )
    assert three["format"] == "three-on-three"
    junior = book(
        seeded,
        "2027-03-03T17:00",
        "2027-03-03T18:30",
        division="junior",
        youngest_age=11,
        coach="Kim Coach",
        period_minutes=10,
    )
    assert junior["division"] == "junior"


def test_rink_status_guard(seeded: sqlite3.Connection) -> None:
    make_rink(seeded)
    book(seeded, "2027-03-01T17:00", "2027-03-01T19:00")
    with pytest.raises(MoorwiseError) as exc:
        sledge_hockey.set_rink_status(seeded, ACTOR, 1, "closed")
    assert exc.value.code == "sledge_hockey_rink_has_future_bookings"
    assert sledge_hockey.set_rink_status(seeded, ACTOR, 1, "available")["status"] == "available"
