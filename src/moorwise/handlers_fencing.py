"""CLI handlers: fencing halls.

Split out of ``handlers_leisure`` at its line cap, following the
``handlers_solar`` precedent; the leisure dispatcher merges these
routes and keeps the transition/deposit tables.
"""

from __future__ import annotations

from moorwise import fencing
from moorwise.handlers_common import venue_routes

ROUTES = venue_routes(
    "fencing",
    fencing,
    "hall",
    create_same="code name kind capacity pistes floor electric scoring_boxes "
    "mask_sets jacket_sets weapon_sets hourly_cents deposit_cents "
    "mask_cents jacket_cents weapon_cents",
    book_same="fencers weapon format level coach youngest_age pistes_used "
    "scoring_boxes_used masks_used jackets_used weapons_used",
    list_same="status kind limit",
)
