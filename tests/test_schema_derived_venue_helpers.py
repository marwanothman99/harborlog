"""Direct tests for the schema-derived venue helpers.

Schema-derived create/book fields, the generalised match guards,
the sport-choice binding, CLI option defaults, storage creation
from locals and declared amounts.
"""

import argparse
import sqlite3

import pytest

from harborlog import (
    bandy,
    broomball,
    cli_common,
    figure_skating,
    lockers,
    validate,
    venue_bookings,
    venue_spec,
)
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def test_derived_fields_pick_schema_columns(seeded: sqlite3.Connection) -> None:
    values = {
        "clean_kind": "outdoor",
        "clean_surface": "natural-ice",
        "length_cm": 9000,
        "width_cm": 6000,
        "ceiling_cm": 0,
        "goals": 2,
        "spectator_seats": 10,
        "changing_rooms": 2,
        "penalty_boxes": 1,
        "floodlit": True,
        "scoreboard": False,
        "goal_nets": True,
        "boards": True,
        "resurfacer": False,
        "balls_available": 4,
        "stick_sets": 10,
        "helmet_sets": 10,
        "bib_sets": 10,
        "skate_pairs": 10,
        "keeper_kits": 2,
        "ball_cents": 100,
        "stick_cents": 100,
        "helmet_cents": 100,
        "bib_cents": 100,
        "skate_cents": 100,
        "keeper_kit_cents": 100,
        "code": "B1",
        "name": "North rink",
        "capacity": 40,
        "hourly_cents": 5000,
        "deposit_cents": 1000,
    }
    picked = venue_spec.derived_fields(seeded, "bandy_rinks", values, booking=False)
    assert picked["kind"] == "outdoor"
    assert picked["surface"] == "natural-ice"
    assert "code" not in picked
    assert "capacity" not in picked
    declared = venue_spec.derived_fields(
        seeded, "bandy_rinks", values, "kind:clean_kind goals", booking=False
    )
    assert declared == {"kind": "outdoor", "goals": 2}
    with pytest.raises(ValueError, match="no derived fields"):
        venue_spec.derived_fields(seeded, "customers", values, booking=False)
    with pytest.raises(TypeError):
        venue_spec.derived_fields(seeded, "bandy_rinks", {"clean_kind": "outdoor"}, booking=False)


def test_require_window_breaks_and_purposes() -> None:
    venue = bandy._VENUE
    base = {
        "clean_purpose": "tournament",
        "starts_at": "2027-01-01T10:00",
        "ends_at": "2027-01-01T11:00",
    }
    venue.require_window(base, 30, "30-minute bandy")
    with pytest.raises(MoorwiseError) as exc:
        venue.require_window(base, 31, "31-minute bandy")
    assert exc.value.code == "bandy_window_too_short"
    skating = figure_skating._VENUE
    gala = {
        "clean_purpose": "championship",
        "starts_at": "2027-01-01T10:00",
        "ends_at": "2027-01-01T11:00",
    }
    with pytest.raises(MoorwiseError) as exc:
        skating.require_window(
            gala, 31, "31-minute figure skating", purposes=figure_skating.COMPETITIVE
        )
    assert exc.value.code == "figure_skating_window_too_short"


def test_require_officials_from_tokens() -> None:
    venue = figure_skating._VENUE
    values = {
        "clean_purpose": "championship",
        "clean_referee": "Rae",
        "clean_judge": "Jo",
        "clean_specialist": "Sue",
        "clean_controller": "Kim",
        "clean_operator": "Ola",
    }
    declared = "referee goal_judge technical_specialist technical_controller music_operator"
    venue.require_officials_from(values, declared, purposes=figure_skating.COMPETITIVE)
    values["clean_judge"] = "rae"
    with pytest.raises(MoorwiseError) as exc:
        venue.require_officials_from(values, declared, purposes=figure_skating.COMPETITIVE)
    assert exc.value.code == "figure_skating_goal_judge_is_referee"
    values["clean_judge"] = ""
    with pytest.raises(MoorwiseError) as exc:
        venue.require_officials_from(values, declared, purposes=figure_skating.COMPETITIVE)
    assert exc.value.code == "figure_skating_competition_needs_goal_judge"


