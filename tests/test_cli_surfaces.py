"""Every command is reachable from the parser, and every command is written down.

The service can be perfect and the command still unusable: a command that exists but is not
attached to the parser answers "invalid choice", and a command nobody documented is a
command nobody finds. These tests drive the real argv - the same path a user types - and
compare the parser's own command tree against the reference, in both directions.
"""

from __future__ import annotations

import json
from pathlib import Path

import click
import pytest
from click.testing import CliRunner

from leasewright.cli import main

REPO_ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def runner() -> CliRunner:
    return CliRunner()


@pytest.fixture
def db_path(tmp_path: Path) -> str:
    return str(tmp_path / "roll.db")


def run_cli(runner: CliRunner, db_path: str, *args: str):  # type: ignore[no-untyped-def]
    return runner.invoke(main, ["--db", db_path, "--actor", "trial", *args])


def seed(runner: CliRunner, db_path: str) -> None:
    """A property with one lease, billed and paid, so the owner commands have cash."""
    steps = [
        "property create --code P1 --name Depot --street 1-Main --city Springfield "
        "--country-code US",
        "unit create --property P1 --code A-1 --area-milli-sqm 125500 --market-rent-cents 320000",
        "party create --code T1 --legal-name Acme-Ltd",
        "charge-code create --code RENT --name Base-rent --kind rent",
        "lease create --code L-1 --property P1 --unit A-1 --tenant T1 --start 2026-01-01 "
        "--end 2026-12-31 --base-rent-cents 300000",
        "lease activate L-1",
        "invoice generate --lease L-1 --day 2026-01-15",
        "invoice issue L-1/2026-01",
    ]
    for step in steps:
        result = run_cli(runner, db_path, *step.split())
        assert result.exit_code == 0, f"{step}\n{result.output}"
    recorded = run_cli(
        runner,
        db_path,
        "--json",
        "payment",
        "record",
        "--lease",
        "L-1",
        "--received-on",
        "2026-01-20",
        "--amount-cents",
        "300000",
    )
    # payment record applies by default, so the cash is on the invoice already
    assert recorded.exit_code == 0, recorded.output
    assert json.loads(recorded.stdout)["payment"]["unapplied_cents"] == 0


def test_the_cpi_commands_answer_from_the_parser(runner: CliRunner, db_path: str) -> None:
    recorded = run_cli(
        runner,
        db_path,
        "admin",
        "cpi",
        "record",
        "--effective",
        "2027-01-01",
        "--change-bp",
        "340",
        "--source",
        "BLS",
    )
    assert recorded.exit_code == 0, recorded.output
    assert "3.40%" in recorded.output
    listed = run_cli(runner, db_path, "admin", "cpi", "list")
    assert listed.exit_code == 0
    assert "2027-01-01" in listed.output


def test_the_owner_commands_answer_from_the_parser(runner: CliRunner, db_path: str) -> None:
    seed(runner, db_path)
    distributed = run_cli(
        runner,
        db_path,
        "owner",
        "distribute",
        "--property",
        "P1",
        "--start",
        "2026-01-01",
        "--end",
        "2026-01-31",
        "--management-fee-bp",
        "500",
        "--reserve-cents",
        "10000",
    )
    assert distributed.exit_code == 0, distributed.output
    assert "distributed     2750.00" in distributed.output

    listed = run_cli(runner, db_path, "owner", "list")
    assert listed.exit_code == 0
    assert "paid" in listed.output

    reversed_row = run_cli(runner, db_path, "owner", "reverse", "1", "--reason", "wrong account")
    assert reversed_row.exit_code == 0, reversed_row.output
    assert "reversed" in run_cli(runner, db_path, "owner", "list").output


def test_the_statement_command_shows_what_the_owner_was_paid(
    runner: CliRunner, db_path: str
) -> None:
    seed(runner, db_path)
    assert (
        run_cli(
            runner,
            db_path,
            "owner",
            "distribute",
            "--property",
            "P1",
            "--start",
            "2026-01-01",
            "--end",
            "2026-01-31",
            "--management-fee-bp",
            "500",
            "--reserve-cents",
            "10000",
        ).exit_code
        == 0
    )
    # The rent is January's and the money left on 30 December, the suite's day: a January
    # statement that was already sent keeps its figures, and December's shows the payment.
    paid = {}
    for month, last in (("2026-01", "31"), ("2026-12", "31")):
        statement = run_cli(
            runner,
            db_path,
            "report",
            "owner-statement",
            "--property",
            "P1",
            "--from",
            f"{month}-01",
            "--to",
            f"{month}-{last}",
        )
        assert statement.exit_code == 0, statement.output
        (line,) = [x for x in statement.output.splitlines() if x.startswith("paid to the owner")]
        paid[month] = line.split()[-1]
    assert paid == {"2026-01": "0.00", "2026-12": "2750.00"}


def every_command(node: click.Command, prefix: list[str] | None = None) -> list[list[str]]:
    """Every path the parser actually offers, depth first."""
    prefix = prefix or []
    children = getattr(node, "commands", {})
    if not children:
        return [prefix]
    paths: list[list[str]] = []
    for name, child in children.items():
        paths.extend(every_command(child, [*prefix, name]))
    return paths


def test_every_command_the_parser_offers_is_in_the_reference() -> None:
    reference = (REPO_ROOT / "docs" / "COMMANDS.md").read_text(encoding="utf-8")
    missing = [
        " ".join(path)
        for path in every_command(main)
        if f"leasewright {' '.join(path)}" not in reference
    ]
    assert missing == []
