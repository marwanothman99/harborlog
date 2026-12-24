"""Closed table allowlists for the bound venue facade.

Table names are interpolated into SQL by ``venue_bookings``,
so they are restricted to the closed set below rather than
trusted from callers, mirroring ``booking_tables`` and
``store_tables``. The column allowlists live in
``venue_columns``; the report column set is assembled here
from them.
"""

from __future__ import annotations

from harborlog.venue_columns import BOOKING_COLUMNS
from harborlog.venue_extra_columns import EXTRA_COLUMNS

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
    "dance_studios",
    "photo_studios",
    "massage_rooms",
    "climbing_walls",
    "squash_courts",
    "spinning_studios",
    "martial_arts_studios",
    "boxing_rings",
    "rowing_studios",
    "fencing_halls",
    "archery_ranges",
    "badminton_courts",
    "basketball_courts",
    "golf_bays",
    "volleyball_courts",
    "table_tennis_halls",
    "dodgeball_courts",
    "pickleball_courts",
    "handball_courts",
    "futsal_courts",
    "lacrosse_fields",
    "field_hockey_pitches",
    "softball_diamonds",
    "rugby_pitches",
    "baseball_diamonds",
    "gaelic_football_pitches",
    "cricket_grounds",
    "netball_courts",
    "hurling_pitches",
    "australian_football_ovals",
    "korfball_courts",
    "shinty_pitches",
    "bandy_rinks",
    "rink_hockey_rinks",
    "tchoukball_courts",
    "floorball_rinks",
    "ice_hockey_rinks",
    "broomball_rinks",
    "ringette_rinks",
    "sledge_hockey_rinks",
    "roller_hockey_rinks",
    "curling_sheets",
    "ice_stock_lanes",
    "speed_skating_ovals",
    "short_track_rinks",
    "synchronized_skating_rinks",
    "ice_dance_rinks",
    "figure_skating_rinks",
    "bobsleigh_tracks",
    "luge_tracks",
    "skeleton_tracks",
    "ski_jumping_hills",
}

# Venue columns a filtered list may match on.
FILTER_COLUMNS = {"kind", "pinsetter", "surface"}

# Columns a venue report may sum, count by, or flag-count. The
# report helpers interpolate these into aggregate SQL, so the set
# stays closed: family inventory and booking quantities above,
# plus the shared guest count and venue status.
REPORT_COLUMNS = EXTRA_COLUMNS | BOOKING_COLUMNS | {"guests", "status"}
