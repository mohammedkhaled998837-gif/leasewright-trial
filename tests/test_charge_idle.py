"""Charge codes nobody bills: what the window says each configured code earned."""

from __future__ import annotations

import json
from pathlib import Path

from click.testing import CliRunner

from test_cli import run_cli, seed


def test_a_code_with_no_charge_and_no_line_is_idle(tmp_path: Path) -> None:
    """The seeded roll bills rent only, so the common area code has nothing behind it."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(runner, db_path, "--json", "report", "charge-idle", "--as-of", "2026-06-01")
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    idle = [row["code"] for row in payload["codes"] if row["is_idle"]]
    assert "CAM" in idle
    assert payload["total"]["codes"] >= 2


def test_a_code_with_a_live_charge_is_not_idle(tmp_path: Path) -> None:
    """A charge attached to a lease is the code doing its job, even before it is billed."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    added = run_cli(
        runner,
        db_path,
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
        "2026-01-01",
    )
    assert added.exit_code == 0, added.output
    result = run_cli(runner, db_path, "--json", "report", "charge-idle", "--as-of", "2026-06-01")
    payload = json.loads(result.output)
    cam = next(row for row in payload["codes"] if row["code"] == "CAM")
    assert cam["live_charges"] == 1
    assert not cam["is_idle"]
