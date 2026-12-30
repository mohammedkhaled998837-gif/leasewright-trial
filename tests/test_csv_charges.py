"""The charge sheet: what imports cleanly, what is refused, and why."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest
from click.testing import CliRunner

from leasewright.audit import AuditTrail
from leasewright.cli import main
from leasewright.db.connection import Database
from leasewright.errors import UnusableInput
from leasewright.io.csv_charges import import_charges, read_charge_rows
from leasewright.models.lease import Lease
from leasewright.store.lease_terms import LeaseChargeStore

STAMP = "2026-01-05T09:00:00+02:00"
HEADER = "lease_code,charge_code,amount_cents,frequency,start_date,end_date\n"


def test_a_good_row_creates_a_recurring_charge(
    database: Database, audit: AuditTrail, active_lease: Lease
) -> None:
    outcome = import_charges(
        database,
        audit,
        HEADER + "L-1,CAM,25000,monthly,2026-01-01,\n",
        actor="trial",
        occurred_at=STAMP,
    )
    assert outcome.failures == ()
    charges = LeaseChargeStore(database, audit).all(active_lease.id)
    assert [charge.amount_cents for charge in charges] == [25000]
    assert charges[0].start_date == date(2026, 1, 1)


def test_an_unknown_column_is_refused_before_anything_is_written(
    database: Database, audit: AuditTrail
) -> None:
    with pytest.raises(UnusableInput):
        read_charge_rows("lease_code,charge_code,amount_cents,start_date,amout_cents\n")


def test_a_missing_required_column_is_refused(database: Database, audit: AuditTrail) -> None:
    with pytest.raises(UnusableInput):
        read_charge_rows("lease_code,charge_code,amount_cents\n")


def test_a_bad_row_is_refused_by_number_and_the_good_row_still_lands(
    database: Database, audit: AuditTrail, active_lease: Lease
) -> None:
    text = (
        HEADER
        + "L-1,CAM,25000,monthly,2026-01-01,\n"
        + "L-404,CAM,25000,monthly,2026-01-01,\n"
        + "L-1,CAM,25000,monthly,2026-01-01,2025-12-31\n"
    )
    outcome = import_charges(database, audit, text, actor="trial", occurred_at=STAMP)
    assert len(outcome.applied) == 1
    assert [failure["row"] for failure in outcome.failures] == [3, 4]
    assert {failure["code"] for failure in outcome.failures} == {
        "E_NOT_FOUND",
        "E_UNUSABLE_INPUT",
    }


def test_a_blank_line_is_not_a_failed_row(
    database: Database, audit: AuditTrail, active_lease: Lease
) -> None:
    outcome = import_charges(
        database,
        audit,
        HEADER + "L-1,CAM,25000,monthly,2026-01-01,\n\n",
        actor="trial",
        occurred_at=STAMP,
    )
    assert outcome.failures == ()
    assert len(outcome.applied) == 1


def test_an_amount_that_is_not_cents_is_refused(
    database: Database, audit: AuditTrail, active_lease: Lease
) -> None:
    outcome = import_charges(
        database,
        audit,
        HEADER + "L-1,CAM,250.00,monthly,2026-01-01,\n",
        actor="trial",
        occurred_at=STAMP,
    )
    assert outcome.failures[0]["code"] == "E_UNUSABLE_INPUT"
    assert "whole number of cents" in outcome.failures[0]["message"]


def _ok(cli: CliRunner, base: list[str], *args: str) -> None:
    """Run one setup step and name the step when it stops working."""
    result = cli.invoke(main, [*base, *args])
    assert result.exit_code == 0, result.output


def _seed_for_listing(cli: CliRunner, base: list[str]) -> None:
    """A property, a unit, a tenant, a CAM code and a lease to hang charges on."""
    _ok(
        cli,
        base,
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
    _ok(
        cli,
        base,
        "unit",
        "create",
        "--property",
        "P1",
        "--code",
        "A-1",
        "--area-milli-sqm",
        "100000",
        "--market-rent-cents",
        "300000",
    )
    _ok(cli, base, "party", "create", "--code", "T1", "--legal-name", "Acme")
    _ok(
        cli,
        base,
        "charge-code",
        "create",
        "--code",
        "CAM",
        "--name",
        "Common area",
        "--kind",
        "cam",
    )
    _ok(
        cli,
        base,
        "lease",
        "create",
        "--property",
        "P1",
        "--code",
        "L-1",
        "--unit",
        "A-1",
        "--tenant",
        "T1",
        "--start",
        "2026-01-01",
        "--base-rent-cents",
        "300000",
    )


def test_the_charge_listing_speaks_codes_not_ids(tmp_path: Path) -> None:
    db = str(tmp_path / "list.db")
    cli = CliRunner()
    base = ["--db", db, "--actor", "trial"]
    _seed_for_listing(cli, base)
    sheet = tmp_path / "charges.csv"
    sheet.write_text(
        "lease_code,charge_code,amount_cents,frequency,start_date,end_date\n"
        "L-1,CAM,25000,monthly,2026-01-01,\n",
        encoding="utf-8",
    )
    assert cli.invoke(main, [*base, "lease", "charge", "import", str(sheet)]).exit_code == 0
    listing = cli.invoke(main, [*base, "lease", "charge", "list", "L-1"])
    assert "CAM" in listing.output
    assert "250.00" in listing.output


def test_a_refused_row_is_named_on_stdout_before_the_failure(tmp_path: Path) -> None:
    db = str(tmp_path / "refuse.db")
    cli = CliRunner()
    sheet = tmp_path / "charges.csv"
    sheet.write_text(
        "lease_code,charge_code,amount_cents,start_date\nL-404,CAM,25000,2026-01-01\n",
        encoding="utf-8",
    )
    result = cli.invoke(
        main, ["--db", db, "--actor", "trial", "lease", "charge", "import", str(sheet)]
    )
    assert result.exit_code == 1
    # The exit status alone does not say which row failed; the table does.
    assert "L-404" in result.output or "E_NOT_FOUND" in result.output
