"""CLI handlers: hurling pitches.

Split out of ``handlers_leisure`` at its line cap, following the
``handlers_gaelic_football`` precedent; the leisure dispatcher merges
these routes and keeps the transition/deposit tables.
"""

from __future__ import annotations

from moorwise import hurling
from moorwise.handlers_common import venue_routes

ROUTES = venue_routes(
    "hurling",
    hurling,
    "pitch",
    plural="pitches",
    create_same="code name kind surface capacity length_cm width_cm goals "
    "changing_rooms spectator_seats floodlit scoreboard goal_nets dugouts "
    "balls_available hurley_sets helmet_sets bib_sets boot_pairs hourly_cents "
    "deposit_cents ball_cents hurley_cents helmet_cents bib_cents boot_cents",
    book_same="players format purpose division level coach referee linesman umpire "
    "timekeeper youngest_age sliotar_type halves half_minutes extra_time_minutes "
    "sin_bin penalty_competition goals_used wind_knots balls_used hurleys_used "
    "helmets_used bibs_used boots_used",
)
