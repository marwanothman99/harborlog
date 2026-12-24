"""Choice taxonomies shared by the venue families.

The match-sport families declare the same booking purposes, the
skating and sliding families the same race and competition
purposes and competitive subsets, and most sport families the
same divisions and masters age, because those taxonomies belong
to the sports rather than to any one venue. Declaring them here
once keeps a family's choice lists from drifting apart -- a
division renamed in one family would otherwise silently split
its report groupings from the rest -- while each family still
re-exports the names under its own module, so its parser leaves
and tests read the choices from the family they belong to. A
family whose taxonomy genuinely differs (synchronized skating's
senior and novice divisions, a rink skated only outdoors)
declares its own tuple instead of importing one of these.
"""

from __future__ import annotations

# A match sport is played as a match, practice, coaching or a
# tournament; the competitive purposes are the match and the
# tournament, which the guards name directly.
MATCH_PURPOSES = ("match", "practice", "coaching", "tournament")

# A timed ice or sliding sport is raced, practised, coached or
# raced as a championship; a judged ice sport replaces the race
# with a competition. The competitive subset of each is the
# purpose pair its officials, fittings and equipment gates bind.
RACE_PURPOSES = ("race", "practice", "coaching", "championship")
COMPETITION_PURPOSES = ("competition", "practice", "coaching", "championship")
RACE_COMPETITIVE = ("race", "championship")
COMPETITION_COMPETITIVE = ("competition", "championship")

# The divisions most sport families field, with and without a
# masters division; masters athletes compete from thirty-five,
# the age every family's masters gate declares.
DIVISIONS = ("men", "women", "mixed", "junior", "masters")
DIVISIONS_WITHOUT_MASTERS = ("men", "women", "mixed", "junior")
MASTERS_AGE = 35

# An ice rink is indoor or outdoor, championship, standard or
# training sized, and skated on artificial, natural or synthetic
# ice, with natural ice outdoors and synthetic ice off the
# championship rink.
RINK_KINDS = ("indoor", "outdoor")
RINK_SIZES = ("championship", "standard", "training")
ICE_SURFACES = ("artificial-ice", "natural-ice", "synthetic-ice")
