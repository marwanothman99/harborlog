from __future__ import annotations

import sqlite3

import pytest

from harborlog import australian_football
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def make_oval(
    conn: sqlite3.Connection,
    code: str = "AF1",
    kind: str = "full",
    surface: str = "grass",
    capacity: int = 44,
    length_cm: int = 16000,
    width_cm: int = 13000,
    post_sets: int = 2,
    changing_rooms: int = 4,
    spectator_seats: int = 2000,
    floodlit: bool = True,
    scoreboard: bool = True,
    padded_posts: bool = True,
    siren: bool = True,
    interchange_benches: int = 2,
    balls_available: int = 12,
    bib_sets: int = 44,
    mouthguards: int = 44,
    boot_pairs: int = 22,
    headgear_sets: int = 44,
) -> dict[str, object]:
    return australian_football.create_oval(
        conn,
        ACTOR,
        code=code,
        name="Harbour australian football oval",
        kind=kind,
        surface=surface,
        capacity=capacity,
        length_cm=length_cm,
        width_cm=width_cm,
        post_sets=post_sets,
        changing_rooms=changing_rooms,
        spectator_seats=spectator_seats,
        floodlit=floodlit,
        scoreboard=scoreboard,
        padded_posts=padded_posts,
        siren=siren,
        interchange_benches=interchange_benches,
        balls_available=balls_available,
        bib_sets=bib_sets,
        mouthguards=mouthguards,
        boot_pairs=boot_pairs,
        headgear_sets=headgear_sets,
        hourly_cents=6000,
        deposit_cents=12000,
        ball_cents=300,
        bib_cents=150,
        mouthguard_cents=200,
        boot_cents=800,
        headgear_cents=500,
    )


def make_reduced_oval(conn: sqlite3.Connection, code: str = "AF2") -> dict[str, object]:
    return make_oval(
        conn,
        code=code,
        kind="reduced",
        surface="hybrid",
        capacity=36,
        length_cm=12000,
        width_cm=10000,
        bib_sets=36,
        mouthguards=36,
        headgear_sets=36,
    )


def make_training_oval(conn: sqlite3.Connection, code: str = "AF3") -> dict[str, object]:
    return make_oval(
        conn,
        code=code,
        kind="training",
        surface="artificial",
        capacity=24,
        length_cm=10000,
        width_cm=7500,
        post_sets=1,
        bib_sets=24,
        mouthguards=24,
        boot_pairs=24,
        headgear_sets=24,
    )


def book(
    conn: sqlite3.Connection,
    starts: str,
    ends: str,
    players: int = 36,
    oval_id: int = 1,
    format: str = "18-a-side",
    purpose: str = "match",
    division: str = "mixed",
    level: str = "intermediate",
    coach: str = "",
    field_umpire: str = "Fran Field",
    boundary_umpire: str = "",
    goal_umpire: str = "",
    timekeeper: str = "",
    youngest_age: int = 0,
    contact: str = "modified",
    restart: str = "centre-bounce",
    ball_size: str = "size-5",
    quarters: int = 4,
    quarter_minutes: int = 20,
    extra_time_minutes: int = 0,
    send_off: bool = False,
    mercy_rule_points: int = 0,
    post_sets_used: int = 2,
    wind_knots: int = 0,
    balls_used: int = 2,
    bibs_used: int = 36,
    mouthguards_used: int = 36,
    boots_used: int = 10,
    headgear_used: int = 12,
) -> dict[str, object]:
    return australian_football.book_oval(
        conn,
        ACTOR,
        oval_id=oval_id,
        customer_id=1,
        starts_at=starts,
        ends_at=ends,
        players=players,
        format=format,
        purpose=purpose,
        division=division,
        level=level,
        coach=coach,
        field_umpire=field_umpire,
        boundary_umpire=boundary_umpire,
        goal_umpire=goal_umpire,
        timekeeper=timekeeper,
        youngest_age=youngest_age,
        contact=contact,
        restart=restart,
        ball_size=ball_size,
        quarters=quarters,
        quarter_minutes=quarter_minutes,
        extra_time_minutes=extra_time_minutes,
        send_off=send_off,
        mercy_rule_points=mercy_rule_points,
        post_sets_used=post_sets_used,
        wind_knots=wind_knots,
        balls_used=balls_used,
        bibs_used=bibs_used,
        mouthguards_used=mouthguards_used,
        boots_used=boots_used,
        headgear_used=headgear_used,
    )


