import sqlite3

import pytest

from harborlog import ice_stock
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def make_lane(
    conn: sqlite3.Connection,
    code: str = "IS1",
    kind: str = "indoor",
    lane_size: str = "championship",
    surface: str = "artificial-ice",
    capacity: int = 24,
    length_cm: int = 3200,
    width_cm: int = 350,
    ceiling_cm: int = 800,
    targets: int = 2,
    spectator_seats: int = 1000,
    changing_rooms: int = 8,
    floodlit: bool = False,
    scoreboard: bool = True,
    target_markings: bool = True,
    boards: bool = True,
    resurfacer: bool = True,
    stocks_available: int = 36,
    shoe_pairs: int = 24,
    glove_sets: int = 24,
    bib_sets: int = 24,
    measuring_kits: int = 4,
) -> dict[str, object]:
    return ice_stock.create_lane(
        conn,
        ACTOR,
        code=code,
        name="Harbour ice stock lane",
        kind=kind,
        lane_size=lane_size,
        surface=surface,
        capacity=capacity,
        length_cm=length_cm,
        width_cm=width_cm,
        ceiling_cm=ceiling_cm,
        targets=targets,
        spectator_seats=spectator_seats,
        changing_rooms=changing_rooms,
        floodlit=floodlit,
        scoreboard=scoreboard,
        target_markings=target_markings,
        boards=boards,
        resurfacer=resurfacer,
        stocks_available=stocks_available,
        shoe_pairs=shoe_pairs,
        glove_sets=glove_sets,
        bib_sets=bib_sets,
        measuring_kits=measuring_kits,
        hourly_cents=4000,
        deposit_cents=6000,
        stock_cents=500,
        shoe_cents=300,
        glove_cents=200,
        bib_cents=150,
        measuring_kit_cents=800,
    )


def make_standard_lane(conn: sqlite3.Connection, code: str = "IS2") -> dict[str, object]:
    return make_lane(
        conn,
        code=code,
        lane_size="standard",
        surface="asphalt",
        capacity=16,
        length_cm=2800,
        width_cm=270,
        spectator_seats=200,
        resurfacer=False,
        stocks_available=16,
        shoe_pairs=16,
        glove_sets=16,
        bib_sets=16,
    )


def make_training_lane(conn: sqlite3.Connection, code: str = "IS3") -> dict[str, object]:
    return make_lane(
        conn,
        code=code,
        lane_size="training",
        surface="synthetic-ice",
        capacity=12,
        length_cm=2200,
        width_cm=220,
        targets=1,
        spectator_seats=0,
        changing_rooms=2,
        scoreboard=False,
        target_markings=False,
        boards=False,
        resurfacer=False,
        stocks_available=12,
        shoe_pairs=12,
        glove_sets=12,
        bib_sets=12,
        measuring_kits=2,
    )


def make_outdoor_lane(conn: sqlite3.Connection, code: str = "IS4") -> dict[str, object]:
    return make_lane(
        conn, code=code, kind="outdoor", surface="natural-ice", ceiling_cm=0, floodlit=True
    )


def book(
    conn: sqlite3.Connection,
    starts: str,
    ends: str,
    players: int = 8,
    lane_id: int = 1,
    format: str = "team-game",
    purpose: str = "match",
    division: str = "mixed",
    level: str = "all-levels",
    coach: str = "",
    referee: str = "Rae Referee",
    second_referee: str = "",
    youngest_age: int = 0,
    game_ends: int = 6,
    end_minutes: int = 12,
    extra_time_minutes: int = 0,
    tiebreak_end: bool = False,
    throwing_distance_cm: int = 2450,
    lane_prepared: bool = True,
    targets_used: int = 2,
    wind_knots: int = 0,
    stocks_used: int = 8,
    shoes_used: int = 8,
    gloves_used: int = 8,
    bibs_used: int = 8,
    measuring_kits_used: int = 2,
) -> dict[str, object]:
    return ice_stock.book_lane(
        conn,
        ACTOR,
        lane_id=lane_id,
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
        game_ends=game_ends,
        end_minutes=end_minutes,
        extra_time_minutes=extra_time_minutes,
        tiebreak_end=tiebreak_end,
        throwing_distance_cm=throwing_distance_cm,
        lane_prepared=lane_prepared,
        targets_used=targets_used,
        wind_knots=wind_knots,
        stocks_used=stocks_used,
        shoes_used=shoes_used,
        gloves_used=gloves_used,
        bibs_used=bibs_used,
        measuring_kits_used=measuring_kits_used,
    )


