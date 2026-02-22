"""CLI handlers: shinty pitches.

Split out of ``handlers_leisure`` at its line cap, following the
``handlers_netball`` precedent; the leisure dispatcher merges
these routes and keeps the transition/deposit tables.
"""

from __future__ import annotations

from moorwise import shinty
from moorwise.handlers_common import venue_routes

ROUTES = venue_routes(
    "shinty",
    shinty,
    "pitch",
    plural="pitches",
    create_same="code name kind surface capacity length_cm width_cm "
    "ceiling_cm goals spectator_seats changing_rooms floodlit scoreboard "
    "goal_nets boards balls_available caman_sets helmet_sets bib_sets "
    "boot_pairs keeper_kits hourly_cents deposit_cents ball_cents "
    "caman_cents helmet_cents bib_cents boot_cents keeper_kit_cents",
    book_same="players format purpose division level coach referee "
    "goal_judge youngest_age halves half_minutes extra_time_minutes "
    "goals_used wind_knots balls_used camans_used helmets_used bibs_used "
    "boots_used keeper_kits_used",
)
