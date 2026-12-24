from __future__ import annotations

import sqlite3

import pytest

from harborlog import rugby
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def make_pitch(
    conn: sqlite3.Connection,
    code: str = "RG1",
    kind: str = "union",
    surface: str = "grass",
    capacity: int = 40,
    length_cm: int = 10000,
    width_cm: int = 7000,
    posts: int = 2,
    changing_rooms: int = 4,
    spectator_seats: int = 500,
    floodlit: bool = True,
    scoreboard: bool = True,
    padded_posts: bool = True,
    balls_available: int = 12,
    bib_sets: int = 40,
    headguards: int = 20,
    mouthguards: int = 40,
    boot_pairs: int = 20,
) -> dict[str, object]:
    return rugby.create_pitch(
        conn,
        ACTOR,
        code=code,
        name="Harbour rugby pitch",
        kind=kind,
        surface=surface,
        capacity=capacity,
        length_cm=length_cm,
        width_cm=width_cm,
        posts=posts,
        changing_rooms=changing_rooms,
        spectator_seats=spectator_seats,
        floodlit=floodlit,
        scoreboard=scoreboard,
        padded_posts=padded_posts,
        balls_available=balls_available,
        bib_sets=bib_sets,
        headguards=headguards,
        mouthguards=mouthguards,
        boot_pairs=boot_pairs,
        hourly_cents=6000,
        deposit_cents=10000,
        ball_cents=300,
        bib_cents=150,
        headguard_cents=500,
        mouthguard_cents=200,
        boot_cents=800,
    )


def make_league_pitch(conn: sqlite3.Connection, code: str = "RG2") -> dict[str, object]:
    return make_pitch(
        conn,
        code=code,
        kind="league",
        surface="hybrid",
        capacity=32,
        length_cm=9600,
        width_cm=6600,
        bib_sets=32,
        mouthguards=32,
    )


def make_sevens_pitch(conn: sqlite3.Connection, code: str = "RG3") -> dict[str, object]:
    return make_pitch(
        conn,
        code=code,
        kind="sevens",
        surface="artificial",
        capacity=20,
        length_cm=7000,
        width_cm=5000,
        posts=1,
        bib_sets=20,
        headguards=20,
        mouthguards=20,
        boot_pairs=20,
    )


def book(
    conn: sqlite3.Connection,
    starts: str,
    ends: str,
    players: int = 30,
    pitch_id: int = 1,
    format: str = "15s",
    purpose: str = "match",
    division: str = "mixed",
    level: str = "intermediate",
    coach: str = "",
    referee: str = "Rae Referee",
    touch_judge: str = "",
    youngest_age: int = 0,
    ball_size: str = "size-5",
    halves: int = 2,
    half_minutes: int = 40,
    scrums: str = "contested",
    lineouts_used: bool = True,
    posts_used: int = 2,
    wind_knots: int = 0,
    balls_used: int = 2,
    bibs_used: int = 30,
    headguards_used: int = 10,
    mouthguards_used: int = 30,
    boots_used: int = 10,
) -> dict[str, object]:
    return rugby.book_pitch(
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
        touch_judge=touch_judge,
        youngest_age=youngest_age,
        ball_size=ball_size,
        halves=halves,
        half_minutes=half_minutes,
        scrums=scrums,
        lineouts_used=lineouts_used,
        posts_used=posts_used,
        wind_knots=wind_knots,
        balls_used=balls_used,
        bibs_used=bibs_used,
        headguards_used=headguards_used,
        mouthguards_used=mouthguards_used,
        boots_used=boots_used,
    )


def test_pitch_crud_and_duplicate_code(seeded: sqlite3.Connection) -> None:
    pitch = make_pitch(seeded)
    assert pitch["kind"] == "union"
    assert pitch["posts"] == 2
    assert pitch["padded_posts"] == 1
    assert rugby.get_pitch(seeded, 1)["code"] == "RG1"
    make_league_pitch(seeded)
    make_sevens_pitch(seeded)
    assert [p["code"] for p in rugby.list_pitches(seeded, kind="league")] == ["RG2"]
    assert [p["code"] for p in rugby.list_pitches(seeded, kind="sevens")] == ["RG3"]
    with pytest.raises(MoorwiseError) as exc:
        make_pitch(seeded)
    assert exc.value.code == "duplicate_rugby_code"


