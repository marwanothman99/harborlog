"""Match-shape booking gates bound to one family's spec.

Split out of ``venue_sport_guards`` at its line cap: the coach,
official and window gates stay there, the segment, extra-time,
shootout, goal, keeper-kit and per-player equipment gates the
court, pitch and rink families refuse in the same shape live
here, inherited by ``VenueBookings`` through ``MatchGuards``.
Error codes keep each family's established suffixes; the few
families whose code differs pass it explicitly.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping
from typing import cast

from moorwise.errors import ValidationError
from moorwise.venue_guards import require_ceiling, require_floodlit, require_range
from moorwise.venue_sport_guards import SportGuards

_SEGMENT_WORDS = {2: "two", 3: "three", 4: "four", 6: "six"}


def _choice_words(choices: Collection[int]) -> str:
    """``8, 10 or 12``: the declared minutes, read aloud."""
    words = [str(choice) for choice in sorted(choices)]
    if len(words) == 1:
        return words[0]
    return ", ".join(words[:-1]) + f" or {words[-1]}"


class MatchGuards(SportGuards):
    """The shape of a match, checked the same way per family.

    A competitive game is played over its declared segments of
    declared minutes, extra time and a shootout belong to a
    tournament, the format uses its goals and kits both
    goalkeepers, a masters division declares a masters youngest
    player, and every competitive (or junior) player carries
    the equipment the family names.
    """

    @property
    def _article(self) -> str:
        return "an" if self._sport[:1] in "aeiou" else "a"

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
        self.require_officials(purpose, distinct=distinct, distinct_code=distinct_code, **officials)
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
        kind: str,
        ceiling: tuple[int, int],
        **capped: int,
    ) -> None:
        """The venue shell gates together, in the usual order.

        The ceiling height and floodlit flag ride in the create
        leaf's own locals; the indoor ceiling is held to the hall
        built, the declared counts to their maxima, and
        floodlights belong outdoors. Families whose shell gates
        interleave their own checks keep the separate calls.
        """
        picked = self._picked(values, "ceiling_cm floodlit", "require_venue_shell()")
        require_ceiling(self.spec, kind, cast(int, picked["ceiling_cm"]), *ceiling)
        self.require_capped(values, **capped)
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

    def require_segments(
        self, purpose: str, count: int, segment: str, expected: int, maximum: int = 0
    ) -> None:
        """The segments a game is played over, checked together.

        The count is a whole number in ``1..maximum`` (the
        competitive count where the family declares no longer
        practice shape), and a match or tournament is exactly
        ``expected`` halves, periods or quarters.
        """
        require_range(self.spec, count, 1, maximum or expected, segment)
        if purpose in {"match", "tournament"} and count != expected:
            raise ValidationError(
                f"invalid_{self.spec.family}_{segment}",
                f"{self._article} {self._sport} {purpose} is "
                f"{_SEGMENT_WORDS[expected]} {segment}, not {count}",
            )

    def require_extra_time_shootout(
        self,
        values: Mapping[str, object],
        choices: Collection[int],
        *,
        minutes: str = "extra_time_minutes",
        kind: str = "extra_time",
        flags: str = "penalty_shootout",
    ) -> None:
        """Extra time, its flags and the shootout together, in
        the usual order: the extra-time length, the flag types,
        then a shootout only after extra time in a tournament.
        The leaf's locals carry ``clean_purpose``,
        ``penalty_shootout`` and the minutes under ``minutes``;
        ``flags`` names any flags checked between the two, or
        is empty when they were checked earlier."""
        picked = self._picked(
            values, "clean_purpose penalty_shootout " + minutes, "require_extra_time_shootout()"
        )
        purpose = cast(str, picked["clean_purpose"])
        length = cast(int, picked[minutes])
        self.require_extra_time(purpose, length, choices, kind=kind)
        if flags:
            self.require_flags_from(values, flags)
        self.require_shootout(purpose, cast(bool, picked["penalty_shootout"]), length, kind=kind)

    def require_segment_shape(
        self,
        purpose: str,
        count: int,
        segment: str,
        expected: int,
        minutes: int,
        choices: Collection[int],
        *,
        maximum: int = 0,
    ) -> None:
        """The segment count and minutes together, in that order:
        a competitive game is exactly ``expected`` segments of a
        declared length."""
        self.require_segments(purpose, count, segment, expected, maximum=maximum)
        singular = {"halves": "half", "game_ends": "end"}.get(segment, segment.removesuffix("s"))
        self.require_segment_minutes(minutes, singular, choices)

    def require_segment_minutes(
        self,
        minutes: int,
        segment: str,
        choices: Collection[int],
        *,
        low: int = 0,
        high: int = 0,
        format_name: str = "",
    ) -> None:
        """A segment's minutes, held to the declared choices.

        The minutes are a whole number inside ``low..high``
        (the choices' own span where the family declares no
        wider practice range) and one of ``choices``; a family
        whose choices depend on the format names it, and its
        refusal reads the format's choices back.
        """
        field = f"{segment}_minutes"
        require_range(self.spec, minutes, low or min(choices), high or max(choices), field)
        if minutes not in choices:
            if format_name:
                allowed = ", ".join(str(choice) for choice in sorted(choices))
                message = (
                    f"{self._article} {self._sport} {format_name} {segment} is "
                    f"{allowed} minutes, not {minutes}"
                )
            else:
                message = (
                    f"{self._article} {self._sport} {segment} is "
                    f"{_choice_words(choices)} minutes, not {minutes}"
                )
            raise ValidationError(f"invalid_{self.spec.family}_{field}", message)

    def require_extra_time(
        self,
        purpose: str,
        minutes: int,
        choices: Collection[int],
        *,
        kind: str = "extra_time",
        code: str = "",
    ) -> None:
        """Extra time, checked together: a whole number inside
        the declared choices' span, one of the choices, and
        played only in a tournament. ``kind`` is the family's
        spelling (``overtime`` on the ice); ``code`` carries a
        family's differing invalid-minutes code."""
        field = f"{kind}_minutes"
        require_range(self.spec, minutes, 0, max(choices), field)
        if minutes not in choices:
            raise ValidationError(
                code or f"invalid_{self.spec.family}_{field}",
                f"{self._sport} {kind.replace('_', ' ')} is "
                f"{_choice_words(choices)} minutes, not {minutes}",
            )
        if minutes and purpose != "tournament":
            self._refuse(
                f"{kind}_needs_tournament",
                f"{kind.replace('_', ' ')} is played in a tournament, not a {purpose}",
            )

    def require_shootout(
        self, purpose: str, shootout: bool, extra_minutes: int, *, kind: str = "extra_time"
    ) -> None:
        """A penalty shootout settles a tournament, and only
        after its declared extra time."""
        if shootout and purpose != "tournament":
            self._refuse(
                "shootout_needs_tournament",
                f"a penalty shootout settles a tournament, not a {purpose}",
            )
        if shootout and not extra_minutes:
            self._refuse(
                f"shootout_needs_{kind}",
                f"a penalty shootout follows declared {kind.replace('_', ' ')}",
            )

    def require_goals_used(
        self, format_name: str, goals_used: int, expected: int | None, *, noun: str = "goal(s)"
    ) -> None:
        """The goals the format uses; ``expected`` is ``None``
        where the format may use either goal count."""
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
        match_code: str = "match_needs_keeper_kits",
        practice_code: str = "",
    ) -> None:
        """Both goalkeepers kitted in a competitive game, and
        practice at one goal kits at most the two goalkeepers
        it can field."""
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
        **phrases: str,
    ) -> None:
        """Every competitive player carries the named equipment.

        Each ``item="carries a stick"`` phrase names the item
        and how a player carries it; the count rides in the
        book leaf's own locals under ``<item>_used``, checked
        in declaration order under the family's
        ``match_needs_<item>`` code.
        """
        if purpose not in {"match", "tournament"}:
            return
        for item, phrase in phrases.items():
            if f"{item}_used" not in values:
                raise TypeError(f"require_player_equipment() got no local value for {item!r}")
            used = cast(int, values[f"{item}_used"])
            if used < players:
                self._refuse(
                    f"match_needs_{item}",
                    f"every player in {self._article} {self._sport} {purpose} "
                    f"{phrase}: {used} for {players} players",
                )

    def require_match_balls(
        self, purpose: str, used: int, minimum: int = 2, *, item: str = "balls"
    ) -> None:
        """A competitive game keeps its balls (or pucks) in
        play, never a single ball chased out of the rink."""
        if purpose in {"match", "tournament"} and used < minimum:
            self._refuse(
                f"match_needs_{item}",
                f"{self._article} {self._sport} match or tournament keeps "
                f"at least {minimum} {item} in play",
            )

    def require_resurfaced_ice(self, purpose: str, ice_resurfaced: bool) -> None:
        """A competitive game is played on resurfaced ice,
        declared before the first segment, never assumed."""
        if purpose in {"match", "tournament"} and not ice_resurfaced:
            self._refuse(
                "match_needs_resurfaced_ice",
                f"{self._article} {self._sport} {purpose} is played on resurfaced ice",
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
