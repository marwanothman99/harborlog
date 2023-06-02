"""Input validation shared by every domain module.

Rules here fail loudly with typed errors. Nothing is clamped, defaulted, or
quietly corrected: a marina office would rather see an error at entry time
than a wrong invoice at the end of the month.
"""

from __future__ import annotations

import re
from datetime import date

from moorwise.errors import ValidationError

_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_CODE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*$")


def require_text(value: str, field: str, *, max_length: int = 200) -> str:
    text = value.strip()
    if not text:
        raise ValidationError("blank_field", f"{field} must not be blank")
    if len(text) > max_length:
        raise ValidationError(
            "field_too_long", f"{field} must be at most {max_length} characters"
        )
    return text


def optional_text(value: str | None, field: str, *, max_length: int = 500) -> str:
    if value is None:
        return ""
    return require_text(value, field, max_length=max_length) if value.strip() else ""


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


def require_positive(value: int, field: str) -> int:
    if isinstance(value, bool) or value <= 0:
        raise ValidationError("not_positive", f"{field} must be a positive integer")
    return value


def require_non_negative(value: int, field: str) -> int:
    if isinstance(value, bool) or value < 0:
        raise ValidationError("negative_value", f"{field} must not be negative")
    return value


def require_choice(value: str, field: str, choices: tuple[str, ...]) -> str:
    if value not in choices:
        allowed = ", ".join(choices)
        raise ValidationError("invalid_choice", f"{field} must be one of: {allowed}")
    return value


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
