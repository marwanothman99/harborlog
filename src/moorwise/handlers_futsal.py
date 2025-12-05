"""CLI handlers: futsal courts.

Split out of ``handlers_leisure`` at its line cap, following the
``handlers_basketball`` precedent; the leisure dispatcher merges
these routes and keeps the transition/deposit tables.
"""

from __future__ import annotations

from moorwise import futsal
from moorwise.handlers_common import venue_routes

ROUTES = venue_routes(
    "futsal",
    futsal,
    "court",
    create_same="code name kind court_size surface capacity length_cm width_cm "
    "ceiling_cm goals spectator_seats floodlit scoreboard foul_board balls_available "
    "bib_sets shoe_pairs glove_pairs hourly_cents deposit_cents ball_cents bib_cents "
    "shoe_cents glove_cents",
    book_same="players format purpose division level coach referee second_referee "
    "youngest_age ball_size halves half_minutes goals_used foul_limit "
    "extra_time_minutes wind_knots balls_used bibs_used shoes_used gloves_used",
)
