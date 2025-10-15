"""CLI handlers: indoor golf simulator bays.

Split out of ``handlers_leisure`` at its line cap, following the
``handlers_badminton`` precedent; the leisure dispatcher merges
these routes and keeps the transition/deposit tables.
"""

from __future__ import annotations

from moorwise import golf
from moorwise.handlers_common import venue_routes

ROUTES = venue_routes(
    "golf-sim",
    golf,
    "bay",
    create_same="code name kind capacity screen_width_cm launch_monitors spectator_seats "
    "auto_tee putting_green left_handed_sets right_handed_sets shoe_pairs "
    "ball_packs_available hourly_cents deposit_cents club_cents shoe_cents ball_pack_cents",
    book_same="golfers format purpose level coach holes tee slope_rating youngest_age "
    "left_handed_golfers left_club_sets_used right_club_sets_used shoes_used "
    "ball_packs_used auto_tee_used putting_green_used",
    list_same="status kind limit",
)
