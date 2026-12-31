"""Behaviour tests through the real entry point: text, JSON and exit codes."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from click.testing import CliRunner

from leasewright.cli import main
from leasewright.cli.render import table


@pytest.fixture
def runner() -> CliRunner:
    return CliRunner()


@pytest.fixture
def db_path(tmp_path: Path) -> str:
    return str(tmp_path / "roll.db")


def run_cli(runner: CliRunner, db_path: str, *args: str, actor: str | None = "trial"):  # type: ignore[no-untyped-def]
    base = ["--db", db_path]
    if actor is not None:
        base += ["--actor", actor]
    return runner.invoke(main, [*base, *args])


def _ok(runner: CliRunner, db_path: str, *args: str) -> None:
    """One step of the seed, with the failure visible when it stops working."""
    result = run_cli(runner, db_path, *args)
    assert result.exit_code == 0, result.output


def _seed_property(runner: CliRunner, db_path: str) -> None:
    _ok(
        runner,
        db_path,
        "property",
        "create",
        "--code",
        "P1",
        "--name",
        "Depot",
        "--street",
        "1 Main",
        "--city",
        "Springfield",
        "--country-code",
        "US",
    )


def _seed_unit(runner: CliRunner, db_path: str) -> None:
    _ok(
        runner,
        db_path,
        "unit",
        "create",
        "--property",
        "P1",
        "--code",
        "A-1",
        "--area-milli-sqm",
        "125500",
        "--market-rent-cents",
        "320000",
    )


def _seed_party(runner: CliRunner, db_path: str) -> None:
    _ok(runner, db_path, "party", "create", "--code", "T1", "--legal-name", "Acme Ltd")


def _seed_charge_codes(runner: CliRunner, db_path: str) -> None:
    _ok(
        runner,
        db_path,
        "charge-code",
        "create",
        "--code",
        "RENT",
        "--name",
        "Base rent",
        "--kind",
        "rent",
    )
    _ok(
        runner,
        db_path,
        "charge-code",
        "create",
        "--code",
        "CAM",
        "--name",
        "Common area",
        "--kind",
        "cam",
        "--taxable",
    )


def _seed_lease(runner: CliRunner, db_path: str) -> None:
    _ok(
        runner,
        db_path,
        "lease",
        "create",
        "--code",
        "L-1",
        "--property",
        "P1",
        "--unit",
        "A-1",
        "--tenant",
        "T1",
        "--start",
        "2026-01-01",
        "--end",
        "2026-12-31",
        "--base-rent-cents",
        "300000",
    )
    _ok(runner, db_path, "lease", "activate", "L-1")


def seed(runner: CliRunner, db_path: str) -> None:
    """A property, a unit, a tenant, two charge codes and an active lease.

    Each step is its own function so a test that needs a different first step can reuse the
    rest, and so a broken step names itself instead of appearing as one long block.
    """
    _seed_property(runner, db_path)
    _seed_unit(runner, db_path)
    _seed_party(runner, db_path)
    _seed_charge_codes(runner, db_path)
    _seed_lease(runner, db_path)


def test_property_create_prints_the_record(runner: CliRunner, db_path: str) -> None:
    result = run_cli(
        runner,
        db_path,
        "property",
        "create",
        "--code",
        "P1",
        "--name",
        "Depot",
        "--street",
        "1 Main",
        "--city",
        "Springfield",
        "--country-code",
        "us",
    )
    assert result.exit_code == 0
    assert "P1" in result.output
    assert "US" in result.output


def test_json_output_is_machine_readable(runner: CliRunner, db_path: str) -> None:
    run_cli(
        runner,
        db_path,
        "property",
        "create",
        "--code",
        "P1",
        "--name",
        "Depot",
        "--street",
        "1 Main",
        "--city",
        "Springfield",
        "--country-code",
        "US",
    )
    result = run_cli(runner, db_path, "--json", "property", "show", "P1")
    assert result.exit_code == 0
    payload = json.loads(result.output)
    assert payload["code"] == "P1"
    assert payload["country_code"] == "US"


def test_a_mutation_without_an_actor_is_refused(runner: CliRunner, db_path: str) -> None:
    result = run_cli(
        runner,
        db_path,
        "property",
        "create",
        "--code",
        "P1",
        "--name",
        "Depot",
        "--street",
        "1 Main",
        "--city",
        "Springfield",
        "--country-code",
        "US",
        actor=None,
    )
    assert result.exit_code == 2
    assert "E_UNUSABLE_INPUT" in result.output


def test_a_missing_record_exits_two(runner: CliRunner, db_path: str) -> None:
    result = run_cli(runner, db_path, "property", "show", "NOPE")
    assert result.exit_code == 2
    assert "E_NOT_FOUND" in result.output


def test_a_refused_transition_exits_one(runner: CliRunner, db_path: str) -> None:
    seed(runner, db_path)
    result = run_cli(runner, db_path, "lease", "activate", "L-1")
    assert result.exit_code == 1
    assert "E_RULE_VIOLATION" in result.output


def test_a_bad_amount_is_refused_with_a_code(runner: CliRunner, db_path: str) -> None:
    seed(runner, db_path)
    result = run_cli(
        runner,
        db_path,
        "lease",
        "charge",
        "add",
        "L-1",
        "--charge-code",
        "CAM",
        "--amount-cents",
        "-5",
        "--frequency",
        "monthly",
        "--start",
        "2026-01-01",
    )
    assert result.exit_code == 2
    assert "E_UNUSABLE_INPUT" in result.output


def test_invoice_then_payment_then_aging(runner: CliRunner, db_path: str) -> None:
    seed(runner, db_path)
    assert (
        run_cli(
            runner,
            db_path,
            "lease",
            "charge",
            "add",
            "L-1",
            "--charge-code",
            "CAM",
            "--amount-cents",
            "25000",
            "--frequency",
            "monthly",
            "--start",
            "2026-01-01",
        ).exit_code
        == 0
    )
    generated = run_cli(
        runner,
        db_path,
        "invoice",
        "generate",
        "--lease",
        "L-1",
        "--day",
        "2026-01-15",
        "--tax-rate-bp",
        "2000",
    )
    assert generated.exit_code == 0
    assert "L-1/2026-01" in generated.output
    assert run_cli(runner, db_path, "invoice", "issue", "L-1/2026-01").exit_code == 0
    assert (
        run_cli(
            runner,
            db_path,
            "payment",
            "record",
            "--lease",
            "L-1",
            "--received-on",
            "2026-02-10",
            "--amount-cents",
            "100000",
        ).exit_code
        == 0
    )
    aging = run_cli(runner, db_path, "--json", "report", "aging", "--as-of", "2026-03-05")
    payload = json.loads(aging.output)
    assert payload["totals"] == {"31-60": 230000}
    assert payload["rows"][0]["invoice_number"] == "L-1/2026-01"


def test_rent_roll_reports_the_escalated_rent(runner: CliRunner, db_path: str) -> None:
    seed(runner, db_path)
    assert (
        run_cli(
            runner,
            db_path,
            "lease",
            "escalation",
            "add",
            "L-1",
            "--effective",
            "2026-07-01",
            "--kind",
            "fixed_percent",
            "--percent-bp",
            "300",
        ).exit_code
        == 0
    )
    result = run_cli(runner, db_path, "--json", "report", "rent-roll", "--as-of", "2026-08-01")
    payload = json.loads(result.output)
    assert payload["monthly_rent_cents"] == 309000


def test_a_duplicate_invoice_is_a_conflict(runner: CliRunner, db_path: str) -> None:
    seed(runner, db_path)
    run_cli(runner, db_path, "invoice", "generate", "--lease", "L-1", "--day", "2026-01-15")
    again = run_cli(runner, db_path, "invoice", "generate", "--lease", "L-1", "--day", "2026-01-20")
    assert again.exit_code == 2
    assert "E_CONFLICT" in again.output


def test_generate_all_reports_partial_results(runner: CliRunner, db_path: str) -> None:
    seed(runner, db_path)
    first = run_cli(runner, db_path, "invoice", "generate-all", "--day", "2026-02-10")
    assert first.exit_code == 0
    second = run_cli(runner, db_path, "invoice", "generate-all", "--day", "2026-02-11")
    assert second.exit_code == 1
    assert "E_PARTIAL_RESULT" in second.output


def test_backup_and_doctor(runner: CliRunner, db_path: str, tmp_path: Path) -> None:
    seed(runner, db_path)
    target = str(tmp_path / "copy.db")
    assert run_cli(runner, db_path, "admin", "backup", target).exit_code == 0
    assert run_cli(runner, db_path, "admin", "verify-backup", target).exit_code == 0
    doctor = run_cli(runner, db_path, "--json", "admin", "doctor")
    assert doctor.exit_code == 0
    assert json.loads(doctor.output)["healthy"] is True


def test_audit_trail_records_each_change(runner: CliRunner, db_path: str) -> None:
    seed(runner, db_path)
    result = run_cli(
        runner, db_path, "--json", "report", "audit", "--entity", "lease", "--entity-id", "1"
    )
    entries = json.loads(result.output)
    assert [entry["action"] for entry in entries] == ["lease.create", "lease.active"]
    assert all(entry["actor"] == "trial" for entry in entries)


def test_an_abatement_shows_up_on_the_invoice_and_the_income_report(
    runner: CliRunner, db_path: str
) -> None:
    seed(runner, db_path)
    added = run_cli(
        runner,
        db_path,
        "lease",
        "abatement",
        "add",
        "L-1",
        "--from",
        "2026-02-01",
        "--to",
        "2026-02-28",
        "--percent",
        "50",
        "--reason",
        "fit-out",
    )
    assert added.exit_code == 0, added.output
    listed = run_cli(runner, db_path, "lease", "abatement", "list", "L-1")
    assert "fit-out" in listed.output

    generated = run_cli(
        runner, db_path, "invoice", "generate", "--lease", "L-1", "--day", "2026-02-10"
    )
    assert generated.exit_code == 0, generated.output
    assert "1500.00" in generated.output
    assert run_cli(runner, db_path, "invoice", "issue-all").exit_code == 0

    income = run_cli(
        runner,
        db_path,
        "report",
        "income",
        "--from",
        "2026-01-01",
        "--to",
        "2026-03-31",
        "--monthly",
    )
    assert income.exit_code == 0, income.output
    assert "RENT" in income.output and "2026-02" in income.output


def test_a_guarantor_is_listed_and_carried_into_the_disposition(
    runner: CliRunner, db_path: str
) -> None:
    seed(runner, db_path)
    assert (
        run_cli(
            runner, db_path, "party", "create", "--code", "G1", "--legal-name", "Delta"
        ).exit_code
        == 0
    )
    added = run_cli(
        runner,
        db_path,
        "lease",
        "guarantor",
        "add",
        "L-1",
        "--party",
        "G1",
        "--cap-cents",
        "150000",
    )
    assert added.exit_code == 0, added.output
    listed = run_cli(runner, db_path, "lease", "guarantor", "list", "L-1")
    assert "Delta" in listed.output

    assert (
        run_cli(
            runner,
            db_path,
            "lease",
            "deposit",
            "hold",
            "L-1",
            "--amount-cents",
            "100000",
            "--on",
            "2026-01-01",
        ).exit_code
        == 0
    )
    assert (
        run_cli(
            runner, db_path, "lease", "terminate", "L-1", "--on", "2026-06-30", "--reason", "moved"
        ).exit_code
        == 0
    )
    disposition = run_cli(runner, db_path, "lease", "disposition", "L-1")
    assert disposition.exit_code == 0, disposition.output
    assert "Delta" in disposition.output and "guaranteed" in disposition.output

    deposits = run_cli(runner, db_path, "report", "deposits")
    assert deposits.exit_code == 0, deposits.output
    assert "L-1" in deposits.output


def test_a_concession_window_is_listed_only_while_it_runs(runner: CliRunner, db_path: str) -> None:
    seed(runner, db_path)
    assert (
        run_cli(
            runner,
            db_path,
            "lease",
            "abatement",
            "add",
            "L-1",
            "--from",
            "2026-02-01",
            "--to",
            "2026-02-28",
            "--percent",
            "100",
            "--reason",
            "free rent",
        ).exit_code
        == 0
    )
    running = run_cli(runner, db_path, "report", "concessions", "--as-of", "2026-02-10")
    assert running.exit_code == 0, running.output
    assert "free rent" in running.output
    later = run_cli(runner, db_path, "report", "concessions", "--as-of", "2026-04-01")
    assert "no concessions running" in later.output


def test_an_empty_listing_says_so_instead_of_printing_a_bare_header(
    runner: CliRunner, db_path: str
) -> None:
    # A header row with nothing under it tells a reader nothing, so an empty
    # listing answers with the sentence the command supplies.
    deposits = run_cli(runner, db_path, "report", "deposits")
    assert deposits.exit_code == 0
    assert deposits.output.strip() == "no deposits held"

    properties = run_cli(runner, db_path, "report", "occupancy")
    assert properties.exit_code == 0
    assert properties.output.strip() == "no properties"


def test_a_table_with_no_rows_renders_as_nothing() -> None:
    assert table(["code", "name"], []) == ""
    assert table(["code"], [["P1"]]).startswith("code")


def test_the_seed_fixture_builds_one_active_lease(runner: CliRunner, db_path: str) -> None:
    """The seed is now several steps, so one test checks the steps still add up to it."""
    seed(runner, db_path)
    shown = run_cli(runner, db_path, "--json", "lease", "show", "L-1")
    assert shown.exit_code == 0, shown.output
    record = json.loads(shown.output)["lease"]
    assert record["status"] == "active"
    assert record["end_date"] == "2026-12-31"
