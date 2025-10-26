"""CLI handlers: table tennis halls.

Split out of ``handlers_leisure`` at its line cap, following the
``handlers_badminton`` precedent; the leisure dispatcher merges
these routes and keeps the transition/deposit tables.
"""

from __future__ import annotations

from moorwise import table_tennis
from moorwise.handlers_common import venue_routes

ROUTES = venue_routes(
    "table-tennis",
    table_tennis,
    "hall",
    create_same="code name kind floor tables spectator_seats air_conditioned "
    "bat_sets shoe_pairs balls_available robots hourly_cents deposit_cents "
    "bat_cents ball_cents shoe_cents robot_cents",
    book_same="players tables_used format purpose scoring best_of level coach umpire "
    "youngest_age ball_type wind_knots bats_used balls_used shoes_used robots_used",
    list_same="status kind limit",
)
