"""Direct tests for the grade round 30 report spec binding.

A family declares its report head once at ``bind_venue`` and
re-exports the bound ``report`` under its own name; explicit
arguments still override the bound spec, and an explicit empty
string declares no figures of that kind.
"""

import sqlite3

from moorwise import archery, bandy, venue_bookings


def test_family_report_is_the_bound_report(seeded: sqlite3.Connection) -> None:
    assert archery.archery_report == archery._VENUE.report
    report = archery.archery_report(seeded)
    assert report["ranges"] == 0
    assert report["floodlit_ranges"] == 0
    assert report["lanes"] == 0
    assert report["archers"] == 0
    assert set(report["bookings_by_discipline"]) == set(archery.DISCIPLINES)  # type: ignore[arg-type]
    keys = list(report)
    assert keys.index("ranges_by_kind") < keys.index("floodlit_ranges")
    assert keys.index("floodlit_ranges") < keys.index("lanes")
    assert keys.index("archers") < keys.index("bookings_by_discipline")


def test_bound_report_spec_applies_and_explicit_arguments_override(
    seeded: sqlite3.Connection,
) -> None:
    venue = venue_bookings.bind_venue(
        "pickleball",
        "court",
        3,
        kinds=("indoor", "outdoor"),
        flagged="floodlit",
        venue_sums="spectator_seats",
        booking_sums="players:guests",
        booking_by="level",
    )
    report = venue.report(seeded)
    assert report["floodlit_courts"] == 0
    assert report["spectator_seats"] == 0
    assert report["players"] == 0
    assert "bookings_by_level" in report
    overridden = venue.report(seeded, flagged="", venue_sums="", booking_by="")
    assert "floodlit_courts" not in overridden
    assert "spectator_seats" not in overridden
    assert "bookings_by_level" not in overridden
    assert overridden["players"] == 0
    regrouped = venue.report(seeded, venue_by="")
    assert "courts_by_kind" not in regrouped
    assert "bookings_by_level" in regrouped


def test_undeclared_groupings_still_derive_beside_a_bound_spec(
    seeded: sqlite3.Connection,
) -> None:
    # Bandy declares flagged counts and sums at bind time but no
    # groupings, so venue and booking groupings still derive from
    # its bound choices.
    report = bandy.bandy_report(seeded)
    assert "rinks_by_kind" in report
    assert "bookings_by_format" in report
    assert report["floodlit_rinks"] == 0
