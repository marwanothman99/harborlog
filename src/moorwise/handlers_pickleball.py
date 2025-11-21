"""CLI handlers: pickleball courts.

Split out of ``handlers_leisure`` at its line cap, following the
``handlers_badminton`` precedent; the leisure dispatcher merges
these routes and keeps the transition/deposit tables.
"""

from __future__ import annotations

from moorwise import pickleball
from moorwise.handlers_common import venue_routes

ROUTES = venue_routes(
    "pickleball",
    pickleball,
    "court",
    create_same="code name kind surface ceiling_cm spectator_seats floodlit net_type "
    "paddle_sets shoe_pairs balls_available hourly_cents deposit_cents "
    "paddle_cents ball_cents shoe_cents",
    book_same="players format purpose scoring best_of level coach referee youngest_age "
    "ball_type wind_knots paddles_used balls_used shoes_used",
)
