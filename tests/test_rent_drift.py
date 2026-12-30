"""The rent a lease states against the rent its charges bill."""

from __future__ import annotations

import json
from pathlib import Path

from click.testing import CliRunner

from test_cli import run_cli, seed


def test_a_lease_billed_other_than_its_file_is_reported(tmp_path: Path) -> None:
    """The rent charge bills what it says, and the difference is money every month."""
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
        "RENT",
        "--amount-cents",
        "350000",
        "--frequency",
        "monthly",
        "--start",
        "2026-01-01",
    )
    assert added.exit_code == 0, added.output
    result = run_cli(runner, db_path, "--json", "report", "rent-drift", "--as-of", "2026-06-01")
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    row = next(item for item in payload["leases"] if item["lease_code"] == "L-1")
    assert row["drift_cents"] == 50000
    assert payload["total"]["drifted"] == 1


def test_a_lease_with_no_rent_charge_drifts_by_its_whole_rent(tmp_path: Path) -> None:
    """The file states a rent nothing bills, which is the widest gap the report can show."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(runner, db_path, "--json", "report", "rent-drift", "--as-of", "2026-06-01")
    payload = json.loads(result.output)
    row = next(item for item in payload["leases"] if item["lease_code"] == "L-1")
    assert row["billed_cents"] == 0
    assert row["drift_cents"] == -row["stated_cents"]
