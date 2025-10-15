"""CLI handlers: basketball courts.

Split out of ``handlers_leisure`` at its line cap, following the
``handlers_badminton`` precedent; the leisure dispatcher merges
these routes and keeps the transition/deposit tables.
"""

from __future__ import annotations

from moorwise import basketball
from moorwise.handlers_common import venue_routes

ROUTES = venue_routes(
    "basketball",
    basketball,
    "court",
    create_same="code name kind court_size surface capacity length_cm ceiling_cm "
    "hoops spectator_seats floodlit scoreboard shot_clock balls_available bib_sets "
    "shoe_pairs hourly_cents deposit_cents ball_cents bib_cents shoe_cents",
    book_same="players format purpose level coach referee youngest_age ball_size "
    "periods period_minutes hoops_used wind_knots balls_used bibs_used shoes_used",
    list_same="status kind limit",
)
