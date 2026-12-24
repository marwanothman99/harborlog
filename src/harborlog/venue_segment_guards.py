"""Segment-shape booking gates bound to one family's spec.

Split out of ``venue_match_guards`` at its line cap: a competitive
game is played over its declared segments of declared minutes, and
extra time and a shootout belong to a tournament. Inherited by
``VenueBookings`` through ``MatchGuards``; error codes keep each
family's established suffixes.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping
from typing import cast

from harborlog.errors import ValidationError
from harborlog.venue_guards import require_range
from harborlog.venue_sport_guards import SportGuards

_SEGMENT_WORDS = {2: "two", 3: "three", 4: "four", 6: "six"}


def _choice_words(choices: Collection[int]) -> str:
    """``8, 10 or 12``: the declared minutes, read aloud."""
    words = [str(choice) for choice in sorted(choices)]
    if len(words) == 1:
        return words[0]
    return ", ".join(words[:-1]) + f" or {words[-1]}"


class SegmentGuards(SportGuards):
    """The segment shape of a match, checked the same way per family."""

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
