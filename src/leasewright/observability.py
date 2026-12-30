"""Structured logs for a run that happens on someone's laptop or a nightly cron.

Logs are JSON lines through structlog, so a run can be grepped by command, actor
or failure code instead of by eye. They are silent by default and turned on with
``LEASEWRIGHT_LOG_LEVEL``.

Error tracking lives here too: an unexpected crash is written to the install's own
journal, and, when ``LEASEWRIGHT_SENTRY_DSN`` is set at runtime, reported to Sentry
through its SDK. The journal is the default because it works with no account anywhere;
the DSN is read per run, so an install that sets it starts reporting without a rebuild.
"""

from __future__ import annotations

import logging
import os
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import structlog

LOG_LEVEL_ENV_VAR = "LEASEWRIGHT_LOG_LEVEL"
SENTRY_DSN_ENV_VAR = "LEASEWRIGHT_SENTRY_DSN"


def configure_logging(*, level: str | None = None, stream: Any = None) -> None:
    """Send JSON log lines to stderr, at WARNING unless told otherwise.

    Stderr is deliberate: stdout carries the answer a script is reading, and a
    log line in the middle of it would corrupt the JSON the tool promises. The
    default level is WARNING so a healthy run says nothing at all; setting
    ``LEASEWRIGHT_LOG_LEVEL=INFO`` turns on the per-command trace, which is what
    the runbook tells an operator to do when a nightly run misbehaves.
    """
    chosen = (level or os.environ.get(LOG_LEVEL_ENV_VAR) or "WARNING").upper()
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(_level_number(chosen)),
        logger_factory=structlog.PrintLoggerFactory(file=stream or sys.stderr),
        cache_logger_on_first_use=True,
    )


def _level_number(name: str) -> int:
    """Map a level name onto logging's number, defaulting to INFO."""
    resolved = logging.getLevelName(name.upper())
    return resolved if isinstance(resolved, int) else logging.INFO


def log() -> Any:
    """The tool's logger. A call, not a module-level constant, so tests can reset."""
    return structlog.get_logger("leasewright")


@contextmanager
def command_span(command: str, *, actor: str | None = None) -> Iterator[dict[str, Any]]:
    """Time one command and record it, whatever it ends up doing."""
    started = time.monotonic()
    fields: dict[str, Any] = {"command": command}
    if actor:
        fields["actor"] = actor
    try:
        yield fields
    except Exception as error:
        fields["error_code"] = getattr(error, "code", type(error).__name__)
        raise
    finally:
        fields["duration_seconds"] = round(time.monotonic() - started, 4)
        log().info("command_finished", **fields)


def init_error_tracking(dsn: str | None = None, *, transport: Any = None) -> bool:
    """Turn on the Sentry reporter when a DSN is configured.

    The DSN is read from the environment at run time, not baked in at build time, so
    the same image reports for whichever install sets it. Returns whether reporting is
    on; the local error journal works either way, which is why a missing DSN is not a
    failure.
    """
    chosen = dsn or os.environ.get(SENTRY_DSN_ENV_VAR)
    if not chosen:
        return False
    import sentry_sdk  # noqa: PLC0415 - loaded only when a DSN is configured

    options: dict[str, Any] = {"dsn": chosen, "traces_sample_rate": 0.0}
    if transport is not None:
        options["transport"] = transport
    sentry_sdk.init(**options)
    return True


def capture_exception(error: BaseException) -> None:
    """Report an error to Sentry when it is configured; never raise from here."""
    try:
        import sentry_sdk  # noqa: PLC0415 - loaded only when reporting is on
    except ImportError:  # pragma: no cover - sentry-sdk is a declared dependency
        return
    sentry_sdk.capture_exception(error)
