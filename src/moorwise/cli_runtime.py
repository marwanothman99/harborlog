"""CLI runtime support: structured logging, error log, config resolution.

Split out of ``cli`` so the entry point module stays focused on parser
construction and ``main``. The names are
re-exported from ``moorwise.cli`` for existing callers and tests.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from datetime import datetime, timezone

from moorwise.config import choose_config_path, load_config
from moorwise.errors import EnvironmentProblem, ValidationError


class JsonLogFormatter(logging.Formatter):
    """One JSON object per log line, for log collectors.

    Carries the structured fields the CLI attaches to each record
    (``event``, ``command``, ``action``, ``outcome``) alongside the
    human message, so a line is parseable without regexes.
    """

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, object] = {
            "timestamp": datetime.fromtimestamp(record.created, timezone.utc).strftime(
                "%Y-%m-%dT%H:%M:%SZ"
            ),
            "level": record.levelname.lower(),
            "logger": record.name,
            "event": getattr(record, "event", "log"),
            "message": record.getMessage(),
        }
        for field in ("command", "action", "outcome"):
            value = getattr(record, field, None)
            if value is not None:
                payload[field] = value
        return json.dumps(payload, sort_keys=True)


def _configure_logging(*, verbose: bool, log_format: str) -> logging.Logger:
    """Point the ``moorwise`` logger at stderr in the chosen format.

    Replaces any handler a previous ``main`` call installed, so repeated
    in-process calls never duplicate lines. Text format is unchanged
    from the original ``basicConfig`` layout.
    """
    logger = logging.getLogger("moorwise")
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        handler.close()
    handler = logging.StreamHandler(sys.stderr)
    if log_format == "json":
        handler.setFormatter(JsonLogFormatter())
    else:
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    logger.addHandler(handler)
    logger.setLevel(logging.INFO if verbose else logging.WARNING)
    return logging.getLogger("moorwise.cli")


def _log_outcome(logger: logging.Logger, args: argparse.Namespace, outcome: str) -> None:
    logger.info(
        "command=%s action=%s outcome=%s",
        args.command,
        args.action,
        outcome,
        extra={
            "event": "command_outcome",
            "command": args.command,
            "action": args.action,
            "outcome": outcome,
        },
    )


def _append_error_log(
    path: str,
    args: argparse.Namespace,
    *,
    code: str,
    message: str,
    exit_status: int,
) -> None:
    """Append one JSON line for a failed command to the error log.

    Only the stable code, human message, command/action, and exit
    status are recorded — never argv, the actor token, or other
    secrets; the token is also scrubbed from the message itself in
    case a validation error echoed it. A log that cannot be written
    warns on stderr but never masks the command's own outcome. New
    files are created mode 0600, like the database.
    """
    if not path:
        return
    token = getattr(args, "actor_token", "")
    if token:
        message = message.replace(token, "[redacted]")
    record = {
        "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "level": "error",
        "event": "command_failed",
        "code": code,
        "message": message,
        "command": args.command,
        "action": args.action,
        "exit_status": exit_status,
    }
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        try:
            os.write(fd, (json.dumps(record, sort_keys=True) + "\n").encode())
        finally:
            os.close(fd)
    except OSError as exc:
        print(f"warning: cannot write error log {path}: {exc}", file=sys.stderr)


def _resolve_config(args: argparse.Namespace) -> None:
    """Fill absent global options from environment, then config file.

    Flags already parsed win; each remaining option takes its
    environment variable when set, then the config-file value, then
    the built-in default. ``--error-log ""`` and an empty
    ``$MOORWISE_ERROR_LOG`` explicitly disable a config error log.
    Raises the config module's typed errors for a named-but-missing
    or invalid file.
    """
    path, required = choose_config_path(args.config, os.environ)
    config = load_config(path, required=required)
    if args.db is None:
        args.db = os.environ.get("MOORWISE_DB") or config.db or "moorwise.db"
    if args.actor is None:
        args.actor = os.environ.get("MOORWISE_ACTOR") or config.actor or "local-owner"
    if args.json is None:
        args.json = config.json if config.json is not None else False
    if args.log_format is None:
        args.log_format = config.log_format or "text"
    if args.error_log is None:
        env_error_log = os.environ.get("MOORWISE_ERROR_LOG")
        args.error_log = env_error_log if env_error_log is not None else (config.error_log or "")
    _resolve_actor_token(args)


def _resolve_actor_token(args: argparse.Namespace) -> None:
    """Resolve the actor token without putting it on argv.

    Precedence: ``--actor-token-file`` (a private file, the preferred
    route), then ``--actor-token``, then ``$MOORWISE_ACTOR_TOKEN``.
    The file must be a regular file with no group/other permissions
    and hold one non-empty line; anything else is a typed exit-2
    error and the token value is never echoed in the message.
    """
    token_file = getattr(args, "actor_token_file", None)
    if token_file:
        if args.actor_token is not None:
            raise ValidationError(
                "actor_token_conflict",
                "--actor-token and --actor-token-file cannot be combined",
            )
        args.actor_token = _read_token_file(token_file)
    elif args.actor_token is None:
        args.actor_token = os.environ.get("MOORWISE_ACTOR_TOKEN", "")


def _read_token_file(path: str) -> str:
    try:
        info = os.stat(path)
    except OSError as exc:
        raise EnvironmentProblem(
            "actor_token_file_unusable", f"cannot read actor token file {path}: {exc.strerror}"
        ) from exc
    if not os.path.isfile(path) or info.st_size > 4096:
        raise EnvironmentProblem(
            "actor_token_file_unusable", f"actor token file {path} is not a small regular file"
        )
    if info.st_mode & 0o077:
        raise EnvironmentProblem(
            "actor_token_file_permissions",
            f"actor token file {path} must have mode 0600 or stricter",
        )
    try:
        with open(path, encoding="utf-8") as handle:
            token = handle.read().rstrip("\r\n")
    except (OSError, UnicodeDecodeError) as exc:
        raise EnvironmentProblem(
            "actor_token_file_unusable", f"cannot read actor token file {path}"
        ) from exc
    if not token.strip() or "\n" in token or "\r" in token:
        raise ValidationError(
            "actor_token_file_invalid", f"actor token file {path} must hold one token line"
        )
    return token
