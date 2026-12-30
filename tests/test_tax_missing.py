"""Invoices that carry taxable lines and no tax."""

from __future__ import annotations

import json
from pathlib import Path

from click.testing import CliRunner

from test_cli import run_cli, seed


def test_a_bill_with_a_tax_rate_charged_tax_is_not_reported(tmp_path: Path) -> None:
    """Tax at a real rate lands on the header, so nothing is missing."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    generated = run_cli(
        runner,
        db_path,
        "invoice",
        "generate",
        "--lease",
        "L-1",
        "--day",
        "2026-03-15",
        "--tax-rate-bp",
        "1400",
    )
    assert generated.exit_code == 0, generated.output
    result = run_cli(runner, db_path, "--json", "report", "tax-missing", "--as-of", "2026-06-01")
    assert result.exit_code == 0, result.output
    assert json.loads(result.output)["total"]["missing"] == 0


def test_a_bill_at_zero_tax_with_a_taxable_line_is_reported(tmp_path: Path) -> None:
    """The seeded common area code is taxable, and a zero rate leaves its tax off the bill."""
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
    generated = run_cli(
        runner, db_path, "invoice", "generate", "--lease", "L-1", "--day", "2026-03-15"
    )
    assert generated.exit_code == 0, generated.output
    result = run_cli(runner, db_path, "--json", "report", "tax-missing", "--as-of", "2026-06-01")
    payload = json.loads(result.output)
    assert payload["total"]["missing"] == 1
    assert payload["invoices"][0]["taxable_cents"] == 50000
