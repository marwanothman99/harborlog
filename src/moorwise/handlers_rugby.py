"""CLI handlers: rugby pitches.

Split out of ``handlers_leisure`` at its line cap, following the
``handlers_handball`` precedent; the leisure dispatcher merges
these routes and keeps the transition/deposit tables.
"""

from __future__ import annotations

from moorwise import rugby
from moorwise.handlers_common import venue_routes

ROUTES = venue_routes(
    "rugby",
    rugby,
    "pitch",
    plural="pitches",
    create_same="code name kind surface capacity length_cm width_cm posts "
    "changing_rooms spectator_seats floodlit scoreboard padded_posts "
    "balls_available bib_sets headguards mouthguards boot_pairs hourly_cents "
    "deposit_cents ball_cents bib_cents headguard_cents mouthguard_cents boot_cents",
    book_same="players format purpose division level coach referee touch_judge "
    "youngest_age ball_size halves half_minutes scrums lineouts_used posts_used "
    "wind_knots balls_used bibs_used headguards_used mouthguards_used boots_used",
)
