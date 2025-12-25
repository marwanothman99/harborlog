"""CLI handlers: netball courts.

Split out of ``handlers_leisure`` at its line cap, following the
``handlers_softball`` precedent; the leisure dispatcher merges
these routes and keeps the transition/deposit tables.
"""

from __future__ import annotations

from moorwise import netball
from moorwise.handlers_common import venue_routes

ROUTES = venue_routes(
    "netball",
    netball,
    "court",
    create_same="code name kind court_size surface capacity length_cm width_cm "
    "ceiling_cm goal_posts ring_height_cm spectator_seats floodlit scoreboard "
    "post_padding balls_available bib_sets shoe_pairs hourly_cents deposit_cents "
    "ball_cents bib_cents shoe_cents",
    book_same="players format purpose division level coach umpire second_umpire "
    "youngest_age ball_size quarters quarter_minutes extra_time_minutes goals_used "
    "wind_knots balls_used bibs_used shoes_used",
)
