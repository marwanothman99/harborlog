"""CLI handlers: softball diamonds.

Split out of ``handlers_leisure`` at its line cap, following the
``handlers_pickleball`` precedent; the leisure dispatcher merges
these routes and keeps the transition/deposit tables.
"""

from __future__ import annotations

from moorwise import softball
from moorwise.handlers_common import venue_routes

ROUTES = venue_routes(
    "softball",
    softball,
    "diamond",
    create_same="code name kind capacity base_distance_m fence_distance_m surface "
    "spectator_seats floodlit scoreboard backstop dugouts bat_sets glove_pairs "
    "helmet_sets balls_available hourly_cents deposit_cents bat_cents glove_cents "
    "helmet_cents ball_cents",
    book_same="players format purpose division level coach umpire scorekeeper innings "
    "youngest_age ball_size wind_knots bats_used gloves_used helmets_used balls_used",
)
