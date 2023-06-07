"""Text rendering for CLI results. Formatting only; no derivations."""

from __future__ import annotations

import json


def render_json(payload: object) -> str:
    return json.dumps(payload, indent=2, sort_keys=True, default=str)


def _scalar(value: object) -> str:
    if value is None:
        return "-"
    if isinstance(value, bool):
        return "yes" if value else "no"
    return str(value)


def render_text(payload: object) -> str:
    if isinstance(payload, list):
        if not payload:
            return "(none)"
        return "\n".join(_render_row(item) for item in payload)
    if isinstance(payload, dict):
        lines = []
        for key in sorted(payload):
            value = payload[key]
            if isinstance(value, (dict, list)):
                lines.append(f"{key}:")
                lines.append(_indent(render_text(value)))
            else:
                lines.append(f"{key}: {_scalar(value)}")
        return "\n".join(lines)
    return _scalar(payload)


def _render_row(item: object) -> str:
    if isinstance(item, dict):
        parts = [
            f"{key}={_scalar(value)}"
            for key, value in sorted(item.items())
            if not isinstance(value, (dict, list))
        ]
        return "  ".join(parts)
    return _scalar(item)


def _indent(text: str) -> str:
    return "\n".join(f"  {line}" for line in text.splitlines())
