"""Rent steps: what the ladder refuses so a date carries one increase."""

from __future__ import annotations

from pathlib import Path

from click.testing import CliRunner, Result

from test_cli import run_cli, seed


def _add_step(runner: CliRunner, db_path: str, on: str) -> Result:
    return run_cli(  # type: ignore[no-any-return]
        runner,
        db_path,
        "lease",
        "escalation",
        "add",
        "L-1",
        "--effective",
        on,
        "--kind",
        "fixed_percent",
        "--percent-bp",
        "300",
    )


def test_a_second_step_on_one_date_is_refused(tmp_path: Path) -> None:
    """Two steps on one date double an increase the tenant was only told about once."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    first = _add_step(runner, db_path, "2026-07-01")
    assert first.exit_code == 0, first.output
    second = _add_step(runner, db_path, "2026-07-01")
    assert second.exit_code == 2, second.output
    assert "already has a step on 2026-07-01" in second.output


def test_a_step_after_the_term_is_accepted_because_a_renewal_carries_it(tmp_path: Path) -> None:
    """A step past the term is the successor's step; renewing with --carry-escalations moves it."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    late = _add_step(runner, db_path, "2027-03-01")
    assert late.exit_code == 0, late.output


def test_a_step_before_the_lease_starts_is_refused(tmp_path: Path) -> None:
    """A step before the term has no rent to raise, so it is dated against the wrong lease."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    early = _add_step(runner, db_path, "2025-06-01")
    assert early.exit_code == 1, early.output
    assert "is before lease L-1 starts" in early.output
