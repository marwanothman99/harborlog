"""CLI handlers: archery ranges.

Split out of ``handlers_leisure`` at its line cap, following the
``handlers_solar`` precedent; the leisure dispatcher merges these
routes and keeps the transition/deposit tables.
"""

from __future__ import annotations

from moorwise import archery
from moorwise.handlers_common import venue_routes

ROUTES = venue_routes(
    "archery",
    archery,
    "range",
    create_same="code name kind capacity lanes max_distance_m target_faces "
    "bow_sets arm_guard_sets floodlit hourly_cents deposit_cents "
    "bow_cents arm_guard_cents face_cents",
    book_same="archers discipline purpose level instructor distance_m lanes_used "
    "bows_used arm_guards_used faces_used youngest_age",
    list_same="status kind limit",
)
