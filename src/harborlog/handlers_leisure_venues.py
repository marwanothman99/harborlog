"""Venue-family routes for the leisure handlers.

The shared nine-leaf venue routes (add/list/show/status/book/list/
show/invoice/report) for the families declared inline here, split
out of ``handlers_leisure`` at its line cap. Families with their own
``handlers_<family>`` module keep their routes there; the leisure
dispatcher merges both and keeps the transition/deposit tables.
"""

from __future__ import annotations

from harborlog import (
    arcade,
    bowling,
    boxing,
    climbing,
    clubhouse,
    courts,
    coworking,
    dance,
    escape,
    gym,
    hottubs,
    karaoke,
    library,
    martial_arts,
    massage,
    observatory,
    photo,
    picnic,
    pilates,
    pool,
    recording,
    rowing,
    sauna,
    spinning,
    squash,
    yoga,
)
from harborlog.handlers_common import Route, venue_routes

ROUTES: dict[tuple[str, str], Route] = {
    **venue_routes("picnic", picnic, "area", list_same="limit"),
    **venue_routes("gym", gym, "room", list_same="limit", deposits=False),
    **venue_routes("clubhouse", clubhouse, "room", list_same="limit"),
    **venue_routes("observatory", observatory, "deck", list_same="limit"),
    **venue_routes("sauna", sauna, "room"),
    **venue_routes("pool", pool, "lane", list_same="status limit"),
    **venue_routes("court", courts, "court", list_same="status kind surface limit"),
    **venue_routes("bowling", bowling, "lane", list_same="status kind pinsetter limit"),
    **venue_routes("arcade", arcade, "room"),
    **venue_routes("library", library, "room"),
    **venue_routes("yoga", yoga, "studio"),
    **venue_routes("coworking", coworking, "zone"),
    **venue_routes("karaoke", karaoke, "room"),
    **venue_routes("recording", recording, "studio"),
    **venue_routes("pilates", pilates, "studio"),
    **venue_routes("spinning", spinning, "studio"),
    **venue_routes("martial-arts", martial_arts, "studio"),
    **venue_routes("escape-room", escape, "room"),
    **venue_routes("dance", dance, "studio"),
    **venue_routes("hot-tub", hottubs, "tub"),
    **venue_routes("photo-studio", photo, "studio"),
    **venue_routes("massage", massage, "room"),
    **venue_routes("squash", squash, "court"),
    **venue_routes("climbing", climbing, "wall"),
    **venue_routes("boxing", boxing, "ring"),
    **venue_routes("rowing", rowing, "studio"),
}
