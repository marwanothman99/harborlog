"""Optional TOML configuration file for the global CLI options.

Precedence, highest first: command-line flag, environment variable,
config file, built-in default. The file is looked up at ``--config
PATH``, else ``$MOORWISE_CONFIG``, else
``$XDG_CONFIG_HOME/harborlog/config.toml`` (or
``~/.config/harborlog/config.toml``). A missing default file is fine;
a missing explicitly named file is an error, because the operator
asked for it by name.

Only the five non-secret global options may be set here: ``db``,
``actor``, ``json``, ``log_format``, and ``error_log``. The actor
token is deliberately not configurable from a file that tends to be
committed or shared; it stays in the environment. Unknown keys,
wrong types, and malformed TOML are typed errors, never silently
ignored or corrected.

Python 3.11+ parses with the standard-library ``tomllib``. Python
3.10 has no TOML parser in the standard library and this project
takes no runtime dependencies, so a minimal parser below covers the
flat ``key = value`` subset a config file needs (strings, booleans,
comments) and refuses anything richer with a line number.
"""

from __future__ import annotations

import json
import re
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

from harborlog.errors import EnvironmentProblem, ValidationError

if sys.version_info >= (3, 11):
    import tomllib
else:  # pragma: no cover - exercised only on Python 3.10
    tomllib = None

# A config file is a handful of lines; anything larger is not one.
MAX_CONFIG_BYTES = 64 * 1024

_STRING_KEYS = {"db", "actor", "log_format", "error_log"}
_KNOWN_KEYS = _STRING_KEYS | {"json"}
_KEY_PATTERN = re.compile(r"[A-Za-z_][A-Za-z0-9_-]*")


@dataclass(frozen=True)
class FileConfig:
    """Validated config-file values; ``None`` means not set in the file."""

    db: str | None = None
    actor: str | None = None
    json: bool | None = None
    log_format: str | None = None
    error_log: str | None = None


def default_config_path(environ: Mapping[str, str]) -> Path:
    """Where the config file lives when nobody named one."""
    xdg = environ.get("XDG_CONFIG_HOME", "")
    base = Path(xdg) if xdg else Path.home() / ".config"
    return base / "harborlog" / "config.toml"


def choose_config_path(flag_value: str | None, environ: Mapping[str, str]) -> tuple[Path, bool]:
    """Resolve ``--config`` / ``$MOORWISE_CONFIG`` / the default path.

    Returns the path and whether it was named explicitly (and so must
    exist). An empty flag or variable counts as not named.
    """
    if flag_value:
        return Path(flag_value), True
    env_value = environ.get("MOORWISE_CONFIG", "")
    if env_value:
        return Path(env_value), True
    return default_config_path(environ), False


def load_config(path: Path, *, required: bool) -> FileConfig:
    """Read and validate one config file.

    A missing file is an empty config when ``required`` is false (the
    default location) and a typed error when the operator named it.
    """
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        if required:
            raise EnvironmentProblem("config_not_found", f"config file not found: {path}") from None
        return FileConfig()
    except OSError as exc:
        raise EnvironmentProblem(
            "config_unreadable", f"cannot read config file {path}: {exc}"
        ) from None
    if len(raw) > MAX_CONFIG_BYTES:
        raise ValidationError(
            "config_too_large",
            f"config file {path} is {len(raw)} bytes; the limit is {MAX_CONFIG_BYTES}",
        )
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise ValidationError("config_invalid", f"config file {path} is not valid UTF-8") from None
    return _validate(_parse(text, path), path)


def _parse(text: str, path: Path) -> dict[str, object]:
    if tomllib is not None:
        try:
            parsed: dict[str, object] = tomllib.loads(text)
        except tomllib.TOMLDecodeError as exc:
            raise ValidationError(
                "config_invalid", f"config file {path} is not valid TOML: {exc}"
            ) from None
        return parsed
    return _parse_flat_toml(text, path)  # pragma: no cover - Python 3.10


def _parse_flat_toml(text: str, path: Path) -> dict[str, object]:
    """Minimal flat ``key = value`` TOML subset for Python 3.10.

    Accepts bare keys with string (basic or literal) and boolean
    values, blank lines, and ``#`` comments. Tables, arrays, numbers
    used as values for known keys, and anything else are refused by
    the caller or here with the offending line number; the line's
    content is never echoed, so a stray secret cannot leak into logs.
    """

    def invalid(lineno: int, detail: str) -> ValidationError:
        return ValidationError("config_invalid", f"config file {path} line {lineno}: {detail}")

    values: dict[str, object] = {}
    for lineno, raw_line in enumerate(text.splitlines(), start=1):
        line = _strip_comment(raw_line).strip()
        if not line:
            continue
        key, separator, rest = line.partition("=")
        key = key.strip()
        rest = rest.strip()
        if not separator or not _KEY_PATTERN.fullmatch(key) or not rest:
            raise invalid(lineno, "expected 'key = value'")
        if key in values:
            raise invalid(lineno, f"duplicate key {key!r}")
        values[key] = _parse_flat_value(rest, lineno, invalid)
    return values


def _strip_comment(line: str) -> str:
    """Drop a trailing ``#`` comment that is outside any string."""
    quote = ""
    escaped = False
    for index, char in enumerate(line):
        if escaped:
            escaped = False
        elif quote == '"' and char == "\\":
            escaped = True
        elif quote and char == quote:
            quote = ""
        elif not quote and char in "\"'":
            quote = char
        elif not quote and char == "#":
            return line[:index]
    return line


def _parse_flat_value(
    rest: str, lineno: int, invalid: Callable[[int, str], ValidationError]
) -> object:
    if rest in ("true", "false"):
        return rest == "true"
    if rest.startswith('"'):
        try:
            value = json.loads(rest)
        except json.JSONDecodeError:
            raise invalid(lineno, "malformed string value") from None
        if not isinstance(value, str):
            raise invalid(lineno, "unsupported value")
        return value
    if rest.startswith("'") and rest.endswith("'") and len(rest) >= 2:
        inner = rest[1:-1]
        if "'" in inner:
            raise invalid(lineno, "malformed string value")
        return inner
    raise invalid(lineno, "unsupported value; config values are strings or booleans")


def _validate(values: dict[str, object], path: Path) -> FileConfig:
    unknown = sorted(set(values) - _KNOWN_KEYS)
    if unknown:
        raise ValidationError(
            "config_unknown_key",
            f"config file {path} sets unknown key(s): {', '.join(unknown)}; "
            f"known keys are: {', '.join(sorted(_KNOWN_KEYS))}",
        )

    def string_value(key: str) -> str | None:
        value = values.get(key)
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValidationError(
                "config_invalid_value",
                f"config file {path}: {key} must be a string",
            )
        return value

    db = string_value("db")
    if db is not None and not db.strip():
        raise ValidationError("config_invalid_value", f"config file {path}: db must not be blank")
    actor = string_value("actor")
    if actor is not None and not actor.strip():
        raise ValidationError(
            "config_invalid_value", f"config file {path}: actor must not be blank"
        )
    log_format = string_value("log_format")
    if log_format is not None and log_format not in ("text", "json"):
        raise ValidationError(
            "config_invalid_value",
            f"config file {path}: log_format must be 'text' or 'json'",
        )
    json_value = values.get("json")
    if json_value is not None and not isinstance(json_value, bool):
        raise ValidationError(
            "config_invalid_value", f"config file {path}: json must be true or false"
        )
    return FileConfig(
        db=db,
        actor=actor,
        json=json_value if isinstance(json_value, bool) else None,
        log_format=log_format,
        error_log=string_value("error_log"),
    )
