"""CLI handlers: korfball courts.

Split out of ``handlers_leisure`` at its line cap, following the
``handlers_netball`` precedent; the leisure dispatcher merges
these routes and keeps the transition/deposit tables.
"""

from __future__ import annotations

from moorwise import korfball
from moorwise.handlers_common import venue_routes

ROUTES = venue_routes(
    "korfball",
    korfball,
    "court",
    create_same="code name kind court_size surface capacity length_cm width_cm "
    "ceiling_cm korfs korf_height_cm spectator_seats floodlit scoreboard "
    "shot_clock post_padding balls_available bib_sets shoe_pairs hourly_cents "
    "deposit_cents ball_cents bib_cents shoe_cents",
    book_same="players format purpose division level coach referee second_referee "
    "youngest_age ball_size halves half_minutes extra_time_minutes korfs_used "
    "shot_clock_seconds wind_knots balls_used bibs_used shoes_used",
)
