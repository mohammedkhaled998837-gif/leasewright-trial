"""Recurring charges: one charge on a code at a time, so nothing bills twice."""

from __future__ import annotations

from pathlib import Path

import pytest
from click.testing import CliRunner, Result

from leasewright.errors import UnusableInput
from leasewright.io.importer import checked_savepoint
from test_cli import run_cli, seed


def _add_charge(runner: CliRunner, db_path: str, start: str) -> Result:
    return run_cli(  # type: ignore[no-any-return]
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
        start,
    )


def test_a_second_charge_on_one_code_over_the_same_days_is_refused(tmp_path: Path) -> None:
    """Two charges on one code over the same days bill the tenant the same thing twice."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    first = _add_charge(runner, db_path, "2026-01-01")
    assert first.exit_code == 0, first.output
    second = _add_charge(runner, db_path, "2026-06-01")
    assert second.exit_code == 2, second.output
    assert "already bills CAM" in second.output


def test_a_charge_after_the_first_one_ends_is_allowed(tmp_path: Path) -> None:
    """A charge that starts after the one before it ended is the next term, not a double bill."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    first = run_cli(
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
        "--end",
        "2026-05-31",
    )
    assert first.exit_code == 0, first.output
    later = _add_charge(runner, db_path, "2026-06-01")
    assert later.exit_code == 0, later.output


def test_a_charge_cannot_be_ended_after_the_lease_ends(tmp_path: Path) -> None:
    """An end date past the term leaves a window the lease cannot bill."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    assert _add_charge(runner, db_path, "2026-01-01").exit_code == 0
    ended = run_cli(
        runner,
        db_path,
        "lease",
        "charge",
        "end",
        "L-1",
        "--charge-code",
        "CAM",
        "--on",
        "2028-06-30",
    )
    assert ended.exit_code == 1, ended.output
    assert "past lease L-1 ending 2026-12-31" in ended.output


def test_a_recurring_charge_of_zero_is_refused(tmp_path: Path) -> None:
    """A charge of nothing bills nothing while the lease shows a service it never pays for."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    zero = run_cli(
        runner,
        db_path,
        "lease",
        "charge",
        "add",
        "L-1",
        "--charge-code",
        "CAM",
        "--amount-cents",
        "0",
        "--frequency",
        "monthly",
        "--start",
        "2026-01-01",
    )
    assert zero.exit_code == 2, zero.output
    assert "bills nothing" in zero.output


def test_a_savepoint_name_outside_the_set_is_refused() -> None:
    """The name goes into the SQL itself, so only the names the module knows are accepted."""
    with pytest.raises(UnusableInput):
        checked_savepoint("row; DROP TABLE leases")