def test_lane_crud_and_duplicate_code(seeded: sqlite3.Connection) -> None:
    lane = make_lane(seeded)
    assert lane["kind"] == "indoor"
    assert lane["lane_size"] == "championship"
    assert ice_stock.get_lane(seeded, 1)["code"] == "IS1"
    make_standard_lane(seeded)
    make_training_lane(seeded)
    make_outdoor_lane(seeded)
    assert [r["code"] for r in ice_stock.list_lanes(seeded, kind="outdoor")] == ["IS4"]
    with pytest.raises(MoorwiseError) as exc:
        make_lane(seeded)
    assert exc.value.code == "duplicate_ice_stock_code"


def test_lane_validation(seeded: sqlite3.Connection) -> None:
    cases: list[tuple[dict[str, object], str]] = [
        ({"kind": "covered"}, "invalid_choice"),
        ({"lane_size": "olympic"}, "invalid_choice"),
        ({"surface": "grass"}, "invalid_choice"),
        ({"surface": "natural-ice"}, "ice_stock_natural_ice_needs_outdoor"),
        ({"surface": "synthetic-ice"}, "ice_stock_summer_surface_needs_small_lane"),
        ({"surface": "asphalt"}, "ice_stock_summer_surface_needs_small_lane"),
        ({"capacity": 15}, "invalid_ice_stock_capacity"),
        ({"capacity": 25}, "invalid_ice_stock_capacity"),
        ({"capacity": True}, "invalid_ice_stock_capacity"),
        ({"length_cm": 2999}, "invalid_ice_stock_length_cm"),
        ({"length_cm": 3401}, "invalid_ice_stock_length_cm"),
        ({"width_cm": 299}, "invalid_ice_stock_width_cm"),
        ({"width_cm": 401}, "invalid_ice_stock_width_cm"),
        ({"targets": 1}, "invalid_ice_stock_targets"),
        ({"targets": 3}, "invalid_ice_stock_targets"),
        ({"ceiling_cm": 499}, "invalid_ice_stock_ceiling_cm"),
        ({"ceiling_cm": 1501}, "invalid_ice_stock_ceiling_cm"),
        ({"ceiling_cm": 0}, "invalid_ice_stock_ceiling_cm"),
        ({"floodlit": True}, "ice_stock_indoor_not_floodlit"),
        ({"floodlit": 1}, "invalid_ice_stock_floodlit"),
        ({"spectator_seats": 1001}, "invalid_ice_stock_spectator_seats"),
        ({"changing_rooms": 9}, "invalid_ice_stock_changing_rooms"),
        ({"scoreboard": 1}, "invalid_ice_stock_scoreboard"),
        ({"target_markings": 1}, "invalid_ice_stock_target_markings"),
        ({"boards": False}, "ice_stock_lane_needs_boards"),
        ({"boards": 1}, "invalid_ice_stock_boards"),
        ({"resurfacer": 1}, "invalid_ice_stock_resurfacer"),
        ({"stocks_available": 37}, "invalid_ice_stock_stocks_available"),
        ({"measuring_kits": 5}, "invalid_ice_stock_measuring_kits"),
        ({"shoe_pairs": 25}, "invalid_ice_stock_shoe_pairs"),
        ({"glove_sets": 25}, "invalid_ice_stock_glove_sets"),
        ({"bib_sets": True}, "invalid_ice_stock_bib_sets"),
    ]
    for kwargs, code in cases:
        with pytest.raises(MoorwiseError) as exc:
            make_lane(seeded, **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code, kwargs
    # Asphalt carries no resurfacer; outdoor ceiling and the
    # training shape are held too.
    with pytest.raises(MoorwiseError) as exc:
        make_standard_lane(seeded, code="IS-asphalt")
        make_lane(
            seeded,
            code="IS-asphalt-2",
            lane_size="standard",
            surface="asphalt",
            capacity=16,
            length_cm=2800,
            width_cm=270,
            resurfacer=True,
        )
    assert exc.value.code == "ice_stock_asphalt_needs_no_resurfacer"
    with pytest.raises(MoorwiseError) as exc:
        make_lane(seeded, code="IS-out", kind="outdoor", ceiling_cm=800)
    assert exc.value.code == "invalid_ice_stock_ceiling_cm"
    assert ice_stock.list_lanes(seeded)[0]["code"] == "IS-asphalt"


def test_booking_gates(seeded: sqlite3.Connection) -> None:
    make_lane(seeded)
    cases: list[tuple[dict[str, object], str]] = [
        ({"format": "singles"}, "invalid_choice"),
        ({"purpose": "friendly"}, "invalid_choice"),
        ({"division": "open"}, "invalid_choice"),
        ({"level": "elite"}, "invalid_choice"),
        (
            {"format": "target-practice", "players": 4, "targets_used": 1, "end_minutes": 8},
            "ice_stock_target_practice_not_competitive",
        ),
        ({"purpose": "coaching"}, "ice_stock_coaching_needs_coach"),
        ({"level": "advanced"}, "ice_stock_advanced_needs_coach"),
        ({"referee": ""}, "ice_stock_match_needs_referee"),
        ({"purpose": "tournament"}, "ice_stock_tournament_needs_second_referee"),
        (
            {"purpose": "tournament", "second_referee": "Rae Referee"},
            "ice_stock_second_referee_is_referee",
        ),
        (
            {"purpose": "tournament", "second_referee": "Sue Second", "level": "beginner"},
            "ice_stock_beginner_tournament",
        ),
        ({"players": 7}, "invalid_ice_stock_players"),
        ({"players": True}, "invalid_ice_stock_players"),
        ({"youngest_age": 7}, "ice_stock_too_young"),
        ({"youngest_age": 121}, "invalid_ice_stock_youngest_age"),
        (
            {"youngest_age": 10, "end_minutes": 8, "throwing_distance_cm": 1500},
            "ice_stock_junior_needs_coach",
        ),
        ({"division": "junior"}, "ice_stock_junior_division_age"),
        ({"division": "junior", "youngest_age": 18}, "ice_stock_junior_division_age"),
        ({"division": "masters", "youngest_age": 34}, "ice_stock_masters_division_age"),
        ({"game_ends": 0}, "invalid_ice_stock_game_ends"),
        ({"game_ends": 7}, "invalid_ice_stock_game_ends"),
        ({"game_ends": 5}, "invalid_ice_stock_game_ends"),
        ({"end_minutes": 7}, "invalid_ice_stock_end_minutes"),
        ({"end_minutes": 16}, "invalid_ice_stock_end_minutes"),
        ({"end_minutes": 11}, "invalid_ice_stock_end_minutes"),
        ({"end_minutes": 10}, "invalid_ice_stock_end_minutes"),
        (
            {
                "format": "duo-game",
                "players": 4,
                "stocks_used": 4,
                "shoes_used": 4,
                "gloves_used": 4,
                "bibs_used": 4,
                "throwing_distance_cm": 2000,
            },
            "invalid_ice_stock_end_minutes",
        ),
        (
            {
                "format": "target-practice",
                "purpose": "practice",
                "referee": "",
                "players": 4,
                "stocks_used": 4,
                "shoes_used": 4,
                "gloves_used": 4,
                "bibs_used": 4,
                "targets_used": 1,
                "end_minutes": 10,
                "throwing_distance_cm": 2000,
                "lane_prepared": False,
                "measuring_kits_used": 0,
            },
            "invalid_ice_stock_end_minutes",
        ),
        (
            {
                "youngest_age": 10,
                "coach": "Cal Coach",
                "end_minutes": 10,
                "throwing_distance_cm": 1500,
            },
            "invalid_ice_stock_end_minutes",
        ),
        (
            {"division": "junior", "youngest_age": 16, "throwing_distance_cm": 2000},
            "invalid_ice_stock_end_minutes",
        ),
        ({"extra_time_minutes": 11}, "invalid_ice_stock_extra_time_minutes"),
        ({"extra_time_minutes": 5}, "invalid_ice_stock_extra_time_minutes"),
        ({"extra_time_minutes": 10}, "ice_stock_extra_time_needs_tournament"),
        ({"tiebreak_end": 1}, "invalid_ice_stock_tiebreak_end"),
        ({"tiebreak_end": True}, "ice_stock_tiebreak_end_needs_tournament"),
        (
            {"purpose": "tournament", "second_referee": "Sue Second", "tiebreak_end": True},
            "ice_stock_tiebreak_end_needs_extra_time",
        ),
        ({"throwing_distance_cm": 1499}, "invalid_ice_stock_throwing_distance_cm"),
        ({"throwing_distance_cm": 2451}, "invalid_ice_stock_throwing_distance_cm"),
        ({"throwing_distance_cm": 2200}, "invalid_ice_stock_throwing_distance_cm"),
        ({"throwing_distance_cm": 2000}, "invalid_ice_stock_throwing_distance_cm"),
        (
            {
                "format": "duo-game",
                "players": 4,
                "stocks_used": 4,
                "shoes_used": 4,
                "gloves_used": 4,
                "bibs_used": 4,
                "end_minutes": 10,
            },
            "invalid_ice_stock_throwing_distance_cm",
        ),
        (
            {
                "division": "junior",
                "youngest_age": 16,
                "end_minutes": 10,
                "purpose": "practice",
                "referee": "",
            },
            "invalid_ice_stock_throwing_distance_cm",
        ),
        (
            {
                "youngest_age": 10,
                "coach": "Cal Coach",
                "end_minutes": 8,
                "purpose": "practice",
                "referee": "",
            },
            "invalid_ice_stock_throwing_distance_cm",
        ),
        ({"lane_prepared": False}, "ice_stock_match_needs_prepared_lane"),
        ({"lane_prepared": 1}, "invalid_ice_stock_lane_prepared"),
        ({"targets_used": 0}, "invalid_ice_stock_targets_used"),
        ({"targets_used": 3}, "invalid_ice_stock_targets_used"),
        ({"targets_used": 1}, "invalid_ice_stock_targets_used"),
        ({"wind_knots": 61}, "invalid_ice_stock_wind_knots"),
        ({"measuring_kits_used": 5}, "invalid_ice_stock_measuring_kits_used"),
        ({"measuring_kits_used": 0}, "ice_stock_match_needs_measuring_kit"),
        ({"stocks_used": 9}, "invalid_ice_stock_stocks_used"),
        ({"shoes_used": 9}, "invalid_ice_stock_shoes_used"),
        ({"gloves_used": 9}, "invalid_ice_stock_gloves_used"),
        ({"bibs_used": 9}, "invalid_ice_stock_bibs_used"),
        ({"stocks_used": 7}, "ice_stock_match_needs_stocks"),
        ({"shoes_used": 7}, "ice_stock_match_needs_shoes"),
    ]
    for kwargs, code in cases:
        with pytest.raises(MoorwiseError) as exc:
            book(seeded, "2027-03-01T17:00", "2027-03-01T19:00", **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code, kwargs
    assert ice_stock.list_bookings(seeded) == []


def test_lane_gates_and_window(seeded: sqlite3.Connection) -> None:
    make_lane(seeded)
    make_standard_lane(seeded)
    make_training_lane(seeded)
    # Format held to the lane built.
    for lane_id, kwargs, code in [
        (3, {}, "ice_stock_format_needs_full_lane"),
        (
            1,
            {
                "format": "duo-game",
                "players": 4,
                "stocks_used": 4,
                "shoes_used": 4,
                "gloves_used": 4,
                "bibs_used": 4,
                "end_minutes": 10,
                "throwing_distance_cm": 2000,
            },
            "ice_stock_format_needs_small_lane",
        ),
        (
            2,
            {
                "format": "target-practice",
                "purpose": "practice",
                "referee": "",
                "players": 4,
                "stocks_used": 4,
                "shoes_used": 4,
                "gloves_used": 4,
                "bibs_used": 4,
                "targets_used": 1,
                "end_minutes": 8,
                "throwing_distance_cm": 2000,
                "lane_prepared": False,
                "measuring_kits_used": 0,
            },
            "ice_stock_target_practice_needs_training",
        ),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            book(seeded, "2027-03-01T17:00", "2027-03-01T19:00", lane_id=lane_id, **kwargs)  # type: ignore[arg-type]
        assert exc.value.code == code
    # Capacity, fittings and prepared-lane gates.
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T17:00",
            "2027-03-01T19:00",
            players=25,
            stocks_used=25,
            shoes_used=25,
            gloves_used=25,
            bibs_used=25,
        )
    assert exc.value.code == "ice_stock_lane_too_small"
    for field, kwargs in [
        ("scoreboard", {"scoreboard": False}),
        ("target_markings", {"target_markings": False}),
    ]:
        lane = make_lane(seeded, code=f"IS-fit-{field}", **kwargs)  # type: ignore[arg-type]
        with pytest.raises(MoorwiseError) as exc:
            book(seeded, "2027-03-01T17:00", "2027-03-01T19:00", lane_id=int(lane["id"]))  # type: ignore[arg-type]
        assert exc.value.code == f"ice_stock_match_needs_{field}", field
    lane = make_lane(seeded, code="IS-noresurf", resurfacer=False)
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T19:00", lane_id=int(lane["id"]))  # type: ignore[arg-type]
    assert exc.value.code == "ice_stock_prepared_needs_resurfacer"
    # Duo game on the asphalt standard lane needs no resurfacer.
    duo = book(
        seeded,
        "2027-03-01T17:00",
        "2027-03-01T18:20",
        lane_id=2,
        format="duo-game",
        players=4,
        stocks_used=4,
        shoes_used=4,
        gloves_used=4,
        bibs_used=4,
        end_minutes=10,
        throwing_distance_cm=2000,
        measuring_kits_used=1,
    )
    assert duo["format"] == "duo-game"
    # Targets gate: duo game at the one-target training lane
    # asking for both targets.
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T17:00",
            "2027-03-01T19:00",
            lane_id=3,
            format="duo-game",
            players=4,
            stocks_used=4,
            shoes_used=4,
            gloves_used=4,
            bibs_used=4,
            end_minutes=10,
            throwing_distance_cm=2000,
        )
    assert exc.value.code == "ice_stock_targets_beyond_lane"
    # Inventory gates, one item at a time.
    for field, kwargs in [
        ("stocks", {"stocks_available": 7}),
        ("shoes", {"shoe_pairs": 7}),
        ("gloves", {"glove_sets": 7}),
        ("bibs", {"bib_sets": 7}),
        ("measuring_kits", {"measuring_kits": 1}),
    ]:
        lane = make_lane(seeded, code=f"IS-inv-{field}", **kwargs)  # type: ignore[arg-type]
        with pytest.raises(MoorwiseError) as exc:
            book(seeded, "2027-03-01T17:00", "2027-03-01T19:00", lane_id=int(lane["id"]))  # type: ignore[arg-type]
        assert exc.value.code == f"ice_stock_{field}_exceed_lane", field
    # Indoor wind, wind limit and unlit close.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T19:00", wind_knots=5)
    assert exc.value.code == "ice_stock_indoor_wind"
    unlit = make_lane(
        seeded, code="IS-unlit", kind="outdoor", surface="natural-ice", ceiling_cm=0, floodlit=False
    )
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded, "2027-03-01T17:00", "2027-03-01T19:00", lane_id=int(unlit["id"]), wind_knots=21
        )  # type: ignore[arg-type]
    assert exc.value.code == "ice_stock_wind_too_strong"
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded, "2027-03-01T17:29", "2027-03-01T19:01", lane_id=int(unlit["id"]), wind_knots=20
        )  # type: ignore[arg-type]
    assert exc.value.code == "ice_stock_lane_not_floodlit"
    evening = book(
        seeded, "2027-03-01T17:28", "2027-03-01T19:00", lane_id=int(unlit["id"]), wind_knots=20
    )  # type: ignore[arg-type]
    assert evening["wind_knots"] == 20
    # Window gates: too short, overlap, adjacency, too long,
    # exactly four hours.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:31")
    assert exc.value.code == "ice_stock_window_too_short"
    first = book(seeded, "2027-03-01T17:00", "2027-03-01T18:32")
    assert first["id"] == 3
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:30", "2027-03-01T19:02")
    assert exc.value.code == "ice_stock_lane_occupied"
    adjacent = book(seeded, "2027-03-01T18:32", "2027-03-01T20:04")
    assert adjacent["id"] == 4
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-02T17:00",
            "2027-03-02T21:01",
            purpose="practice",
            referee="",
            lane_prepared=False,
            measuring_kits_used=0,
        )
    assert exc.value.code == "ice_stock_booking_too_long"
    exact = book(
        seeded,
        "2027-03-02T17:00",
        "2027-03-02T21:00",
        purpose="practice",
        referee="",
        lane_prepared=False,
        measuring_kits_used=0,
    )
    assert exact["id"] == 5


