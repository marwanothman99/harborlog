"""CLI handlers: cricket grounds.

Split out of ``handlers_leisure`` at its line cap, following the
``handlers_softball`` precedent; the leisure dispatcher merges
these routes and keeps the transition/deposit tables.
"""

from __future__ import annotations

from moorwise import cricket
from moorwise.handlers_common import venue_routes

ROUTES = venue_routes(
    "cricket",
    cricket,
    "ground",
    create_same="code name kind capacity boundary_m pitch_length_cm surface ceiling_cm "
    "spectator_seats changing_rooms floodlit scoreboard pitch_covers sightscreens nets "
    "bat_sets pad_sets glove_pairs helmet_sets stump_sets balls_available hourly_cents "
    "deposit_cents bat_cents pad_cents glove_cents helmet_cents stump_cents ball_cents",
    book_same="players format purpose division level coach umpire second_umpire scorer "
    "overs innings youngest_age ball_type wind_knots nets_used bats_used pads_used "
    "gloves_used helmets_used stumps_used balls_used",
)
