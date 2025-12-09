"""CLI handlers: lacrosse fields.

Split out of ``handlers_leisure`` at its line cap, following the
``handlers_volleyball`` precedent; the leisure dispatcher merges
these routes and keeps the transition/deposit tables.
"""

from __future__ import annotations

from moorwise import lacrosse
from moorwise.handlers_common import venue_routes

ROUTES = venue_routes(
    "lacrosse",
    lacrosse,
    "field",
    create_same="code name kind surface capacity length_cm width_cm ceiling_cm goals "
    "spectator_seats floodlit scoreboard shot_clock boards balls_available stick_sets "
    "helmet_sets glove_pairs goalie_sets hourly_cents deposit_cents ball_cents "
    "stick_cents helmet_cents glove_cents goalie_cents",
    book_same="players format purpose division contact level coach referee youngest_age "
    "periods period_minutes goals_used wind_knots balls_used sticks_used helmets_used "
    "gloves_used goalie_sets_used",
)
