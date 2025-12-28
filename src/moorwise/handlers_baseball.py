"""CLI handlers: baseball diamonds.

Split out of ``handlers_leisure`` at its line cap, following the
``handlers_softball`` precedent; the leisure dispatcher merges
these routes and keeps the transition/deposit tables.
"""

from __future__ import annotations

from moorwise import baseball
from moorwise.handlers_common import venue_routes

ROUTES = venue_routes(
    "baseball",
    baseball,
    "diamond",
    create_same="code name kind capacity base_distance_m mound_distance_m fence_distance_m "
    "surface spectator_seats floodlit scoreboard backstop dugouts bullpens batting_cages "
    "bat_sets glove_pairs helmet_sets catcher_kits pitching_machines balls_available "
    "hourly_cents deposit_cents bat_cents glove_cents helmet_cents catcher_cents "
    "ball_cents machine_cents",
    book_same="players format purpose division level coach umpire base_umpire innings "
    "youngest_age pitch_limit bat_material designated_hitter mercy_rule_runs wind_knots "
    "bats_used gloves_used helmets_used catcher_kits_used balls_used machines_used",
)
