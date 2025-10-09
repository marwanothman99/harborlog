"""CLI handlers: badminton courts.

Split out of ``handlers_leisure`` at its line cap, following the
``handlers_solar`` precedent; the leisure dispatcher merges these
routes and keeps the transition/deposit tables.
"""

from __future__ import annotations

from moorwise import badminton
from moorwise.handlers_common import venue_routes

ROUTES = venue_routes(
    "badminton",
    badminton,
    "court",
    create_same="code name kind surface ceiling_cm spectator_seats air_conditioned "
    "racket_sets shoe_pairs shuttles_available hourly_cents deposit_cents "
    "racket_cents shuttle_cents shoe_cents",
    book_same="players format purpose scoring best_of coach shuttle_type wind_knots "
    "rackets_used shuttles_used shoes_used",
    list_same="status kind limit",
)
