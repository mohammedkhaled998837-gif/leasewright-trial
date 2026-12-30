"""The day a guarantee runs out against the day its lease runs out."""

from __future__ import annotations

import json
from pathlib import Path

from click.testing import CliRunner

from test_cli import run_cli, seed


def test_a_guarantee_that_expires_before_the_term_is_reported(tmp_path: Path) -> None:
    """The last months of the tenancy are the ones a guarantee is for."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    added = run_cli(
        runner,
        db_path,
        "lease",
        "guarantor",
        "add",
        "L-1",
        "--party",
        "T1",
        "--expires",
        "2026-06-30",
    )
    assert added.exit_code == 0, added.output
    result = run_cli(
        runner, db_path, "--json", "report", "guarantee-expiry-gap", "--as-of", "2026-06-01"
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["total"]["short"] == 1
    assert payload["guarantees"][0]["days_short"] == 184


def test_a_guarantee_that_outlasts_the_term_is_not_reported(tmp_path: Path) -> None:
    """Cover that runs past the term covers all of it."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    added = run_cli(
        runner,
        db_path,
        "lease",
        "guarantor",
        "add",
        "L-1",
        "--party",
        "T1",
        "--expires",
        "2027-06-30",
    )
    assert added.exit_code == 0, added.output
    result = run_cli(
        runner, db_path, "--json", "report", "guarantee-expiry-gap", "--as-of", "2026-06-01"
    )
    payload = json.loads(result.output)
    assert payload["total"]["short"] == 0
