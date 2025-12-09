"""CLI handlers: field hockey pitches.

Split out of ``handlers_leisure`` at its line cap, following the
``handlers_handball`` precedent; the leisure dispatcher merges
these routes and keeps the transition/deposit tables.
"""

from __future__ import annotations

from moorwise import field_hockey
from moorwise.handlers_common import venue_routes

ROUTES = venue_routes(
    "field-hockey",
    field_hockey,
    "pitch",
    plural="pitches",
    create_same="code name kind pitch_size surface capacity length_cm width_cm "
    "ceiling_cm goals spectator_seats floodlit scoreboard video_umpire "
    "watering_system dugouts balls_available stick_sets shin_guard_sets bib_sets "
    "keeper_kits hourly_cents deposit_cents ball_cents stick_cents "
    "shin_guard_cents bib_cents keeper_kit_cents",
    book_same="players format purpose division level coach umpire second_umpire "
    "youngest_age quarters quarter_minutes goals_used extra_time_minutes "
    "pitch_watered wind_knots balls_used sticks_used shin_guards_used bibs_used "
    "keeper_kits_used",
)