def test_pitch_validation(seeded: sqlite3.Connection) -> None:
    cases: list[tuple[dict[str, object], str]] = [
        ({"kind": "beach"}, "invalid_choice"),
        ({"surface": "sand"}, "invalid_choice"),
        ({"capacity": 29}, "invalid_rugby_capacity"),
        ({"capacity": 47}, "invalid_rugby_capacity"),
        ({"capacity": True}, "invalid_rugby_capacity"),
        ({"length_cm": 9399}, "invalid_rugby_length_cm"),
        ({"length_cm": 10001}, "invalid_rugby_length_cm"),
        ({"width_cm": 6799}, "invalid_rugby_width_cm"),
        ({"width_cm": 7001}, "invalid_rugby_width_cm"),
        ({"posts": 0}, "invalid_rugby_posts"),
        ({"posts": 3}, "invalid_rugby_posts"),
        ({"posts": 1}, "invalid_rugby_posts"),
        ({"changing_rooms": 9}, "invalid_rugby_changing_rooms"),
        ({"spectator_seats": 2001}, "invalid_rugby_spectator_seats"),
        ({"floodlit": 1}, "invalid_rugby_floodlit"),
        ({"scoreboard": 1}, "invalid_rugby_scoreboard"),
        ({"padded_posts": 1}, "invalid_rugby_padded_posts"),
        ({"balls_available": 25}, "invalid_rugby_balls_available"),
        ({"bib_sets": 41}, "invalid_rugby_bib_sets"),
        ({"headguards": 41}, "invalid_rugby_headguards"),
        ({"mouthguards": 41}, "invalid_rugby_mouthguards"),
        ({"boot_pairs": 41}, "invalid_rugby_boot_pairs"),
        (
            {"kind": "league", "capacity": 25, "width_cm": 6600},
            "invalid_rugby_capacity",
        ),
        (
            {"kind": "league", "capacity": 32, "length_cm": 8799, "width_cm": 6600},
            "invalid_rugby_length_cm",
        ),
        (
            {"kind": "league", "capacity": 32, "width_cm": 6701},
            "invalid_rugby_width_cm",
        ),
        (
            {"kind": "league", "capacity": 32, "width_cm": 6600, "posts": 1},
            "invalid_rugby_posts",
        ),
        (
            {"kind": "sevens", "capacity": 29, "length_cm": 7000, "width_cm": 5000},
            "invalid_rugby_capacity",
        ),
        (
            {"kind": "sevens", "capacity": 20, "length_cm": 8001, "width_cm": 5000},
            "invalid_rugby_length_cm",
        ),
        (
            {"kind": "sevens", "capacity": 20, "length_cm": 7000, "width_cm": 6001},
            "invalid_rugby_width_cm",
        ),
    ]
    for overrides, code in cases:
        with pytest.raises(MoorwiseError) as exc:
            make_pitch(seeded, **overrides)  # type: ignore[arg-type]
        assert exc.value.code == code, overrides
    assert rugby.list_pitches(seeded) == []
    # Boundary pitches of each kind are accepted.
    make_pitch(seeded, code="RG9", capacity=46, bib_sets=46, mouthguards=46)
    make_league_pitch(seeded, code="RG8")
    make_sevens_pitch(seeded, code="RG7")