def test_oval_crud_and_duplicate_code(seeded: sqlite3.Connection) -> None:
    oval = make_oval(seeded)
    assert oval["kind"] == "full"
    assert oval["post_sets"] == 2
    assert oval["siren"] == 1
    assert australian_football.get_oval(seeded, 1)["code"] == "AF1"
    make_reduced_oval(seeded)
    make_training_oval(seeded)
    assert [o["code"] for o in australian_football.list_ovals(seeded, kind="reduced")] == ["AF2"]
    assert [o["code"] for o in australian_football.list_ovals(seeded, kind="training")] == ["AF3"]
    with pytest.raises(MoorwiseError) as exc:
        make_oval(seeded)
    assert exc.value.code == "duplicate_australian_football_code"


def test_oval_validation(seeded: sqlite3.Connection) -> None:
    cases: list[tuple[dict[str, object], str]] = [
        ({"kind": "beach"}, "invalid_choice"),
        ({"surface": "sand"}, "invalid_choice"),
        ({"capacity": 35}, "invalid_australian_football_capacity"),
        ({"capacity": 49}, "invalid_australian_football_capacity"),
        ({"capacity": True}, "invalid_australian_football_capacity"),
        ({"length_cm": 13499}, "invalid_australian_football_length_cm"),
        ({"length_cm": 18501}, "invalid_australian_football_length_cm"),
        ({"width_cm": 10999}, "invalid_australian_football_width_cm"),
        ({"width_cm": 15501}, "invalid_australian_football_width_cm"),
        ({"post_sets": 0}, "invalid_australian_football_post_sets"),
        ({"post_sets": 3}, "invalid_australian_football_post_sets"),
        ({"post_sets": 1}, "invalid_australian_football_post_sets"),
        ({"changing_rooms": 9}, "invalid_australian_football_changing_rooms"),
        ({"spectator_seats": 5001}, "invalid_australian_football_spectator_seats"),
        ({"floodlit": 1}, "invalid_australian_football_floodlit"),
        ({"scoreboard": 1}, "invalid_australian_football_scoreboard"),
        ({"padded_posts": 1}, "invalid_australian_football_padded_posts"),
        ({"siren": 1}, "invalid_australian_football_siren"),
        ({"interchange_benches": 3}, "invalid_australian_football_interchange_benches"),
        ({"balls_available": 25}, "invalid_australian_football_balls_available"),
        ({"bib_sets": 45}, "invalid_australian_football_bib_sets"),
        ({"mouthguards": 45}, "invalid_australian_football_mouthguards"),
        ({"boot_pairs": 45}, "invalid_australian_football_boot_pairs"),
        ({"headgear_sets": 45}, "invalid_australian_football_headgear_sets"),
        (
            {"kind": "reduced", "capacity": 27, "length_cm": 12000, "width_cm": 10000},
            "invalid_australian_football_capacity",
        ),
        (
            {"kind": "reduced", "capacity": 36, "length_cm": 10999, "width_cm": 10000},
            "invalid_australian_football_length_cm",
        ),
        (
            {"kind": "reduced", "capacity": 36, "length_cm": 12000, "width_cm": 10901},
            "invalid_australian_football_width_cm",
        ),
        (
            {
                "kind": "reduced",
                "capacity": 36,
                "length_cm": 12000,
                "width_cm": 10000,
                "post_sets": 1,
            },
            "invalid_australian_football_post_sets",
        ),
        (
            {"kind": "training", "capacity": 31, "length_cm": 10000, "width_cm": 7500},
            "invalid_australian_football_capacity",
        ),
        (
            {"kind": "training", "capacity": 24, "length_cm": 10901, "width_cm": 7500},
            "invalid_australian_football_length_cm",
        ),
        (
            {"kind": "training", "capacity": 24, "length_cm": 10000, "width_cm": 8401},
            "invalid_australian_football_width_cm",
        ),
    ]
    for overrides, code in cases:
        with pytest.raises(MoorwiseError) as exc:
            make_oval(seeded, **overrides)  # type: ignore[arg-type]
        assert exc.value.code == code, overrides
    assert australian_football.list_ovals(seeded) == []
    make_oval(seeded, code="AF9", capacity=48, bib_sets=48, mouthguards=48, headgear_sets=48)
    make_reduced_oval(seeded, code="AF8")
    make_training_oval(seeded, code="AF7")


