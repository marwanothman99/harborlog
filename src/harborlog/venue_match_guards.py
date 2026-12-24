"""Match-shape booking gates bound to one family's spec.

Split out of ``venue_sport_guards`` at its line cap: the coach,
official and window gates stay there, the segment gates live in
``venue_segment_guards``, and the opening, goal, keeper-kit,
per-player equipment and ice gates the court, pitch and rink
families refuse in the same shape live here, inherited by
``VenueBookings`` through ``MatchGuards``.
Error codes keep each family's established suffixes; the few
families whose code differs pass it explicitly.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import timedelta
from typing import cast

from harborlog import venue_common
from harborlog.crew import parse_datetime
from harborlog.errors import ValidationError
from harborlog.venue_guards import require_ceiling, require_floodlit, require_range
from harborlog.venue_segment_guards import SegmentGuards

_OFFICIAL_ALIASES = {
    "second_referee": "clean_second",
    "second_umpire": "clean_second",
    "technical_specialist": "clean_specialist",
    "technical_controller": "clean_controller",
    "music_operator": "clean_operator",
    "goal_judge": "clean_judge",
}


class MatchGuards(SegmentGuards):
    """The shape of a match, checked the same way per family.

    A competitive game is played over its declared segments of
    declared minutes, extra time and a shootout belong to a
    tournament, the format uses its goals and kits both
    goalkeepers, a masters division declares a masters youngest
    player, and every competitive (or junior) player carries
    the equipment the family names.
    """

    def require_masters_division(
        self, division: str, youngest_age: int, age: int = 35, *, code: str = "masters_division_age"
    ) -> None:
        """A masters division's youngest player is a masters
        player; zero declares nobody and is left to the junior
        and minimum-age gates."""
        if division == "masters" and 0 < youngest_age < age:
            self._refuse(
                code,
                f"the masters division is played from {age}; "
                f"the youngest player is {youngest_age}",
            )

    def require_match_opening(
        self,
        values: Mapping[str, object],
        minimum_players: Mapping[str, int],
        maximum_players: Mapping[str, int] | None = None,
        officials_declared: str = "",
        *,
        distinct: bool = True,
        distinct_code: str = "",
        **officials: str | tuple[str, tuple[str, ...]],
    ) -> None:
        """The match opening gates together, in the usual order.

        The cleaned purpose, level, coach and format and the
        player count ride in the book leaf's own locals; a
        coaching or advanced session names its coach, a
        competitive game its officials, a tournament is not
        beginner play, and the format fields its players.
        Families whose opening gates differ keep the separate
        calls.
        """
        picked = self._picked(
            values,
            "clean_purpose clean_level clean_coach players clean_format",
            "require_match_opening()",
        )
        purpose = cast(str, picked["clean_purpose"])
        level = cast(str, picked["clean_level"])
        format_name = cast(str, picked["clean_format"])
        self.require_coach(purpose, level, cast(str, picked["clean_coach"]))
        if officials_declared:
            self.require_officials_from(
                values, officials_declared, distinct=distinct, distinct_code=distinct_code
            )
        else:
            self.require_officials(
                purpose, distinct=distinct, distinct_code=distinct_code, **officials
            )
        self.require_tournament_level(purpose, level)
        self.require_players(
            cast(int, picked["players"]),
            format_name,
            minimum=minimum_players[format_name],
            maximum=maximum_players.get(format_name) if maximum_players else None,
        )

    def require_venue_shell(
        self,
        values: Mapping[str, object],
        ceiling: tuple[int, int],
        seats: int,
        rooms: int = 0,
        **capped: int,
    ) -> None:
        """The venue shell gates together, in the usual order.

        The cleaned kind, ceiling height and floodlit flag ride
        in the create leaf's own locals; the indoor ceiling is
        held to the hall built, the spectator seats, changing
        rooms (where the family declares them) and any further
        declared counts to their maxima in that order, and
        floodlights belong outdoors.
        """
        picked = self._picked(values, "clean_kind ceiling_cm floodlit", "require_venue_shell()")
        kind = cast(str, picked["clean_kind"])
        require_ceiling(self.spec, kind, cast(int, picked["ceiling_cm"]), *ceiling)
        maxima = {"spectator_seats": seats}
        if rooms:
            maxima["changing_rooms"] = rooms
        self.require_capped(values, **maxima, **capped)
        require_floodlit(self.spec, kind, cast(bool, picked["floodlit"]))

    def require_age_divisions(
        self,
        values: Mapping[str, object],
        minimum: int,
        supervised_age: int = 0,
        masters_age: int = 0,
    ) -> None:
        """The age and division gates together, in the usual order.

        The youngest player, the cleaned division and the cleaned
        coach ride in the leaf's own locals; the minimum-age and
        supervised-junior gates run first, then the junior
        division declares its youngest, then a masters division
        (where the family declares one) its masters youngest.
        Families whose gates differ in code or order keep the
        separate calls.
        """
        picked = self._picked(
            values, "youngest_age clean_division clean_coach", "require_age_divisions()"
        )
        youngest_age = cast(int, picked["youngest_age"])
        division = cast(str, picked["clean_division"])
        self.require_age(
            youngest_age,
            minimum,
            supervised_age=supervised_age,
            coach=cast(str, picked["clean_coach"]),
        )
        self.require_junior_division(division, youngest_age, minimum)
        if masters_age:
            self.require_masters_division(division, youngest_age, masters_age)

    def require_goals_used(
        self,
        format_name: str,
        goals_used: int,
        expected: int | None,
        *,
        noun: str = "goal(s)",
        field: str = "goals_used",
    ) -> None:
        """The goals the format uses, checked together: one or
        two goals (houses, on the curling sheet) declared
        first, then the format's own count; ``expected`` is
        ``None`` where the format may use either count."""
        require_range(self.spec, goals_used, 1, 2, field)
        if expected is not None and goals_used != expected:
            raise ValidationError(
                f"invalid_{self.spec.family}_goals_used",
                f"{self._sport} {format_name} uses {expected} {noun}, not {goals_used}",
            )

    def require_keeper_kits(
        self,
        purpose: str,
        format_name: str,
        used: int,
        practice_format: str,
        *,
        maximum: int = 4,
        match_code: str = "match_needs_keeper_kits",
        practice_code: str = "",
    ) -> None:
        """The keeper kits declared, checked together: a whole
        count inside ``0..maximum`` (four, every family's cap)
        first, then both goalkeepers kitted in a competitive
        game, and practice at one goal kits at most the two
        goalkeepers it can field."""
        require_range(self.spec, used, 0, maximum, "keeper_kits_used")
        if purpose in {"match", "tournament"} and used < 2:
            self._refuse(
                match_code,
                f"{self._article} {self._sport} match or tournament kits both goalkeepers",
            )
        if format_name == practice_format and used > 2:
            raise ValidationError(
                practice_code or f"invalid_{self.spec.family}_keeper_kits_used",
                f"{practice_format.replace('-', ' ')} kits at most 2 " f"goalkeepers, not {used}",
            )

    def require_player_equipment(
        self,
        purpose: str,
        players: int,
        values: Mapping[str, object],
        *,
        purposes: tuple[str, ...] = ("match", "tournament"),
        noun: str = "player",
        **phrases: str,
    ) -> None:
        """Every competitive player carries the named equipment.

        Each ``item="carries a stick"`` phrase names the item
        and how a player carries it; the count rides in the
        book leaf's own locals under ``<item>_used``, checked
        in declaration order under the family's
        ``<first purpose>_needs_<item>`` code. A skating family
        declares its competitive purposes and its skaters or
        dancers instead; a championship-only item is a second
        call for that purpose alone.
        """
        if purpose not in purposes:
            return
        for item, phrase in phrases.items():
            if f"{item}_used" not in values:
                raise TypeError(f"require_player_equipment() got no local value for {item!r}")
            used = cast(int, values[f"{item}_used"])
            if used < players:
                self._refuse(
                    f"{purposes[0]}_needs_{item}",
                    f"every {noun} in {self._article} {self._sport} {purpose} "
                    f"{phrase}: {used} for {players} {noun}s",
                )

    def require_match_balls(
        self,
        purpose: str,
        values: Mapping[str, object],
        maximum: int,
        minimum: int = 2,
        *,
        item: str = "balls",
        wind: bool = True,
    ) -> None:
        """The declared wind and balls, checked together in
        the order the leaves declared them: the wind inside
        ``0..60`` knots (where the family declares wind), the
        balls (pucks, rings) used inside ``1..maximum``, then
        a competitive game keeps at least ``minimum`` in
        play, never a single ball chased out of the rink. The
        counts ride in the book leaf's own locals."""
        ranges: dict[str, tuple[int, int]] = {"wind_knots": (0, 60)} if wind else {}
        ranges[f"{item}_used"] = (1, maximum)
        self.require_ranges_from(values, **ranges)
        used = cast(int, values[f"{item}_used"])
        if purpose in {"match", "tournament"} and used < minimum:
            self._refuse(
                f"match_needs_{item}",
                f"{self._article} {self._sport} match or tournament keeps "
                f"at least {minimum} {item} in play",
            )

    def require_resurfaced_ice(
        self,
        purpose: str,
        ice_resurfaced: bool,
        purposes: tuple[str, ...] = ("match", "tournament"),
        verb: str = "played",
    ) -> None:
        """A competitive game is played (or skated) on resurfaced
        ice, declared before the first segment, never assumed."""
        if purpose in purposes and not ice_resurfaced:
            self._refuse(
                f"{purposes[0]}_needs_resurfaced_ice",
                f"{self._article} {self._sport} {purpose} is {verb} on resurfaced ice",
            )

    def require_junior_helmets(
        self, youngest_age: int, helmet_age: int, helmets_used: int, players: int
    ) -> None:
        """Every under-age player wears a helmet, declared
        youngest or not."""
        if 0 < youngest_age < helmet_age and helmets_used < players:
            self._refuse(
                "junior_needs_helmets",
                f"every under-{helmet_age} {self._sport} player wears a helmet: "
                f"{helmets_used} for {players} players",
            )

    def require_officials_from(
        self,
        values: Mapping[str, object],
        officials: str,
        purposes: tuple[str, ...] = ("match", "tournament"),
        *,
        distinct: bool = True,
        distinct_code: str = "",
        coach: bool = False,
    ) -> None:
        """The officials a competitive game names, from locals.

        Each token names a role whose cleaned name rides in the
        book leaf's locals under ``clean_<role>`` (the second
        official, the technical officials, the music operator
        and the goal judge shorten to ``clean_second`` and the
        like); a bare role is required for every competitive
        purpose, ``role:purpose`` only for that one. Order,
        distinctness and codes are :meth:`require_officials`'.
        A family declaring ``coach`` names its coach for a
        coaching or advanced session first, as its leaf did.
        """
        picked = self._picked(values, "clean_purpose", "require_officials_from()")
        if coach:
            coaching = self._picked(values, "clean_level clean_coach", "require_officials_from()")
            level, name = cast(str, coaching["clean_level"]), cast(str, coaching["clean_coach"])
            self.require_coach(cast(str, picked["clean_purpose"]), level, name)
        declared: dict[str, str | tuple[str, tuple[str, ...]]] = {}
        for token in officials.split():
            role, _, only = token.partition(":")
            local = _OFFICIAL_ALIASES.get(role, f"clean_{role}")
            if local not in values:
                raise TypeError(f"require_officials_from() got no local value for {role!r}")
            name = cast(str, values[local])
            declared[role] = (name, (only,)) if only else (name, purposes)
        self.require_officials(
            cast(str, picked["clean_purpose"]),
            distinct=distinct,
            distinct_code=distinct_code,
            **declared,
        )

    def require_window(
        self,
        values: Mapping[str, object],
        playing_minutes: int,
        description: str,
        purposes: tuple[str, ...] = ("match", "tournament"),
        breaks: tuple[int, int] = (20, 30),
    ) -> None:
        """Bound the window, then hold a competitive game to it.

        The cleaned purpose and the window ride in the book
        leaf's locals; a competitive window holds the playing
        time plus its breaks (the first purpose's, then the
        second's), refused whole when shorter.
        """
        picked = self._picked(values, "clean_purpose starts_at ends_at", "require_window()")
        purpose = cast(str, picked["clean_purpose"])
        starts_at = cast(str, picked["starts_at"])
        ends_at = cast(str, picked["ends_at"])
        venue_common.parse_booking_window(self.spec, starts_at, ends_at)
        if purpose not in purposes:
            return
        break_minutes = breaks[0] if purpose == purposes[0] else breaks[1]
        needed = timedelta(minutes=playing_minutes + break_minutes)
        window = parse_datetime(ends_at, "ends_at") - parse_datetime(starts_at, "starts_at")
        if window < needed:
            self._refuse(
                "window_too_short",
                f"a {description} {purpose} needs at least "
                f"{int(needed.total_seconds() // 60)} minutes on {self.spec.unit}",
            )

    def require_ice_surface(
        self,
        values: Mapping[str, object],
        *,
        size: str = "championship",
        synthetic_code: str = "",
        small: str = "standard or training",
    ) -> None:
        """Natural ice is outdoor ice; synthetic ice is small ice.

        The cleaned kind, size and surface ride in the create
        leaf's locals. A family whose largest size or synthetic
        code breaks the convention declares its own.
        """
        picked = self._picked(
            values, "clean_kind clean_size clean_surface", "require_ice_surface()"
        )
        if picked["clean_surface"] == "natural-ice" and picked["clean_kind"] != "outdoor":
            self._refuse(
                "natural_ice_needs_outdoor",
                f"a natural-ice {self._sport} {self.spec.unit} is an " f"outdoor {self.spec.unit}",
            )
        if picked["clean_surface"] == "synthetic-ice" and picked["clean_size"] == size:
            self._refuse(
                synthetic_code or f"synthetic_ice_needs_small_{self.spec.unit}",
                f"a synthetic-ice {self._sport} {self.spec.unit} is a " f"{small} {self.spec.unit}",
            )

    def require_music(
        self,
        purpose: str,
        declared: bool,
        purposes: tuple[str, ...],
        tail: str,
    ) -> None:
        """A competitive program skates to declared, cleared music."""
        if purpose in purposes and not declared:
            self._refuse(
                f"{purposes[0]}_needs_music",
                f"{self._article} {self._sport} {purpose} {tail}",
            )

    def require_carried(
        self,
        venue: dict[str, object],
        values: Mapping[str, object],
        item: str,
        *,
        exceed: bool = False,
    ) -> None:
        """The goals, houses or targets a booking asks for are
        the ones the venue carries, refused whole beyond them;
        a family whose code asks rather than carries passes
        ``exceed`` for its established spelling."""
        if f"{item}_used" not in values:
            raise TypeError(f"require_carried() got no local value for {item!r}")
        used = cast(int, values[f"{item}_used"])
        carried = venue[item]
        if used > cast(int, carried):
            self._refuse(
                f"{item}_{'exceed' if exceed else 'beyond'}_{self.spec.unit}",
                f"{self.spec.unit} {venue['code']} carries {carried} "
                f"{item[:-1]}(s), not {used}",
            )

    def require_championship_venue(
        self, venue: dict[str, object], purpose: str, size: str, verb: str = "skated"
    ) -> None:
        """A championship is skated (or danced) on a championship
        rink, never a standard or training one."""
        if purpose == "championship" and size != "championship":
            self._refuse(
                f"championship_needs_championship_{self.spec.unit}",
                f"{self.spec.unit} {venue['code']} is a {size} {self.spec.unit}; "
                f"a championship is {verb} on a championship {self.spec.unit}",
            )

    def require_resurfacer(self, venue: dict[str, object], ice_resurfaced: bool) -> None:
        """Declared resurfaced ice needs the venue's resurfacer."""
        if ice_resurfaced and not venue["resurfacer"]:
            self._refuse(
                "resurfaced_needs_resurfacer",
                f"{self.spec.unit} {venue['code']} has no ice resurfacer",
            )

    def require_format_size(
        self,
        venue: dict[str, object],
        values: Mapping[str, object],
        *rules: str,
    ) -> None:
        """The format is played on the size of venue it needs.

        Each rule is ``formats:wrong-sizes:code:tail`` naming
        the formats, the sizes they refuse, the family's code
        suffix and the message tail after the venue's own size
        (``{format}`` rides in the tail where the family names
        the format it was asked for); rules check in order.
        """
        picked = self._picked(values, "clean_format", "require_format_size()")
        format_name = cast(str, picked["clean_format"])
        size = str(venue[f"{self.spec.unit}_size"])
        for rule in rules:
            formats, wrong_sizes, code, tail = rule.split(":", 3)
            if format_name in formats.split() and size in wrong_sizes.split():
                self._refuse(
                    code,
                    f"{self.spec.unit} {venue['code']} is a {size} {self.spec.unit}; "
                    + tail.format(format=format_name),
                )

    def require_dimensions(
        self,
        values: Mapping[str, object],
        key: str,
        capacity: dict[str, tuple[int, int]],
        length: dict[str, tuple[int, int]],
        width: dict[str, tuple[int, int]] | None = None,
        **extra: dict[str, tuple[int, int]],
    ) -> None:
        """The venue's capacity and dimensions held to the ranges
        its kind or size allows, in that order, with any further
        declared dimensions (a track, its lanes) after them."""
        ranges = {"capacity": capacity, "length_cm": length}
        if width is not None:
            ranges["width_cm"] = width
        self.require_kind_ranges(key, values, **ranges, **extra)

    def require_pair(
        self,
        values: Mapping[str, object],
        key: str,
        item: str,
        full: str,
        noun: str = "",
    ) -> None:
        """A venue carries one or two goals (houses, post sets);
        a full-size venue carries the pair, never a single."""
        if item not in values:
            raise TypeError(f"require_pair() got no local value for {item!r}")
        count = cast(int, values[item])
        require_range(self.spec, count, 1, 2, item)
        if key in full.split() and count != 2:
            article = "an" if key[:1] in "aeiou" else "a"
            raise ValidationError(
                f"invalid_{self.spec.family}_{item}",
                f"{article} {key} {self._sport} {self.spec.unit} carries 2 "
                f"{noun or item.replace('_', ' ')}, not {count}",
            )