def test_booking_gates(seeded: sqlite3.Connection) -> None:
    make_pitch(seeded)
    make_league_pitch(seeded)
    make_sevens_pitch(seeded)

    def refused(code: str, **overrides: object) -> None:
        with pytest.raises(MoorwiseError) as exc:
            book(seeded, "2027-03-01T17:00", "2027-03-01T19:00", **overrides)  # type: ignore[arg-type]
        assert exc.value.code == code, overrides

    refused("invalid_choice", format="12s")
    refused("invalid_choice", purpose="friendly")
    refused("invalid_choice", division="veterans")
    refused("invalid_choice", level="elite")
    refused("invalid_choice", ball_size="size-6")
    refused("invalid_choice", scrums="passive")
    refused("invalid_rugby_coach", coach="x" * 121)
    refused("invalid_rugby_referee", referee=7)
    refused("invalid_rugby_touch_judge", touch_judge="x" * 121)
    refused("invalid_rugby_lineouts_used", lineouts_used=1)
    refused("rugby_coaching_needs_coach", purpose="coaching")
    refused("rugby_advanced_needs_coach", level="advanced")
    refused("rugby_match_needs_referee", referee="")
    refused("rugby_match_needs_referee", purpose="tournament", referee="")
    refused("rugby_tournament_needs_touch_judge", purpose="tournament")
    refused(
        "rugby_touch_judge_is_referee",
        purpose="tournament",
        touch_judge="Rae Referee",
    )
    refused(
        "rugby_tournament_not_beginner",
        purpose="tournament",
        level="beginner",
        touch_judge="Tess Touch",
        scrums="uncontested",
        lineouts_used=False,
    )
    refused(
        "rugby_touch_no_scrums",
        format="touch",
        players=12,
        half_minutes=20,
        lineouts_used=False,
        posts_used=0,
        bibs_used=12,
        mouthguards_used=12,
    )
    refused(
        "rugby_touch_no_lineouts",
        format="touch",
        players=12,
        half_minutes=20,
        scrums="none",
        posts_used=0,
        bibs_used=12,
        mouthguards_used=12,
    )
    refused(
        "rugby_league_no_lineouts",
        format="13s",
        players=26,
        bibs_used=26,
        mouthguards_used=26,
    )
    refused(
        "rugby_beginner_no_contested_scrums",
        level="beginner",
        lineouts_used=False,
    )
    refused(
        "rugby_contested_scrums_need_official",
        purpose="practice",
        referee="",
    )
    refused("rugby_beginner_no_lineouts", level="beginner", scrums="uncontested")
    refused("invalid_rugby_players", players=29)
    refused("invalid_rugby_players", players=47)
    refused("invalid_rugby_players", players=True)
    refused(
        "invalid_rugby_players",
        format="13s",
        players=25,
        lineouts_used=False,
        bibs_used=25,
        mouthguards_used=25,
    )
    refused("invalid_rugby_youngest_age", youngest_age=121)
    refused("rugby_junior_division_age", division="junior")
    refused("rugby_junior_division_age", division="junior", youngest_age=18)
    refused("rugby_player_too_young", youngest_age=5, ball_size="size-3")
    refused("rugby_junior_needs_size_3_ball", youngest_age=9, ball_size="size-4")
    refused("rugby_youth_needs_size_4_ball", youngest_age=12, ball_size="size-5")
    refused("rugby_youth_needs_size_4_ball", youngest_age=14, ball_size="size-3")
    refused("rugby_senior_needs_size_5_ball", youngest_age=15, ball_size="size-4")
    refused(
        "rugby_junior_needs_coach",
        youngest_age=12,
        ball_size="size-4",
        half_minutes=30,
        scrums="uncontested",
    )
    refused(
        "rugby_junior_no_contested_scrums",
        youngest_age=12,
        ball_size="size-4",
        half_minutes=30,
        coach="Sam Coach",
    )
    refused("invalid_rugby_halves", halves=0)
    refused("invalid_rugby_halves", halves=3)
    refused("invalid_rugby_half_minutes", half_minutes=6)
    refused("invalid_rugby_half_minutes", half_minutes=25)
    refused(
        "invalid_rugby_half_minutes",
        format="7s",
        players=14,
        half_minutes=15,
        bibs_used=14,
        mouthguards_used=14,
    )
    refused(
        "rugby_junior_half_too_long",
        youngest_age=15,
        coach="Sam Coach",
    )
    refused("invalid_rugby_posts_used", posts_used=3)
    refused(
        "invalid_rugby_posts_used",
        format="touch",
        players=12,
        half_minutes=20,
        scrums="none",
        lineouts_used=False,
        posts_used=1,
        bibs_used=12,
        mouthguards_used=12,
    )
    refused("invalid_rugby_posts_used", posts_used=1)
    refused("invalid_rugby_wind_knots", wind_knots=61)
    refused("invalid_rugby_balls_used", balls_used=0)
    refused("invalid_rugby_balls_used", balls_used=13)
    refused("invalid_rugby_bibs_used", bibs_used=31)
    refused("invalid_rugby_headguards_used", headguards_used=31)
    refused("invalid_rugby_mouthguards_used", mouthguards_used=31)
    refused("invalid_rugby_boots_used", boots_used=31)
    # A match window must hold the clock plus breaks: 2x40 + 15.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:00", "2027-03-01T18:30")
    assert exc.value.code == "rugby_window_too_short"
    assert rugby.list_bookings(seeded) == []


