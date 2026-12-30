"""The money a payment states against the money it accounts for."""

from __future__ import annotations

import json
from pathlib import Path

from click.testing import CliRunner

from leasewright.db.connection import Database
from test_cli import run_cli, seed


def test_a_recorded_payment_accounts_for_itself(tmp_path: Path) -> None:
    """Applied plus unapplied is what came in, because the tool writes both together."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    paid = run_cli(
        runner,
        db_path,
        "payment",
        "record",
        "--lease",
        "L-1",
        "--received-on",
        "2026-02-01",
        "--amount-cents",
        "100000",
    )
    assert paid.exit_code == 0, paid.output
    result = run_cli(
        runner, db_path, "--json", "report", "payment-balance", "--as-of", "2026-06-01"
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["total"]["payments"] == 1
    assert payload["total"]["unbalanced"] == 0


def test_a_payment_that_lost_its_unapplied_part_is_reported(tmp_path: Path) -> None:
    """Two records telling different stories about one cheque is money nobody can place."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    paid = run_cli(
        runner,
        db_path,
        "--json",
        "payment",
        "record",
        "--lease",
        "L-1",
        "--received-on",
        "2026-02-01",
        "--amount-cents",
        "100000",
    )
    assert paid.exit_code == 0, paid.output
    payment_id = json.loads(paid.output)["payment"]["id"]
    Database.open(db_path).execute(
        "UPDATE payments SET unapplied_cents = unapplied_cents - 25000 WHERE id = ?",
        (payment_id,),
    )
    result = run_cli(
        runner, db_path, "--json", "report", "payment-balance", "--as-of", "2026-06-01"
    )
    payload = json.loads(result.output)
    assert payload["total"]["unbalanced"] == 1
    assert payload["total"]["gap_cents"] == 25000
