"""Match-sport venue routes for the leisure handlers.

The shared nine-leaf venue routes for the court, pitch, field
and diamond families, declared together following the
``handlers_leisure_venues`` pattern instead of one module per
family; the leisure dispatcher merges these routes and keeps
the transition/deposit tables.
"""

from __future__ import annotations

from moorwise import (
    archery,
    australian_football,
    badminton,
    bandy,
    baseball,
    basketball,
    broomball,
    cricket,
    curling,
    dodgeball,
    fencing,
    field_hockey,
    floorball,
    futsal,
    gaelic_football,
    golf,
    handball,
    hurling,
    ice_hockey,
    ice_stock,
    korfball,
    lacrosse,
    netball,
    pickleball,
    ringette,
    rink_hockey,
    roller_hockey,
    rugby,
    shinty,
    sledge_hockey,
    softball,
    speed_skating,
    table_tennis,
    tchoukball,
    volleyball,
)
from moorwise.handlers_common import Route, venue_routes

ROUTES: dict[tuple[str, str], Route] = {
    **venue_routes("fencing", fencing, "hall"),
    **venue_routes("archery", archery, "range"),
    **venue_routes("badminton", badminton, "court"),
    **venue_routes("basketball", basketball, "court"),
    **venue_routes("golf-sim", golf, "bay"),
    **venue_routes("table-tennis", table_tennis, "hall"),
    **venue_routes("volleyball", volleyball, "court"),
    **venue_routes("dodgeball", dodgeball, "court"),
    **venue_routes("pickleball", pickleball, "court"),
    **venue_routes("handball", handball, "court"),
    **venue_routes("futsal", futsal, "court"),
    **venue_routes("lacrosse", lacrosse, "field"),
    **venue_routes("field-hockey", field_hockey, "pitch", plural="pitches"),
    **venue_routes("rugby", rugby, "pitch", plural="pitches"),
    **venue_routes("softball", softball, "diamond"),
    **venue_routes("cricket", cricket, "ground"),
    **venue_routes("baseball", baseball, "diamond"),
    **venue_routes("gaelic-football", gaelic_football, "pitch", plural="pitches"),
    **venue_routes("netball", netball, "court"),
    **venue_routes("australian-football", australian_football, "oval"),
    **venue_routes("hurling", hurling, "pitch", plural="pitches"),
    **venue_routes("korfball", korfball, "court"),
    **venue_routes("shinty", shinty, "pitch", plural="pitches"),
    **venue_routes("floorball", floorball, "rink"),
    **venue_routes("tchoukball", tchoukball, "court"),
    **venue_routes("bandy", bandy, "rink"),
    **venue_routes("rink-hockey", rink_hockey, "rink"),
    **venue_routes("roller-hockey", roller_hockey, "rink"),
    **venue_routes("ice-hockey", ice_hockey, "rink"),
    **venue_routes("broomball", broomball, "rink"),
    **venue_routes("ringette", ringette, "rink"),
    **venue_routes("sledge-hockey", sledge_hockey, "rink"),
    **venue_routes("ice-stock", ice_stock, "lane"),
    **venue_routes("curling", curling, "sheet"),
    **venue_routes("speed-skating", speed_skating, "oval"),
}
