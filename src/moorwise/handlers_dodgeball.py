"""CLI handlers: dodgeball courts.

Split out of ``handlers_leisure`` at its line cap, following the
``handlers_volleyball`` precedent; the leisure dispatcher merges
these routes and keeps the transition/deposit tables.
"""

from __future__ import annotations

from moorwise import dodgeball
from moorwise.handlers_common import venue_routes

ROUTES = venue_routes(
    "dodgeball",
    dodgeball,
    "court",
    create_same="code name kind surface ceiling_cm spectator_seats "
    "floodlit balls_available knee_pads bib_sets shoe_pairs hourly_cents deposit_cents "
    "ball_cents knee_pad_cents bib_cents shoe_cents",
    book_same="players format purpose ball_type best_of level coach referee "
    "youngest_age wind_knots balls_used knee_pads_used bibs_used shoes_used",
)
