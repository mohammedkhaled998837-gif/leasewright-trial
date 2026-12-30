"""The reporter the README promises is actually switched on.

`init_error_tracking` read `LEASEWRIGHT_SENTRY_DSN` and returned whether reporting was on,
and nothing in the program called it: setting the variable changed nothing, and an install
that believed it was reporting crashes was writing them only to the local journal.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from click.testing import CliRunner

from leasewright import cli, observability


def test_the_command_line_turns_error_reporting_on(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Any:
    calls: list[tuple[tuple[Any, ...], dict[str, Any]]] = []

    def recorder(*args: Any, **kwargs: Any) -> Any:
        calls.append((args, kwargs))
        return True

    monkeypatch.setattr(cli, "init_error_tracking", recorder)
    runner = CliRunner()
    result = runner.invoke(
        cli.main,
        main_args(tmp_path),
        env={"LEASEWRIGHT_SENTRY_DSN": "https://key@example.invalid/1"},
    )
    assert result.exit_code == 0, result.output
    assert len(calls) == 1


def test_reporting_stays_off_when_no_dsn_is_configured(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(observability.SENTRY_DSN_ENV_VAR, raising=False)
    assert observability.init_error_tracking() is False


def main_args(tmp_path: Path) -> list[str]:
    return ["--db", str(tmp_path / "roll.db"), "--actor", "trial", "admin", "doctor"]
