"""Batch billing: the documented tax rate, and what a partial run tells the operator.

`--tax-rate-bp` defaulted to zero on `invoice generate-all`, so the flag was never absent
and `LEASEWRIGHT_TAX_RATE_BP` never applied: every batch invoice went out untaxed while the
single-lease command taxed correctly. And when some leases were refused, the command raised
before printing, so the text-mode operator saw the failure and not one word about which
leases it had already billed.
"""

from __future__ import annotations

import json
from pathlib import Path

from click.testing import CliRunner

from leasewright.cli import main


def seed(runner: CliRunner, db_path: str) -> None:
    """One taxable CAM charge, one unit, one tenant and one running lease."""
    base = ["--db", db_path, "--actor", "trial"]
    steps = [
        "property create --code P1 --name Depot --street 1-Main --city Springfield "
        "--country-code US",
        "unit create --property P1 --code A-1 --area-milli-sqm 125500 --market-rent-cents 320000",
        "party create --code T1 --legal-name Acme-Ltd",
        "charge-code create --code RENT --name Base-rent --kind rent",
        "charge-code create --code CAM --name Common-area --kind cam --taxable",
        "lease create --code L-1 --property P1 --unit A-1 --tenant T1 --start 2026-01-01 "
        "--end 2026-12-31 --base-rent-cents 300000",
        "lease charge add L-1 --charge-code CAM --amount-cents 50000 --frequency monthly "
        "--start 2026-01-01",
        "lease activate L-1",
    ]
    for step in steps:
        result = runner.invoke(main, [*base, *step.split()])
        assert result.exit_code == 0, result.output


def test_a_batch_invoice_takes_the_tax_rate_from_the_environment(tmp_path: Path) -> None:
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = runner.invoke(
        main,
        [
            "--db",
            db_path,
            "--actor",
            "trial",
            "--json",
            "invoice",
            "generate-all",
            "--day",
            "2026-02-10",
        ],
        env={"LEASEWRIGHT_TAX_RATE_BP": "1000"},
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["invoices"][0]["tax_cents"] == 5_000


def test_generate_all_recalls_the_single_invoice_rate_after_reopening(tmp_path: Path) -> None:
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    base = ["--db", db_path, "--actor", "office", "--json", "invoice"]
    first = runner.invoke(
        main,
        [*base, "generate", "--lease", "L-1", "--day", "2026-01-15", "--tax-rate-bp", "1000"],
    )
    assert first.exit_code == 0, first.output
    second = runner.invoke(
        main, [*base, "generate-all", "--day", "2026-02-15"], env={"LEASEWRIGHT_TAX_RATE_BP": None}
    )
    assert second.exit_code == 0, second.output
    single = json.loads(first.output)["invoice"]
    batch = json.loads(second.output)["invoices"][0]
    assert single["tax_cents"] == batch["tax_cents"] == 5_000
    assert single["total_cents"] == batch["total_cents"] == 355_000


def test_generate_all_uses_each_lease_rate_even_when_it_is_zero(tmp_path: Path) -> None:
    runner = CliRunner()
    db_path = str(tmp_path / "rates.db")
    seed(runner, db_path)
    base = ["--db", db_path, "--actor", "office", "--json"]
    for command in [
        "lease update L-1 --tax-rate-bp 0",
        "unit create --property P1 --code A-2 --area-milli-sqm 125500 --market-rent-cents 320000",
        "lease create --code L-2 --property P1 --unit A-2 --tenant T1 --start 2026-01-01 "
        "--base-rent-cents 300000 --tax-rate-bp 1250",
        "lease charge add L-2 --charge-code CAM --amount-cents 50000 --frequency monthly "
        "--start 2026-01-01",
        "lease activate L-2",
    ]:
        result = runner.invoke(main, [*base, *command.split()])
        assert result.exit_code == 0, result.output
    result = runner.invoke(
        main,
        [*base, "invoice", "generate-all", "--day", "2026-02-10"],
        env={"LEASEWRIGHT_TAX_RATE_BP": "1000"},
    )
    assert result.exit_code == 0, result.output
    first, second = json.loads(result.output)["invoices"]
    assert (first["tax_cents"], first["total_cents"]) == (0, 350_000)
    assert (second["tax_cents"], second["total_cents"]) == (6250, 356_250)


def test_cli_activation_names_the_lease_sharing_the_fourteenth(tmp_path: Path) -> None:
    runner = CliRunner()
    base = ["--db", str(tmp_path / "roll.db"), "--actor", "office"]
    commands = [
        "property create --code P --name Depot --street Main --city York --country-code US",
        "unit create --property P --code A --area-milli-sqm 1000 --market-rent-cents 1000",
        "party create --code T --legal-name Tenant",
    ]
    for command in commands:
        result = runner.invoke(main, [*base, *command.split()])
        assert result.exit_code == 0, result.output
    args = [
        "lease",
        "create",
        "--property",
        "P",
        "--unit",
        "A",
        "--tenant",
        "T",
        "--base-rent-cents",
        "1000",
    ]
    for code, start, end in [
        ("FIRST", "2099-06-01", "2099-06-14"),
        ("SHARED", "2099-06-14", "2099-06-30"),
        ("NEXT", "2099-06-15", "2099-06-30"),
    ]:
        result = runner.invoke(main, [*base, *args, "--code", code, "--start", start, "--end", end])
        assert result.exit_code == 0, result.output
    activate = [*base, "lease", "activate"]
    assert runner.invoke(main, [*activate, "FIRST"]).exit_code == 0
    conflict = runner.invoke(main, [*activate, "SHARED"])
    assert conflict.exit_code == 2
    assert "E_CONFLICT" in conflict.stderr
    assert "FIRST" in conflict.stderr
    assert runner.invoke(main, [*activate, "NEXT"]).exit_code == 0


def test_a_flag_still_overrides_the_environment(tmp_path: Path) -> None:
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = runner.invoke(
        main,
        [
            "--db",
            db_path,
            "--actor",
            "trial",
            "--json",
            "invoice",
            "generate-all",
            "--day",
            "2026-02-10",
            "--tax-rate-bp",
            "500",
        ],
        env={"LEASEWRIGHT_TAX_RATE_BP": "1000"},
    )
    assert result.exit_code == 0, result.output
    assert json.loads(result.output)["invoices"][0]["tax_cents"] == 2_500


def test_a_partial_run_still_names_the_leases_it_refused(tmp_path: Path) -> None:
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    first = runner.invoke(
        main,
        ["--db", db_path, "--actor", "trial", "invoice", "generate-all", "--day", "2026-02-10"],
    )
    assert first.exit_code == 0, first.output
    second = runner.invoke(
        main,
        ["--db", db_path, "--actor", "trial", "invoice", "generate-all", "--day", "2026-02-11"],
    )
    assert second.exit_code == 1
    assert "E_PARTIAL_RESULT" in second.stderr
    assert "refused" in second.stdout
    assert "L-1" in second.stdout