def test_booking_pitch_gates(seeded: sqlite3.Connection) -> None:
    make_pitch(seeded)
    make_league_pitch(seeded)
    make_sevens_pitch(seeded)
    make_pitch(
        seeded,
        code="RG4",
        floodlit=False,
        scoreboard=False,
        padded_posts=False,
        balls_available=1,
        bib_sets=1,
        headguards=1,
        mouthguards=1,
        boot_pairs=1,
    )
    make_pitch(seeded, code="RG5", scoreboard=True, padded_posts=False)

    def refused(code: str, **overrides: object) -> None:
        with pytest.raises(MoorwiseError) as exc:
            book(seeded, "2027-03-01T17:00", "2027-03-01T19:00", **overrides)  # type: ignore[arg-type]
        assert exc.value.code == code, overrides

    # Formats are held to the pitch marked for their code.
    refused("rugby_format_not_on_pitch", pitch_id=2)
    refused(
        "rugby_format_not_on_pitch",
        format="13s",
        players=26,
        lineouts_used=False,
        bibs_used=26,
        mouthguards_used=26,
    )
    refused(
        "rugby_posts_exceed_pitch",
        pitch_id=3,
        format="7s",
        players=14,
        half_minutes=10,
        bibs_used=14,
        mouthguards_used=14,
    )
    refused("rugby_match_needs_scoreboard", pitch_id=4)
    refused("rugby_match_needs_padded_posts", pitch_id=5)
    refused("rugby_wind_too_strong", wind_knots=31)
    # An unlit pitch closes at 19:00, across midnight too.
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T18:30",
            "2027-03-01T19:30",
            pitch_id=4,
            purpose="practice",
            referee="",
            scrums="uncontested",
            lineouts_used=False,
            balls_used=1,
            bibs_used=1,
            headguards_used=1,
            mouthguards_used=1,
            boots_used=1,
        )
    assert exc.value.code == "rugby_pitch_not_floodlit"
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-01T23:30",
            "2027-03-02T00:30",
            pitch_id=4,
            purpose="practice",
            referee="",
            scrums="uncontested",
            lineouts_used=False,
            balls_used=1,
            bibs_used=1,
            headguards_used=1,
            mouthguards_used=1,
            boots_used=1,
        )
    assert exc.value.code == "rugby_pitch_not_floodlit"
    for overrides, code in [
        ({"balls_used": 2}, "rugby_balls_exceed_pitch"),
        ({"balls_used": 1, "bibs_used": 2}, "rugby_bibs_exceed_pitch"),
        (
            {"balls_used": 1, "bibs_used": 1, "headguards_used": 2},
            "rugby_headguards_exceed_pitch",
        ),
        (
            {
                "balls_used": 1,
                "bibs_used": 1,
                "headguards_used": 1,
                "mouthguards_used": 2,
            },
            "rugby_mouthguards_exceed_pitch",
        ),
        (
            {
                "balls_used": 1,
                "bibs_used": 1,
                "headguards_used": 1,
                "mouthguards_used": 1,
                "boots_used": 2,
            },
            "rugby_boots_exceed_pitch",
        ),
    ]:
        refused(
            code,
            pitch_id=4,
            purpose="practice",
            referee="",
            scrums="uncontested",
            lineouts_used=False,
            **overrides,
        )
    assert rugby.list_bookings(seeded) == []

    # League 13s at exactly the wind limit, no lineouts.
    booking = book(
        seeded,
        "2027-03-01T17:00",
        "2027-03-01T19:00",
        pitch_id=2,
        players=26,
        format="13s",
        lineouts_used=False,
        wind_knots=30,
        bibs_used=26,
        mouthguards_used=26,
    )
    assert booking["guests"] == 26
    # Sevens on the one-post pitch, practice at one set of posts.
    booking = book(
        seeded,
        "2027-03-01T17:00",
        "2027-03-01T18:00",
        pitch_id=3,
        players=14,
        format="7s",
        purpose="coaching",
        coach="Sam Coach",
        referee="",
        half_minutes=10,
        posts_used=1,
        bibs_used=14,
        mouthguards_used=14,
    )
    assert booking["posts_used"] == 1
    # Touch anywhere, juniors coached with a size-3 ball.
    booking = book(
        seeded,
        "2027-03-01T20:00",
        "2027-03-01T21:00",
        players=12,
        format="touch",
        purpose="coaching",
        division="junior",
        coach="Sam Coach",
        referee="",
        youngest_age=8,
        ball_size="size-3",
        half_minutes=20,
        scrums="none",
        lineouts_used=False,
        posts_used=0,
        bibs_used=12,
        headguards_used=0,
        mouthguards_used=12,
        boots_used=0,
    )
    assert booking["format"] == "touch"
    # An unlit pitch booked to exactly closing time is allowed.
    book(
        seeded,
        "2027-03-01T18:00",
        "2027-03-01T19:00",
        pitch_id=4,
        purpose="practice",
        referee="",
        scrums="uncontested",
        lineouts_used=False,
        balls_used=1,
        bibs_used=1,
        headguards_used=1,
        mouthguards_used=1,
        boots_used=1,
    )


