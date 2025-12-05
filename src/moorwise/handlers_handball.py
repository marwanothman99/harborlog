"""CLI handlers: handball courts.

Split out of ``handlers_leisure`` at its line cap, following the
``handlers_basketball`` precedent; the leisure dispatcher merges
these routes and keeps the transition/deposit tables.
"""

from __future__ import annotations

from moorwise import handball
from moorwise.handlers_common import venue_routes

ROUTES = venue_routes(
    "handball",
    handball,
    "court",
    create_same="code name kind court_size surface capacity length_cm ceiling_cm "
    "goals spectator_seats floodlit scoreboard suspension_clock resin_allowed "
    "balls_available bib_sets shoe_pairs glove_pairs hourly_cents deposit_cents "
    "ball_cents bib_cents shoe_cents glove_cents",
    book_same="players format purpose level coach referee timekeeper youngest_age "
    "ball_size periods period_minutes goals_used defense resin_used wind_knots "
    "balls_used bibs_used shoes_used gloves_used",
)
