"""Input validation shared by every domain module.

Rules here fail loudly with typed errors. Nothing is clamped, defaulted, or
quietly corrected: a marina office would rather see an error at entry time
than a wrong invoice at the end of the month.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import date, datetime
from typing import cast

from harborlog.errors import ValidationError

_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_CODE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*$")


def require_text(value: str, field: str, *, max_length: int = 200) -> str:
    text = value.strip()
    if not text:
        raise ValidationError("blank_field", f"{field} must not be blank")
    if len(text) > max_length:
        raise ValidationError("field_too_long", f"{field} must be at most {max_length} characters")
    return text


def require_optional_name(value: str, code: str, field: str) -> str:
    """An optional person's name: trimmed, at most 120 characters.

    Empty is allowed (the caller decides whether the booking needs
    the person named); a non-string or an over-long name is refused
    whole under the family's own error code.
    """
    if not isinstance(value, str) or len(value.strip()) > 120:
        raise ValidationError(code, f"{field} must be a name of at most 120 characters")
    return value.strip()


def require_email(value: str) -> str:
    email = require_text(value, "email", max_length=254)
    if not _EMAIL.match(email):
        raise ValidationError("invalid_email", f"email is not a valid address: {email!r}")
    return email.lower()


def require_code(value: str, field: str) -> str:
    code = require_text(value, field, max_length=32)
    if not _CODE.match(code):
        raise ValidationError(
            "invalid_code", f"{field} may contain letters, digits, '-' and '_': {code!r}"
        )
    return code


def require_whole_number(value: int, code: str, message: str) -> int:
    """A true integer, never a bool dressed as one."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValidationError(code, message)
    return value


def require_int_range(
    value: int, low: int, high: int, code: str, not_whole: str, out_of_range: str
) -> int:
    """A whole number inside ``low..high`` inclusive, refused whole
    outside it rather than clamped to the nearest bound."""
    checked = require_whole_number(value, code, not_whole)
    if not low <= checked <= high:
        raise ValidationError(code, out_of_range)
    return checked


def require_int(value: int, field: str) -> int:
    """A true integer under the shared ``invalid_integer`` refusal."""
    return require_whole_number(value, "invalid_integer", f"{field} must be an integer")


def require_cents(value: int, field: str, *, positive: bool = False) -> int:
    """An integer amount of cents; bools are not amounts."""
    checked = require_int(value, field)
    return require_positive(checked, field) if positive else require_non_negative(checked, field)


def require_int_between(value: int, field: str, low: int, high: int, code: str) -> int:
    """An integer inside ``low..high``, refused under the family's code."""
    checked = require_int(value, field)
    if not low <= checked <= high:
        raise ValidationError(code, f"{field} must be between {low} and {high}")
    return checked


def require_fuel_percent(value: int, field: str) -> int:
    """A whole fuel percentage, 0 (empty) to 100 (full)."""
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 100:
        raise ValidationError(
            "invalid_fuel_percent", f"{field} must be a whole percent between 0 and 100"
        )
    return value


def require_positive(value: int, field: str) -> int:
    if isinstance(value, bool) or value <= 0:
        raise ValidationError("not_positive", f"{field} must be a positive integer")
    return value


def require_non_negative(value: int, field: str) -> int:
    if isinstance(value, bool) or value < 0:
        raise ValidationError("negative_value", f"{field} must not be negative")
    return value


def require_amounts(values: Mapping[str, object], declared: str) -> None:
    """Declared amounts held in order: ``+field`` must be positive,
    a bare field merely non-negative, each refused whole."""
    for token in declared.split():
        positive = token.startswith("+")
        field = token[1:] if positive else token
        if field not in values:
            raise TypeError(f"require_amounts() got no local value for {field!r}")
        value = values[field]
        if positive:
            require_positive(cast(int, value), field)
        else:
            require_non_negative(cast(int, value), field)


def require_choice(value: str, field: str, choices: tuple[str, ...]) -> str:
    if value not in choices:
        allowed = ", ".join(choices)
        raise ValidationError("invalid_choice", f"{field} must be one of: {allowed}")
    return value


def require_choices(
    **fields: tuple[str, tuple[str, ...]],
) -> tuple[str, ...]:
    """Several choice fields checked together, in declaration
    order, returned in the same order for unpacking."""
    return tuple(
        require_choice(value, field, choices) for field, (value, choices) in fields.items()
    )


def parse_date(value: str, field: str) -> date:
    try:
        parsed = date.fromisoformat(value.strip())
    except ValueError:
        raise ValidationError(
            "invalid_date", f"{field} must be an ISO date (YYYY-MM-DD): {value!r}"
        ) from None
    if parsed.isoformat() != value.strip():
        raise ValidationError(
            "invalid_date", f"{field} must be an ISO date (YYYY-MM-DD): {value!r}"
        )
    return parsed


def require_day(value: date, field: str, *, iso_hint: bool = False) -> date:
    """A calendar day, never a datetime.

    ``datetime`` is a ``date`` subclass; a timestamp where a day is
    meant would silently compare against the wrong boundary, so it
    is refused whole. ``iso_hint`` spells the expected format in
    the refusal, for fields the caller supplies as a day.
    """
    if isinstance(value, datetime) or not isinstance(value, date):
        hint = " (YYYY-MM-DD)" if iso_hint else ""
        raise ValidationError("invalid_date", f"{field} must be a date{hint}")
    return value


def require_today(today: date | None = None, field: str = "today") -> date:
    """Validate an injectable ``today``, defaulting to the real one."""
    return date.today() if today is None else require_day(today, field, iso_hint=True)


def coerce_day(value: date | str | None, field: str) -> date:
    """A calendar day from a date or ISO string; datetimes are refused.

    ``None`` means today, matching the optional day arguments the
    families expose.
    """
    if value is None:
        return date.today()
    if isinstance(value, datetime):
        raise ValidationError("invalid_date", f"{field} must be a date, not a datetime")
    if isinstance(value, date):
        return value
    return parse_date(value, field)


def require_interval(start: date, end: date, *, start_field: str = "start") -> None:
    if end <= start:
        raise ValidationError(
            "invalid_interval",
            f"end must be after {start_field} (got {start.isoformat()} to {end.isoformat()})",
        )


def require_actor(actor: str) -> str:
    return require_text(actor, "actor", max_length=80)


def escape_like(term: str) -> str:
    """Escape LIKE wildcards so a search term matches literally."""
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
