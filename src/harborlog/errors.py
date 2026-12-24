"""Typed errors with stable codes and a documented exit-status contract.

Exit statuses, applied by every CLI handler:
    0  the question was answered
    1  a negative or partial answer (not found, conflict, wrong state)
    2  unusable input or environment (validation, unreadable database)
"""

from __future__ import annotations


class MoorwiseError(Exception):
    """Base error carrying a stable machine-readable code."""

    exit_status: int = 2

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message

    def as_dict(self) -> dict[str, str]:
        return {"error": self.code, "message": self.message}


class ValidationError(MoorwiseError):
    """Input that cannot be accepted as given; never silently corrected."""

    exit_status = 2


class NotFoundError(MoorwiseError):
    """A referenced record does not exist."""

    exit_status = 1


class ConflictError(MoorwiseError):
    """The request collides with existing state (overlap, duplicate key)."""

    exit_status = 1


class StateError(MoorwiseError):
    """The record exists but its state forbids the transition."""

    exit_status = 1


class EnvironmentProblem(MoorwiseError):
    """The database or filesystem is unusable for this operation."""

    exit_status = 2