def test_booking_gates(seeded: sqlite3.Connection) -> None:
    make_oval(seeded)
    make_reduced_oval(seeded)
    make_training_oval(seeded)

    def refused(code: str, **overrides: object) -> None:
        with pytest.raises(MoorwiseError) as exc:
            book(seeded, "2027-03-01T17:00", "2027-03-01T19:00", **overrides)  # type: ignore[arg-type]
        assert exc.value.code == code, overrides

    refused("invalid_choice", format="15-a-side")
    refused("invalid_choice", purpose="friendly")
    refused("invalid_choice", division="veterans")
    refused("invalid_choice", level="elite")
    refused("invalid_choice", contact="rough")
    refused("invalid_choice", restart="kick-in")
    refused("invalid_choice", ball_size="size-6")
    refused("invalid_australian_football_coach", coach="x" * 121)
    refused("invalid_australian_football_field_umpire", field_umpire=7)
    refused("invalid_australian_football_boundary_umpire", boundary_umpire="x" * 121)
    refused("invalid_australian_football_goal_umpire", goal_umpire=7)
    refused("invalid_australian_football_timekeeper", timekeeper="x" * 121)
    refused("invalid_australian_football_send_off", send_off=1)
    refused("australian_football_coaching_needs_coach", purpose="coaching", restart="throw-up")
    refused("australian_football_advanced_needs_coach", level="advanced")
    refused("australian_football_match_needs_field_umpire", field_umpire="")
    refused(
        "australian_football_match_needs_field_umpire",
        purpose="tournament",
        field_umpire="",
    )
    refused("australian_football_tournament_needs_boundary_umpire", purpose="tournament")
    refused(
        "australian_football_tournament_needs_goal_umpire",
        purpose="tournament",
        boundary_umpire="Bea Boundary",
    )
    refused(
        "australian_football_boundary_umpire_is_field_umpire",
        purpose="tournament",
        boundary_umpire="Fran Field",
        goal_umpire="Gail Goal",
    )
    refused(
        "australian_football_goal_umpire_is_field_umpire",
        purpose="tournament",
        boundary_umpire="Bea Boundary",
        goal_umpire="Fran Field",
    )
    refused(
        "australian_football_goal_umpire_is_boundary_umpire",
        purpose="tournament",
        boundary_umpire="Bea Boundary",
        goal_umpire="Bea Boundary",
    )
    refused(
        "australian_football_tournament_not_beginner",
        purpose="tournament",
        level="beginner",
        boundary_umpire="Bea Boundary",
        goal_umpire="Gail Goal",
    )
    refused(
        "australian_football_tournament_format",
        purpose="tournament",
        format="12-a-side",
        players=24,
        quarter_minutes=15,
        boundary_umpire="Bea Boundary",
        goal_umpire="Gail Goal",
        bibs_used=24,
        mouthguards_used=24,
    )
    refused(
        "australian_football_nine_a_side_contact",
        format="9-a-side",
        players=18,
        quarter_minutes=12,
        contact="full-contact",
        bibs_used=18,
        mouthguards_used=18,
    )
    refused(
        "australian_football_beginner_no_full_contact",
        level="beginner",
        contact="full-contact",
    )
    refused(
        "australian_football_centre_bounce_competitive",
        purpose="practice",
        field_umpire="",
    )
    refused(
        "australian_football_send_off_competitive",
        purpose="practice",
        field_umpire="",
        restart="throw-up",
        send_off=True,
        timekeeper="Tim Timekeeper",
    )
    refused("australian_football_send_off_needs_timekeeper", send_off=True)
    refused("invalid_australian_football_players", players=35)
    refused("invalid_australian_football_players", players=49)
    refused("invalid_australian_football_players", players=True)
    refused(
        "invalid_australian_football_players",
        format="16-a-side",
        players=31,
        quarter_minutes=18,
        bibs_used=31,
        mouthguards_used=31,
    )
    refused("invalid_australian_football_youngest_age", youngest_age=121)
    refused("australian_football_junior_division_age", division="junior")
    refused("australian_football_junior_division_age", division="junior", youngest_age=18)
    refused("australian_football_player_too_young", youngest_age=5, ball_size="size-2")
    refused(
        "australian_football_full_contact_age",
        youngest_age=13,
        ball_size="size-4",
        contact="full-contact",
        coach="Sam Coach",
        quarter_minutes=18,
    )
    refused(
        "australian_football_youth_needs_size_2_ball",
        youngest_age=8,
        ball_size="size-3",
        coach="Sam Coach",
        quarter_minutes=12,
        format="9-a-side",
        players=18,
        bibs_used=18,
        mouthguards_used=18,
    )
    refused(
        "australian_football_junior_needs_size_3_ball",
        youngest_age=11,
        ball_size="size-4",
        coach="Sam Coach",
        quarter_minutes=12,
        format="9-a-side",
        players=18,
        bibs_used=18,
        mouthguards_used=18,
    )
    refused("australian_football_youth_needs_size_4_ball", youngest_age=12, ball_size="size-5")
    refused("australian_football_youth_needs_size_4_ball", youngest_age=15, ball_size="size-3")
    refused("australian_football_women_needs_size_4_ball", division="women")
    refused(
        "australian_football_senior_needs_size_5_ball",
        youngest_age=16,
        ball_size="size-4",
    )
    refused(
        "australian_football_junior_needs_coach",
        youngest_age=11,
        ball_size="size-3",
        format="9-a-side",
        players=18,
        quarter_minutes=12,
        bibs_used=18,
        mouthguards_used=18,
    )
    refused("invalid_australian_football_quarters", quarters=0)
    refused("invalid_australian_football_quarters", quarters=3)
    refused("invalid_australian_football_quarter_minutes", quarter_minutes=9)
    refused("invalid_australian_football_quarter_minutes", quarter_minutes=15)
    refused(
        "invalid_australian_football_quarter_minutes",
        format="9-a-side",
        players=18,
        quarter_minutes=15,
        bibs_used=18,
        mouthguards_used=18,
    )
    refused(
        "australian_football_junior_quarter_too_long",
        youngest_age=13,
        ball_size="size-4",
        coach="Sam Coach",
    )
    refused(
        "australian_football_youth_quarter_too_long",
        youngest_age=11,
        ball_size="size-3",
        coach="Sam Coach",
        format="12-a-side",
        players=24,
        quarter_minutes=15,
        bibs_used=24,
        mouthguards_used=24,
    )
    refused("invalid_australian_football_extra_time_minutes", extra_time_minutes=11)
    refused("invalid_australian_football_extra_time_minutes", extra_time_minutes=7)
    refused("australian_football_extra_time_tournament", extra_time_minutes=5)
    refused("invalid_australian_football_mercy_rule_points", mercy_rule_points=121)
    refused("invalid_australian_football_mercy_rule_points", mercy_rule_points=30)
    refused("australian_football_mercy_rule_junior", mercy_rule_points=60)
    refused(
        "australian_football_mercy_rule_competitive",
        purpose="practice",
        division="junior",
        youngest_age=15,
        ball_size="size-4",
        field_umpire="",
        restart="throw-up",
        mercy_rule_points=60,
        quarter_minutes=18,
    )
    refused("invalid_australian_football_post_sets_used", post_sets_used=3)
    refused("invalid_australian_football_post_sets_used", post_sets_used=1)
    refused("invalid_australian_football_wind_knots", wind_knots=61)
    refused("invalid_australian_football_balls_used", balls_used=0)
    refused("invalid_australian_football_balls_used", balls_used=13)
    refused("invalid_australian_football_bibs_used", bibs_used=37)
    refused("invalid_australian_football_mouthguards_used", mouthguards_used=37)
    refused("invalid_australian_football_boots_used", boots_used=37)
    refused("invalid_australian_football_headgear_used", headgear_used=37)
    refused("australian_football_mouthguards_for_all", mouthguards_used=35)
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:00")
    assert exc.value.code == "australian_football_window_too_short"
    assert australian_football.list_bookings(seeded) == []


