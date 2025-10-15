"""CLI handlers: volleyball courts.

Split out of ``handlers_leisure`` at its line cap, following the
``handlers_badminton`` precedent; the leisure dispatcher merges
these routes and keeps the transition/deposit tables.
"""

from __future__ import annotations

from moorwise import volleyball
from moorwise.handlers_common import venue_routes

ROUTES = venue_routes(
    "volleyball",
    volleyball,
    "court",
    create_same="code name kind surface net_height_cm ceiling_cm spectator_seats "
    "floodlit balls_available knee_pads shoe_pairs hourly_cents deposit_cents "
    "ball_cents knee_pad_cents shoe_cents",
    book_same="players format purpose scoring best_of division level coach "
    "youngest_age wind_knots balls_used knee_pads_used shoes_used",
    list_same="status kind limit",
)
