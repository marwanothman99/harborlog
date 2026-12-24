"""Direct tests for venue create and report helpers.

Report groupings derived from the bound choices, inventory
counts held at create time, and the explicit re-export of the
shared choice constants each family binds.
"""

import sqlite3

import pytest

from harborlog import bandy, venue_bookings, venue_constants
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def test_report_groupings_derive_from_bound_choices(seeded: sqlite3.Connection) -> None:
    report = bandy.bandy_report(seeded)
    assert report["rinks"] == 0
    assert report["rinks_by_kind"] == {"outdoor": 0, "indoor": 0, "rink": 0}
    assert set(report["rinks_by_surface"]) == {  # type: ignore[arg-type]
        "natural-ice",
        "artificial-ice",
        "synthetic-ice",
    }
    assert report["bookings_by_format"]["eleven-a-side"] == 0  # type: ignore[index]
    assert report["bookings_by_purpose"]["match"] == 0  # type: ignore[index]
    assert report["bookings_by_division"]["men"] == 0  # type: ignore[index]
    assert report["bookings_by_level"]["all-levels"] == 0  # type: ignore[index]
    keys = list(report)
    assert keys.index("rinks_by_kind") < keys.index("floodlit_rinks")
    assert keys.index("bookings_by_format") > keys.index("keeper_kits_used")


def test_report_head_suppresses_derivation(seeded: sqlite3.Connection) -> None:
    venue = venue_bookings.bind_venue(
        "bandy",
        "rink",
        5,
        kinds=bandy.RINK_KINDS,
        venue_table="bandy_rinks",
        sport_choices=(bandy.SURFACES, bandy.FORMATS, bandy.PURPOSES, bandy.DIVISIONS),
    )
    report = venue.report(seeded, {"rinks": 0})
    assert "rinks_by_kind" not in report
    assert "bookings_by_format" not in report
    bare = venue_bookings.bind_venue("pickleball", "court", 3).report(seeded)
    assert "courts_by_kind" not in bare
    assert "bookings_by_format" not in bare


def test_create_from_holds_inventories_to_capacity(seeded: sqlite3.Connection) -> None:
    with pytest.raises(MoorwiseError) as exc:
        bandy.create_rink(
            seeded,
            ACTOR,
            code="B-over",
            name="Overstocked",
            kind="outdoor",
            capacity=36,
            length_cm=10500,
            width_cm=6200,
            stick_sets=37,
            hourly_cents=5000,
            deposit_cents=10000,
        )
    assert exc.value.code == "invalid_bandy_stick_sets"
    assert bandy.list_rinks(seeded) == []


def test_shared_choices_are_explicitly_reexported() -> None:
    assert bandy.DIVISIONS is venue_constants.DIVISIONS_WITHOUT_MASTERS
    assert bandy.PURPOSES is venue_constants.MATCH_PURPOSES
    assert bandy.RINK_KINDS == ("outdoor", "indoor", "rink")


def test_used_from_holds_declared_ranges_first() -> None:
    venue = bandy._VENUE
    with pytest.raises(MoorwiseError) as exc:
        venue.require_used_from(
            4, "players", {"wind_knots": 61, "balls_used": 99}, "balls", wind_knots=(0, 60)
        )
    assert exc.value.code == "invalid_bandy_wind_knots"
    with pytest.raises(TypeError):
        venue.require_used_from(4, "players", {"balls_used": 1}, "balls", wind_knots=(0, 60))
