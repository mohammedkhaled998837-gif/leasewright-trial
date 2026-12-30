"""Live charges nobody billed: money the office meant to collect and did not."""

from __future__ import annotations

import json
from pathlib import Path

from click.testing import CliRunner

from test_cli import run_cli, seed


def _add_cam(runner: CliRunner, db_path: str) -> None:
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


def test_a_live_charge_no_invoice_carried_is_unposted(tmp_path: Path) -> None:
    """Nothing billed it, so no arrears report could show the money."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    _add_cam(runner, db_path)
    result = run_cli(
        runner, db_path, "--json", "report", "charge-unposted", "--as-of", "2026-06-01"
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    cam = next(row for row in payload["charges"] if row["charge_code"] == "CAM")
    assert cam["is_unposted"]
    assert payload["total"]["unposted_cents"] == 50000


def test_a_charge_an_invoice_carried_is_not_unposted(tmp_path: Path) -> None:
    """Once the bill carries it the charge did its job."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    _add_cam(runner, db_path)
    generated = run_cli(
        runner, db_path, "invoice", "generate", "--lease", "L-1", "--day", "2026-03-15"
    )
    assert generated.exit_code == 0, generated.output
    result = run_cli(
        runner, db_path, "--json", "report", "charge-unposted", "--as-of", "2026-03-20"
    )
    payload = json.loads(result.output)
    cam = next(row for row in payload["charges"] if row["charge_code"] == "CAM")
    assert not cam["is_unposted"]