def test_invoice_deposit_and_report(seeded: sqlite3.Connection) -> None:
    make_lane(seeded)
    booking = book(
        seeded,
        "2027-03-01T17:00",
        "2027-03-01T18:52",
        purpose="tournament",
        level="advanced",
        coach="Sam Coach",
        second_referee="Sue Second",
        extra_time_minutes=10,
        tiebreak_end=True,
    )
    assert booking["stock_cents"] == 500
    assert booking["measuring_kit_cents"] == 800
    ice_stock.transition_booking(seeded, ACTOR, 1, "completed")
    invoice = ice_stock.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    # 112 minutes bills 2 started hours at 4000, 8 stocks at
    # 500, 8 shoes at 300, 8 gloves at 200, 8 bibs at 150,
    # 2 measuring kits at 800.
    assert invoice["total_cents"] == 8000 + 4000 + 2400 + 1600 + 1200 + 1600
    with pytest.raises(MoorwiseError) as exc:
        ice_stock.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    assert exc.value.code == "ice_stock_booking_already_invoiced"
    ice_stock.settle_deposit(seeded, ACTOR, 1, "forfeited")
    report = ice_stock.ice_stock_report(seeded)
    assert report["lanes"] == 1
    assert report["lanes_by_kind"] == {"indoor": 1, "outdoor": 0}
    assert report["lanes_by_lane_size"] == {
        "championship": 1,
        "standard": 0,
        "training": 0,
    }
    assert report["lanes_by_surface"] == {
        "natural-ice": 0,
        "artificial-ice": 1,
        "synthetic-ice": 0,
        "asphalt": 0,
    }
    assert report["scoreboard_lanes"] == 1
    assert report["target_markings_lanes"] == 1
    assert report["targets"] == 2
    assert report["spectator_seats"] == 1000
    assert report["stocks_available"] == 36
    assert report["measuring_kits"] == 4
    assert report["players"] == 8
    assert report["stocks_used"] == 8
    assert report["measuring_kits_used"] == 2
    assert report["bookings_by_format"] == {
        "team-game": 1,
        "duo-game": 0,
        "target-practice": 0,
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
    assert report["deposits_forfeited_cents"] == 6000


def test_cancelled_deposit_rules(seeded: sqlite3.Connection) -> None:
    make_lane(seeded)
    make_training_lane(seeded)
    book(seeded, "2027-03-01T17:00", "2027-03-01T18:32")
    ice_stock.transition_booking(seeded, ACTOR, 1, "cancelled")
    with pytest.raises(MoorwiseError) as exc:
        ice_stock.settle_deposit(seeded, ACTOR, 1, "forfeited")
    assert exc.value.code == "ice_stock_deposit_forfeit_needs_completed"
    ice_stock.settle_deposit(seeded, ACTOR, 1, "returned")
    with pytest.raises(MoorwiseError) as exc:
        ice_stock.settle_deposit(seeded, ACTOR, 1, "returned")
    assert exc.value.code == "ice_stock_deposit_already_settled"
    # Junior target practice on the training lane invoices
    # hour plus hire.
    booking = ice_stock.book_lane(
        seeded,
        ACTOR,
        lane_id=2,
        customer_id=1,
        starts_at="2027-03-01T17:00",
        ends_at="2027-03-01T18:00",
        players=4,
        format="target-practice",
        purpose="coaching",
        division="junior",
        coach="Sam Coach",
        youngest_age=10,
        game_ends=6,
        end_minutes=8,
        throwing_distance_cm=1500,
        targets_used=1,
        stocks_used=4,
        shoes_used=4,
        gloves_used=4,
        bibs_used=4,
        measuring_kits_used=1,
    )
    assert booking["id"] == 2
    ice_stock.transition_booking(seeded, ACTOR, 2, "completed")
    invoice = ice_stock.invoice_booking(seeded, ACTOR, booking_id=2, due_date="2027-03-15")
    assert invoice["total_cents"] == 4000 + 2000 + 1200 + 800 + 600 + 800


def test_lane_status_guard(seeded: sqlite3.Connection) -> None:
    make_lane(seeded)
    book(seeded, "2999-03-01T17:00", "2999-03-01T18:32")
    with pytest.raises(MoorwiseError) as exc:
        ice_stock.set_lane_status(seeded, ACTOR, 1, "maintenance")
    assert exc.value.code == "ice_stock_lane_has_future_bookings"
    ice_stock.transition_booking(seeded, ACTOR, 1, "cancelled")
    assert ice_stock.set_lane_status(seeded, ACTOR, 1, "maintenance")["status"] == "maintenance"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2999-03-02T17:00", "2999-03-02T18:32")
    assert exc.value.code == "ice_stock_lane_not_available"
