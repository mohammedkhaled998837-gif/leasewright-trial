"""Concessions that overlap on one lease."""

from __future__ import annotations

import json
from pathlib import Path

from click.testing import CliRunner

from test_cli import run_cli, seed


def _add(runner: CliRunner, db_path: str, start: str, end: str) -> None:
    added = run_cli(
        runner,
        db_path,
        "lease",
        "abatement",
        "add",
        "L-1",
        "--from",
        start,
        "--to",
        end,
        "--percent",
        "25",
        "--reason",
        "concession",
    )
    assert added.exit_code == 0, added.output


def test_two_windows_over_the_same_days_are_reported(tmp_path: Path) -> None:
    """Both windows reduce the rent, so the tenant gets a concession twice for one period."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    _add(runner, db_path, "2026-01-01", "2026-03-31")
    _add(runner, db_path, "2026-02-01", "2026-04-30")
    result = run_cli(
        runner, db_path, "--json", "report", "abatement-stack", "--as-of", "2026-06-01"
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["total"]["pairs"] == 1
    assert payload["pairs"][0]["overlap_days"] == 59
    assert payload["pairs"][0]["stacked_bp"] == 5000


def test_windows_that_do_not_touch_are_not_reported(tmp_path: Path) -> None:
    """Back-to-back concessions are two terms, not one granted twice."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    _add(runner, db_path, "2026-01-01", "2026-02-28")
    _add(runner, db_path, "2026-03-01", "2026-04-30")
    result = run_cli(
        runner, db_path, "--json", "report", "abatement-stack", "--as-of", "2026-06-01"
    )
    payload = json.loads(result.output)
    assert payload["total"]["pairs"] == 0
