"""Closed allowlists for the bound venue facade.

Table and column names are interpolated into SQL by
``venue_bookings``, so they are restricted to the closed sets
below rather than trusted from callers, mirroring
``booking_tables`` and ``store_tables``.
"""

from __future__ import annotations

# Venue tables the bound facade may list by status.
VENUE_TABLES = {
    "picnic_areas",
    "clubhouse_rooms",
    "gym_rooms",
    "observatory_decks",
    "sauna_rooms",
    "pool_lanes",
    "courts",
    "bowling_lanes",
    "arcade_rooms",
    "library_rooms",
    "yoga_studios",
    "coworking_zones",
    "karaoke_rooms",
    "recording_studios",
    "hot_tubs",
    "pilates_studios",
    "escape_rooms",
}

# Venue columns a filtered list may match on.
FILTER_COLUMNS = {"kind", "pinsetter", "surface"}

# Extra booking columns a custom booking may set, beyond the shared
# shell (parent, customer, window, guests, snapshotted rates).
BOOKING_COLUMNS = {
    "youngest_age",
    "token_packs",
    "token_pack_cents",
    "games",
    "shoes",
    "bumpers",
    "shoe_cents",
    "rackets",
    "ball_tubes",
    "racket_cents",
    "ball_cents",
    "purpose",
    "desks_used",
    "outlets_used",
    "reserved_items",
    "printing_pages",
    "printing_cents",
    "telescopes",
    "guide_requested",
    "guide_hourly_cents",
    "style",
    "level",
    "instructor",
    "mats_used",
    "props_used",
    "mat_cents",
    "monitors_used",
    "booths_used",
    "lockers_used",
    "monitor_cents",
    "locker_cents",
    "microphones_used",
    "song_requests",
    "refreshment_packs",
    "refreshment_cents",
    "channels_used",
    "mixes_used",
    "engineer",
    "tracks",
    "engineer_hourly_cents",
    "mix_cents",
    "jets_used",
    "towels",
    "temperature_c",
    "towel_cents",
    "focus",
    "reformers_used",
    "chairs_used",
    "barrels_used",
    "reformer_cents",
    "experience",
    "hints_bought",
    "hint_cents",
    "photo_packs",
    "photo_cents",
    "actor_requested",
    "actor_cents",
}
