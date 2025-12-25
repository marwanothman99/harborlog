"""CLI handlers: gaelic football pitches.

Split out of ``handlers_leisure`` at its line cap, following the
``handlers_rugby`` precedent; the leisure dispatcher merges these
routes and keeps the transition/deposit tables.
"""

from __future__ import annotations

from moorwise import gaelic_football
from moorwise.handlers_common import venue_routes

ROUTES = venue_routes(
    "gaelic-football",
    gaelic_football,
    "pitch",
    plural="pitches",
    create_same="code name kind surface capacity length_cm width_cm goals "
    "changing_rooms spectator_seats floodlit scoreboard goal_nets dugouts "
    "balls_available bib_sets glove_sets mouthguards boot_pairs hourly_cents "
    "deposit_cents ball_cents bib_cents glove_cents mouthguard_cents boot_cents",
    book_same="players format purpose division level coach referee linesman timekeeper "
    "youngest_age ball_size halves half_minutes extra_time_minutes advanced_mark sin_bin "
    "goals_used wind_knots balls_used bibs_used gloves_used mouthguards_used boots_used",
)