def test_booking_oval_gates(seeded: sqlite3.Connection) -> None:
    make_oval(seeded)
    make_reduced_oval(seeded)
    make_training_oval(seeded)
    make_oval(
        seeded,
        code="AF4",
        floodlit=False,
        scoreboard=False,
        padded_posts=False,
        siren=False,
        balls_available=1,
        bib_sets=1,
        mouthguards=1,
        boot_pairs=1,
        headgear_sets=1,
    )
    make_oval(seeded, code="AF5", scoreboard=False)
    make_oval(seeded, code="AF6", siren=False)
    make_oval(
        seeded,
        code="AF7",
        kind="training",
        capacity=30,
        length_cm=10900,
        width_cm=8400,
        post_sets=2,
        bib_sets=30,
        mouthguards=30,
        headgear_sets=30,
    )

    def refused(code: str, **overrides: object) -> None:
        with pytest.raises(MoorwiseError) as exc:
            book(seeded, "2027-03-01T17:00", "2027-03-01T19:00", **overrides)  # type: ignore[arg-type]
        assert exc.value.code == code, overrides

    refused("australian_football_format_not_on_oval", oval_id=2)
    refused(
        "australian_football_centre_bounce_oval",
        oval_id=7,
        format="12-a-side",
        players=24,
        quarter_minutes=15,
        bibs_used=24,
        mouthguards_used=24,
    )
    refused(
        "australian_football_post_sets_exceed_oval",
        oval_id=3,
        format="9-a-side",
        players=18,
        purpose="coaching",
        coach="Sam Coach",
        field_umpire="",
        restart="throw-up",
        quarter_minutes=12,
        bibs_used=18,
        mouthguards_used=18,
    )
    refused("australian_football_match_needs_padded_posts", oval_id=4)
    refused(
        "australian_football_tournament_needs_scoreboard",
        oval_id=5,
        purpose="tournament",
        boundary_umpire="Bea Boundary",
        goal_umpire="Gail Goal",
    )
    refused(
        "australian_football_tournament_needs_siren",
        oval_id=6,
        purpose="tournament",
        boundary_umpire="Bea Boundary",
        goal_umpire="Gail Goal",
    )
    refused("australian_football_wind_too_strong", wind_knots=31)
    for starts, ends in [
        ("2027-03-01T18:30", "2027-03-01T19:30"),
        ("2027-03-01T23:30", "2027-03-02T00:30"),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            book(
                seeded,
                starts,
                ends,
                oval_id=4,
                purpose="practice",
                field_umpire="",
                restart="throw-up",
                balls_used=1,
                bibs_used=1,
                mouthguards_used=1,
                boots_used=1,
                headgear_used=1,
            )
        assert exc.value.code == "australian_football_oval_not_floodlit"
    for overrides, code in [
        ({"balls_used": 2}, "australian_football_balls_exceed_oval"),
        ({"balls_used": 1, "bibs_used": 2}, "australian_football_bibs_exceed_oval"),
        (
            {"balls_used": 1, "bibs_used": 1, "mouthguards_used": 2},
            "australian_football_mouthguards_exceed_oval",
        ),
        (
            {
                "balls_used": 1,
                "bibs_used": 1,
                "mouthguards_used": 1,
                "boots_used": 2,
            },
            "australian_football_boots_exceed_oval",
        ),
        (
            {
                "balls_used": 1,
                "bibs_used": 1,
                "mouthguards_used": 1,
                "boots_used": 1,
                "headgear_used": 2,
            },
            "australian_football_headgear_exceed_oval",
        ),
    ]:
        refused(
            code,
            oval_id=4,
            purpose="practice",
            field_umpire="",
            restart="throw-up",
            **overrides,
        )
    assert australian_football.list_bookings(seeded) == []

    # 16-a-side on the reduced oval at exactly the wind limit, women's
    # size-4 ball, send-off timed, full contact from sixteen.
    booking = book(
        seeded,
        "2027-03-01T17:00",
        "2027-03-01T19:00",
        oval_id=2,
        players=32,
        format="16-a-side",
        division="women",
        youngest_age=16,
        ball_size="size-4",
        contact="full-contact",
        quarter_minutes=18,
        send_off=True,
        timekeeper="Tim Timekeeper",
        wind_knots=30,
        bibs_used=32,
        mouthguards_used=32,
    )
    assert booking["guests"] == 32
    # 9-a-side junior coaching at one post set on the training oval,
    # mercy rule declared, size-3 ball.
    booking = book(
        seeded,
        "2027-03-01T17:00",
        "2027-03-01T18:00",
        oval_id=3,
        players=18,
        format="9-a-side",
        purpose="coaching",
        division="junior",
        coach="Sam Coach",
        field_umpire="",
        youngest_age=10,
        contact="non-contact",
        restart="ball-up",
        ball_size="size-3",
        quarter_minutes=12,
        post_sets_used=1,
        bibs_used=18,
        mouthguards_used=18,
    )
    assert booking["post_sets_used"] == 1
    # A junior match with a mercy rule on the training oval.
    booking = book(
        seeded,
        "2027-03-01T18:00",
        "2027-03-01T19:30",
        oval_id=7,
        players=24,
        format="12-a-side",
        division="junior",
        coach="Sam Coach",
        youngest_age=15,
        ball_size="size-4",
        restart="throw-up",
        quarter_minutes=15,
        mercy_rule_points=90,
        bibs_used=24,
        mouthguards_used=24,
    )
    assert booking["mercy_rule_points"] == 90
    # An unlit oval booked to exactly closing time is allowed.
    book(
        seeded,
        "2027-03-01T18:00",
        "2027-03-01T19:00",
        oval_id=4,
        purpose="practice",
        field_umpire="",
        restart="throw-up",
        balls_used=1,
        bibs_used=1,
        mouthguards_used=1,
        boots_used=1,
        headgear_used=1,
    )


def test_overlap_adjacency_and_max_window(seeded: sqlite3.Connection) -> None:
    make_oval(seeded)
    # A tournament with extra time in exactly 120 minutes, advanced,
    # coached, send-off declared.
    book(
        seeded,
        "2027-03-01T17:00",
        "2027-03-01T19:00",
        purpose="tournament",
        level="advanced",
        coach="Sam Coach",
        boundary_umpire="Bea Boundary",
        goal_umpire="Gail Goal",
        timekeeper="Tim Timekeeper",
        youngest_age=16,
        contact="full-contact",
        extra_time_minutes=10,
        send_off=True,
    )
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:30", "2027-03-01T19:30")
    assert exc.value.code == "australian_football_oval_occupied"
    book(seeded, "2027-03-01T19:00", "2027-03-01T20:45")
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-02T17:00", "2027-03-02T22:01")
    assert exc.value.code == "australian_football_booking_too_long"
    book(seeded, "2027-03-02T17:00", "2027-03-02T22:00")


def test_invoice_deposit_and_report(seeded: sqlite3.Connection) -> None:
    make_oval(seeded)
    booking = book(seeded, "2027-03-01T17:00", "2027-03-01T18:45")
    assert booking["ball_cents"] == 300
    assert booking["bib_cents"] == 150
    assert booking["mouthguard_cents"] == 200
    assert booking["boot_cents"] == 800
    assert booking["headgear_cents"] == 500
    australian_football.transition_booking(seeded, ACTOR, 1, "completed")
    invoice = australian_football.invoice_booking(
        seeded, ACTOR, booking_id=1, due_date="2027-03-15"
    )
    # 105 minutes bills 2 started hours at 6000, 2 balls at 300,
    # 36 bibs at 150, 36 mouthguards at 200, 10 boot pairs at 800,
    # 12 headgear sets at 500.
    assert invoice["total_cents"] == 12000 + 600 + 5400 + 7200 + 8000 + 6000
    with pytest.raises(MoorwiseError) as exc:
        australian_football.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    assert exc.value.code == "australian_football_booking_already_invoiced"
    australian_football.settle_deposit(seeded, ACTOR, 1, "forfeited")
    report = australian_football.australian_football_report(seeded)
    assert report["ovals"] == 1
    assert report["bookings_by_format"] == {
        "18-a-side": 1,
        "16-a-side": 0,
        "12-a-side": 0,
        "9-a-side": 0,
    }
    assert report["deposits_forfeited_cents"] == 12000


def test_cancelled_deposit_and_hire_free_invoice(seeded: sqlite3.Connection) -> None:
    make_training_oval(seeded)
    book(
        seeded,
        "2027-03-01T17:00",
        "2027-03-01T18:00",
        players=18,
        format="9-a-side",
        purpose="practice",
        field_umpire="",
        contact="non-contact",
        restart="throw-up",
        quarter_minutes=12,
        post_sets_used=1,
        balls_used=1,
        bibs_used=0,
        mouthguards_used=0,
        boots_used=0,
        headgear_used=0,
    )
    australian_football.transition_booking(seeded, ACTOR, 1, "cancelled")
    with pytest.raises(MoorwiseError) as exc:
        australian_football.settle_deposit(seeded, ACTOR, 1, "forfeited")
    assert exc.value.code == "australian_football_deposit_forfeit_needs_completed"
    australian_football.settle_deposit(seeded, ACTOR, 1, "returned")
    book(
        seeded,
        "2027-03-01T18:00",
        "2027-03-01T19:00",
        players=18,
        format="9-a-side",
        purpose="practice",
        field_umpire="",
        contact="non-contact",
        restart="throw-up",
        quarter_minutes=12,
        post_sets_used=1,
        balls_used=1,
        bibs_used=0,
        mouthguards_used=0,
        boots_used=0,
        headgear_used=0,
    )
    australian_football.transition_booking(seeded, ACTOR, 2, "completed")
    invoice = australian_football.invoice_booking(
        seeded, ACTOR, booking_id=2, due_date="2027-03-15"
    )
    assert invoice["total_cents"] == 6000 + 300


def test_oval_status_guard(seeded: sqlite3.Connection) -> None:
    make_oval(seeded)
    book(seeded, "2999-03-01T17:00", "2999-03-01T19:00")
    with pytest.raises(MoorwiseError) as exc:
        australian_football.set_oval_status(seeded, ACTOR, 1, "maintenance")
    assert exc.value.code == "australian_football_oval_has_future_bookings"
    australian_football.transition_booking(seeded, ACTOR, 1, "cancelled")
    oval = australian_football.set_oval_status(seeded, ACTOR, 1, "maintenance")
    assert oval["status"] == "maintenance"