def test_overlap_adjacency_and_max_window(seeded: sqlite3.Connection) -> None:
    make_pitch(seeded)
    # A tournament in exactly 105 minutes, advanced and coached.
    book(
        seeded,
        "2027-03-01T17:00",
        "2027-03-01T18:45",
        purpose="tournament",
        level="advanced",
        coach="Sam Coach",
        touch_judge="Tess Touch",
        youngest_age=16,
        half_minutes=40,
    )
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T17:30", "2027-03-01T19:30")
    assert exc.value.code == "rugby_pitch_occupied"
    # Adjacent window does not clash; exactly 95 minutes holds a match.
    book(seeded, "2027-03-01T18:45", "2027-03-01T20:20")
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-02T17:00", "2027-03-02T22:01")
    assert exc.value.code == "rugby_booking_too_long"
    # Exactly five hours is allowed.
    book(seeded, "2027-03-02T17:00", "2027-03-02T22:00")


def test_invoice_deposit_and_report(seeded: sqlite3.Connection) -> None:
    make_pitch(seeded)
    booking = book(seeded, "2027-03-01T17:00", "2027-03-01T18:40")
    assert booking["ball_cents"] == 300
    assert booking["bib_cents"] == 150
    assert booking["headguard_cents"] == 500
    assert booking["mouthguard_cents"] == 200
    assert booking["boot_cents"] == 800
    rugby.transition_booking(seeded, ACTOR, 1, "completed")
    invoice = rugby.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    # 100 minutes bills 2 started hours at 6000, 2 balls at 300,
    # 30 bibs at 150, 10 headguards at 500, 30 mouthguards at 200,
    # 10 boot pairs at 800.
    assert invoice["total_cents"] == 12000 + 600 + 4500 + 5000 + 6000 + 8000
    with pytest.raises(MoorwiseError) as exc:
        rugby.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    assert exc.value.code == "rugby_booking_already_invoiced"
    rugby.settle_deposit(seeded, ACTOR, 1, "forfeited")
    report = rugby.rugby_report(seeded)
    assert report["pitches"] == 1
    assert report["pitches_by_kind"] == {"union": 1, "league": 0, "sevens": 0}
    assert report["pitches_by_surface"] == {"grass": 1, "hybrid": 0, "artificial": 0}
    assert report["floodlit_pitches"] == 1
    assert report["scoreboard_pitches"] == 1
    assert report["padded_post_pitches"] == 1
    assert report["posts"] == 2
    assert report["changing_rooms"] == 4
    assert report["spectator_seats"] == 500
    assert report["balls_available"] == 12
    assert report["bib_sets"] == 40
    assert report["headguards"] == 20
    assert report["mouthguards"] == 40
    assert report["boot_pairs"] == 20
    assert report["players"] == 30
    assert report["balls_used"] == 2
    assert report["bibs_used"] == 30
    assert report["headguards_used"] == 10
    assert report["mouthguards_used"] == 30
    assert report["boots_used"] == 10
    assert report["bookings_by_format"] == {
        "15s": 1,
        "13s": 0,
        "10s": 0,
        "7s": 0,
        "touch": 0,
    }
    assert report["bookings_by_purpose"] == {
        "match": 1,
        "practice": 0,
        "coaching": 0,
        "tournament": 0,
    }
    assert report["bookings_by_division"] == {
        "men": 0,
        "women": 0,
        "mixed": 1,
        "junior": 0,
    }
    assert report["bookings_by_level"] == {
        "beginner": 0,
        "intermediate": 1,
        "advanced": 0,
        "all-levels": 0,
    }
    assert report["bookings_by_ball_size"] == {"size-3": 0, "size-4": 0, "size-5": 1}
    assert report["bookings_by_scrums"] == {
        "contested": 1,
        "uncontested": 0,
        "none": 0,
    }
    assert report["deposits_forfeited_cents"] == 10000


