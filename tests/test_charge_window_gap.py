"""The days between one charge ending and the next one starting."""

from __future__ import annotations

import json
from pathlib import Path

from click.testing import CliRunner

from test_cli import run_cli, seed


def _add(runner: CliRunner, db_path: str, start: str, end: str | None) -> None:
    args = [
        "lease",
        "charge",
        "add",
        "L-1",
        "--charge-code",
        "CAM",
        "--amount-cents",
        "50000",
        "--frequency",
        "monthly",
        "--start",
        start,
    ]
    if end is not None:
        args += ["--end", end]
    added = run_cli(runner, db_path, *args)
    assert added.exit_code == 0, added.output


def test_a_hole_between_two_charges_is_reported(tmp_path: Path) -> None:
    """Done as two steps, the days between them bill nothing."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    _add(runner, db_path, "2026-01-01", "2026-03-31")
    _add(runner, db_path, "2026-05-01", None)
    result = run_cli(
        runner, db_path, "--json", "report", "charge-window-gap", "--as-of", "2026-06-01"
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["total"]["gaps"] == 1
    assert payload["gaps"][0]["days"] == 30


def test_charges_that_touch_leave_no_hole(tmp_path: Path) -> None:
    """A charge that starts the day after the one before it ends bills every day."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    _add(runner, db_path, "2026-01-01", "2026-03-31")
    _add(runner, db_path, "2026-04-01", None)
    result = run_cli(
        runner, db_path, "--json", "report", "charge-window-gap", "--as-of", "2026-06-01"
    )
    payload = json.loads(result.output)
    assert payload["total"]["gaps"] == 0