def test_generalised_match_guards() -> None:
    venue = figure_skating._VENUE
    rink = {
        "code": "F1",
        "rink_size": "standard",
        "boards": 1,
        "music_system": 1,
        "judging_stand": 1,
        "resurfacer": 1,
        "scoreboard": 0,
        "goals": 2,
    }
    with pytest.raises(MoorwiseError) as exc:
        venue.require_fittings(
            rink,
            "championship",
            "boards music_system judging_stand resurfacer",
            tournament="scoreboard",
            purposes=figure_skating.COMPETITIVE,
            top_purpose="championship",
        )
    assert exc.value.code == "figure_skating_championship_needs_scoreboard"
    with pytest.raises(MoorwiseError) as exc:
        venue.require_player_equipment(
            "competition",
            4,
            {"skates_used": 3},
            purposes=figure_skating.COMPETITIVE,
            noun="skater",
            skates="needs skates",
        )
    assert exc.value.code == "figure_skating_competition_needs_skates"
    with pytest.raises(MoorwiseError) as exc:
        venue.require_resurfaced_ice(
            "competition", False, purposes=figure_skating.COMPETITIVE, verb="skated"
        )
    assert exc.value.code == "figure_skating_competition_needs_resurfaced_ice"
    with pytest.raises(MoorwiseError) as exc:
        venue.require_tournament_level(
            "championship",
            "beginner",
            code="beginner_championship",
            top="championship",
            noun="skating",
        )
    assert exc.value.code == "figure_skating_beginner_championship"
    with pytest.raises(MoorwiseError) as exc:
        venue.require_music(
            "competition", "", purposes=figure_skating.COMPETITIVE, tail="skates to cleared music"
        )
    assert exc.value.code == "figure_skating_competition_needs_music"
    with pytest.raises(MoorwiseError) as exc:
        venue.require_carried(rink, {"goals_used": 3}, "goals")
    assert exc.value.code == "figure_skating_goals_beyond_rink"
    with pytest.raises(MoorwiseError) as exc:
        venue.require_carried(rink, {"goals_used": 3}, "goals", exceed=True)
    assert exc.value.code == "figure_skating_goals_exceed_rink"
    with pytest.raises(MoorwiseError) as exc:
        venue.require_championship_venue(rink, "championship", "standard")
    assert exc.value.code == "figure_skating_championship_needs_championship_rink"
    with pytest.raises(MoorwiseError) as exc:
        venue.require_resurfacer({"code": "F1", "resurfacer": 0}, True)
    assert exc.value.code == "figure_skating_resurfaced_needs_resurfacer"
    with pytest.raises(MoorwiseError) as exc:
        venue.require_format_size(
            rink,
            {"clean_format": "pairs"},
            "pairs:standard:pairs_needs_championship:pairs needs championship ice",
        )
    assert exc.value.code == "figure_skating_pairs_needs_championship"


def test_ice_surface_pair_and_dimensions() -> None:
    broom = broomball._VENUE
    with pytest.raises(MoorwiseError) as exc:
        broom.require_ice_surface(
            {"clean_kind": "indoor", "clean_size": "full", "clean_surface": "natural-ice"},
            size="full",
            synthetic_code="synthetic_ice_needs_smaller_rink",
            small="small or training",
        )
    assert exc.value.code == "broomball_natural_ice_needs_outdoor"
    with pytest.raises(MoorwiseError) as exc:
        broom.require_ice_surface(
            {"clean_kind": "indoor", "clean_size": "full", "clean_surface": "synthetic-ice"},
            size="full",
            synthetic_code="synthetic_ice_needs_smaller_rink",
            small="small or training",
        )
    assert exc.value.code == "broomball_synthetic_ice_needs_smaller_rink"
    venue = bandy._VENUE
    venue.require_pair({"goals": 1}, "rink", "goals", "outdoor indoor")
    with pytest.raises(MoorwiseError) as exc:
        venue.require_pair({"goals": 1}, "outdoor", "goals", "outdoor indoor")
    assert exc.value.code == "invalid_bandy_goals"
    with pytest.raises(TypeError):
        venue.require_pair({}, "outdoor", "goals", "outdoor indoor")
    values = {"capacity": 30, "length_cm": 10000, "width_cm": 6000}
    venue.require_dimensions(values, "outdoor", bandy.CAPACITY, bandy.LENGTH_CM, bandy.WIDTH_CM)
    with pytest.raises(MoorwiseError):
        venue.require_dimensions(
            {"capacity": 1, "length_cm": 10000, "width_cm": 6000},
            "outdoor",
            bandy.CAPACITY,
            bandy.LENGTH_CM,
            bandy.WIDTH_CM,
        )