def test_cancelled_deposit_rules(seeded: sqlite3.Connection) -> None:
    make_pitch(seeded)
    book(seeded, "2027-03-01T17:00", "2027-03-01T18:40")
    rugby.transition_booking(seeded, ACTOR, 1, "cancelled")
    with pytest.raises(MoorwiseError) as exc:
        rugby.settle_deposit(seeded, ACTOR, 1, "forfeited")
    assert exc.value.code == "rugby_deposit_forfeit_needs_completed"
    rugby.settle_deposit(seeded, ACTOR, 1, "returned")
    with pytest.raises(MoorwiseError) as exc:
        rugby.settle_deposit(seeded, ACTOR, 1, "returned")
    assert exc.value.code == "rugby_deposit_already_settled"
    # The cancelled window is free again; hire-free touch practice
    # invoices as the hour plus its one ball.
    booking = rugby.book_pitch(
        seeded,
        ACTOR,
        pitch_id=1,
        customer_id=1,
        starts_at="2027-03-01T17:00",
        ends_at="2027-03-01T18:00",
        players=10,
        format="touch",
        purpose="practice",
        half_minutes=20,
        scrums="none",
        lineouts_used=False,
        posts_used=0,
        balls_used=1,
    )
    assert booking["id"] == 2
    rugby.transition_booking(seeded, ACTOR, 2, "completed")
    invoice = rugby.invoice_booking(seeded, ACTOR, booking_id=2, due_date="2027-03-15")
    assert invoice["total_cents"] == 6000 + 300


def test_pitch_status_guard(seeded: sqlite3.Connection) -> None:
    make_pitch(seeded)
    book(seeded, "2999-03-01T17:00", "2999-03-01T18:40")
    with pytest.raises(MoorwiseError) as exc:
        rugby.set_pitch_status(seeded, ACTOR, 1, "maintenance")
    assert exc.value.code == "rugby_pitch_has_future_bookings"
    rugby.transition_booking(seeded, ACTOR, 1, "cancelled")
    assert rugby.set_pitch_status(seeded, ACTOR, 1, "maintenance")["status"] == "maintenance"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2999-03-02T17:00", "2999-03-02T18:40")
    assert exc.value.code == "rugby_pitch_not_available"
