"""CLI handlers: australian football ovals.

Split out of ``handlers_leisure`` at its line cap, following the
``handlers_gaelic_football`` precedent; the leisure dispatcher merges
these routes and keeps the transition/deposit tables.
"""

from __future__ import annotations

from moorwise import australian_football
from moorwise.handlers_common import venue_routes

ROUTES = venue_routes(
    "australian-football",
    australian_football,
    "oval",
    create_same="code name kind surface capacity length_cm width_cm post_sets "
    "changing_rooms spectator_seats floodlit scoreboard padded_posts siren "
    "interchange_benches balls_available bib_sets mouthguards boot_pairs "
    "headgear_sets hourly_cents deposit_cents ball_cents bib_cents "
    "mouthguard_cents boot_cents headgear_cents",
    book_same="players format purpose division level coach field_umpire "
    "boundary_umpire goal_umpire timekeeper youngest_age contact restart "
    "ball_size quarters quarter_minutes extra_time_minutes send_off "
    "mercy_rule_points post_sets_used wind_knots balls_used bibs_used "
    "mouthguards_used boots_used headgear_used",
)