def test_outdoor_held_tail_and_shell_rooms() -> None:
    venue = bandy._VENUE
    rink = {"code": "B1", "kind": "outdoor", "floodlit": 1, "balls_available": 2}
    venue.require_outdoor(
        rink,
        {
            "balls_used": 2,
            "wind_knots": 10,
            "starts_at": "2027-01-01T18:00",
            "ends_at": "2027-01-01T20:00",
        },
        25,
        "balls:balls_available",
    )
    with pytest.raises(MoorwiseError) as exc:
        venue.require_outdoor(
            rink,
            {
                "balls_used": 3,
                "wind_knots": 10,
                "starts_at": "2027-01-01T18:00",
                "ends_at": "2027-01-01T20:00",
            },
            25,
            "balls:balls_available",
        )
    assert exc.value.code == "bandy_balls_exceed_rink"
    shell = {
        "clean_kind": "indoor",
        "ceiling_cm": 800,
        "floodlit": False,
        "spectator_seats": 10,
        "changing_rooms": 9,
    }
    with pytest.raises(MoorwiseError) as exc:
        venue.require_venue_shell(shell, (500, 1500), 100, 4)
    assert exc.value.code == "invalid_bandy_changing_rooms"


def test_bind_venue_sport_choices() -> None:
    bound = venue_bookings.bind_venue(
        "bandy",
        "rink",
        5,
        sport_choices=(("natural-ice",), (), ("match",), ()),
        formats=("eleven-a-side",),
    )
    assert bound.clean_choices({"surface": "natural-ice"}, "surface") == ("natural-ice",)
    assert bound.clean_choices({"format": "eleven-a-side"}, "format") == ("eleven-a-side",)
    assert bound.clean_choices({"purpose": "match"}, "purpose") == ("match",)
    with pytest.raises(MoorwiseError):
        bound.clean_choices({"surface": "synthetic-ice"}, "surface")


def test_optional_int_token_defaults() -> None:
    parser = argparse.ArgumentParser()
    cli_common.optional_int(parser, "--halves=2 --half-minutes=45 --extra")
    cli_common.optional_int(parser, "--rounds", default=12)
    args = parser.parse_args([])
    assert (args.halves, args.half_minutes, args.extra, args.rounds) == (2, 45, 0, 12)
    args = parser.parse_args(["--halves", "3"])
    assert args.halves == 3


def test_storage_create_from_locals(seeded: sqlite3.Connection) -> None:
    locker = lockers.create_locker(
        seeded,
        ACTOR,
        code="L1",
        kind="locker",
        size_label="large",
        monthly_cents=2500,
    )
    assert locker["code"] == "L1"
    assert locker["status"] == "available"


def test_require_amounts() -> None:
    validate.require_amounts(
        {"hourly_cents": 100, "deposit_cents": 0}, "+hourly_cents deposit_cents"
    )
    with pytest.raises(MoorwiseError) as exc:
        validate.require_amounts({"hourly_cents": 0}, "+hourly_cents")
    assert exc.value.code == "not_positive"
    with pytest.raises(MoorwiseError) as exc:
        validate.require_amounts({"deposit_cents": -1}, "deposit_cents")
    assert exc.value.code == "negative_value"
    with pytest.raises(TypeError):
        validate.require_amounts({}, "deposit_cents")
