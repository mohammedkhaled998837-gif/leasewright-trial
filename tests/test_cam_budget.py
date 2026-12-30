"""A CAM pool against the budget it was set, so an overspend is visible before year end.

Tenants are billed CAM on estimates that come from the budget and reconciled to the actual
cost, so a pool that carries no budget leaves the reconciliation with nothing to measure
against, and a pool that carries one can answer the only question the owner asks: did the year
cost what we said it would?
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from click.testing import CliRunner

from leasewright.audit import AuditTrail
from leasewright.db.connection import Database
from leasewright.errors import RuleViolation, UnusableInput
from leasewright.service.cam_budget import CamBudgetService
from leasewright.store.cam import CamPoolStore
from test_cli import run_cli, seed

STAMP = "2026-01-05T09:00:00+02:00"


def test_a_pool_budget_is_reported_against_what_it_actually_cost(
    portfolio: dict[str, int], database: Database, audit: AuditTrail
) -> None:
    """The landlord budgets the year, the year costs what it costs, and the gap is the answer.

    Tenants are billed estimates off the budget and reconciled to the actual, so a pool that
    carries no budget leaves the reconciliation with nothing to measure against.
    """
    store = CamPoolStore(database, audit)
    pool = store.create(
        actor="trial",
        occurred_at=STAMP,
        property_id=portfolio["property"],
        fiscal_year=2026,
        name="Operating",
        total_cents=1_200_000,
        budget_cents=1_000_000,
    )
    rows = CamBudgetService(database, audit).variance(property_code="P1", fiscal_year=2026)
    row = next(item for item in rows if item.pool_id == pool.id)
    assert row.budget_cents == 1_000_000
    assert row.actual_cents == 1_200_000
    assert row.variance_cents == -200_000
    assert row.variance_bp == -2_000


def test_a_pool_without_a_budget_reports_no_variance(
    portfolio: dict[str, int], database: Database, audit: AuditTrail
) -> None:
    """No budget is not a zero budget: the variance is unknown, not a 100% overspend."""
    CamPoolStore(database, audit).create(
        actor="trial",
        occurred_at=STAMP,
        property_id=portfolio["property"],
        fiscal_year=2026,
        name="Unbudgeted",
        total_cents=500_000,
    )
    rows = CamBudgetService(database, audit).variance(property_code="P1", fiscal_year=2026)
    row = next(item for item in rows if item.name == "Unbudgeted")
    assert row.budget_cents is None
    assert row.variance_cents is None
    assert row.variance_bp is None


def test_a_budget_can_be_revised_and_the_variance_follows(
    portfolio: dict[str, int], database: Database, audit: AuditTrail
) -> None:
    """A budget that can only be set once is a number from January, not a plan."""
    store = CamPoolStore(database, audit)
    pool = store.create(
        actor="trial",
        occurred_at=STAMP,
        property_id=portfolio["property"],
        fiscal_year=2026,
        name="Operating",
        total_cents=1_200_000,
        budget_cents=1_000_000,
    )
    store.set_budget(
        pool.id,
        budget_cents=1_250_000,
        reason="roof works approved in June",
        actor="trial",
        occurred_at="2026-06-30T09:00:00+02:00",
    )
    row = CamBudgetService(database, audit).variance(property_code="P1", fiscal_year=2026)[0]
    assert row.budget_cents == 1_250_000
    assert row.variance_cents == 50_000
    assert row.variance_bp == 400


def test_a_negative_budget_is_refused(
    portfolio: dict[str, int], database: Database, audit: AuditTrail
) -> None:
    store = CamPoolStore(database, audit)
    pool = store.create(
        actor="trial",
        occurred_at=STAMP,
        property_id=portfolio["property"],
        fiscal_year=2026,
        name="Operating",
        total_cents=1_200_000,
        budget_cents=1_000_000,
    )
    with pytest.raises(UnusableInput):
        store.set_budget(
            pool.id,
            budget_cents=-1,
            reason="typo",
            actor="trial",
            occurred_at=STAMP,
        )


def test_a_closed_pool_keeps_its_budget(
    portfolio: dict[str, int], database: Database, audit: AuditTrail
) -> None:
    """A closed year is history; the budget it was measured against is part of that history."""
    store = CamPoolStore(database, audit)
    pool = store.create(
        actor="trial",
        occurred_at=STAMP,
        property_id=portfolio["property"],
        fiscal_year=2026,
        name="Operating",
        total_cents=1_200_000,
        budget_cents=1_000_000,
    )
    database.execute("UPDATE cam_pools SET status = 'closed' WHERE id = ?", (pool.id,))
    with pytest.raises(RuleViolation):
        store.set_budget(
            pool.id,
            budget_cents=1_250_000,
            reason="too late",
            actor="trial",
            occurred_at=STAMP,
        )


def test_cam_show_states_the_budget_and_says_so_when_there_is_none(tmp_path: Path) -> None:
    """A pool page that hides the budget sends the reader to another command to find it."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    created = run_cli(
        runner,
        db_path,
        "--json",
        "cam",
        "create",
        "--property",
        "P1",
        "--year",
        "2026",
        "--name",
        "Operating",
        "--total-cents",
        "1200000",
        "--budget-cents",
        "1000000",
    )
    assert created.exit_code == 0, created.output
    pool_id = str(json.loads(created.output)["id"])
    shown = run_cli(runner, db_path, "cam", "show", pool_id)
    assert shown.exit_code == 0, shown.output
    assert "10000.00" in shown.output

    plain = run_cli(
        runner,
        db_path,
        "--json",
        "cam",
        "create",
        "--property",
        "P1",
        "--year",
        "2026",
        "--name",
        "Unbudgeted",
        "--total-cents",
        "500000",
    )
    assert plain.exit_code == 0, plain.output
    other = run_cli(runner, db_path, "cam", "show", str(json.loads(plain.output)["id"]))
    assert "not budgeted" in other.output


def test_a_pool_budget_bills_a_monthly_estimate(tmp_path: Path) -> None:
    """The year's CAM is billed as it goes, out of the budget, and the invoice carries it."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    created = run_cli(
        runner,
        db_path,
        "cam",
        "create",
        "--property",
        "P1",
        "--year",
        "2026",
        "--name",
        "Operating",
        "--total-cents",
        "1200000",
        "--budget-cents",
        "1200000",
    )
    assert created.exit_code == 0, created.output
    billed = run_cli(
        runner,
        db_path,
        "cam",
        "estimates",
        "--property",
        "P1",
        "--year",
        "2026",
        "--month",
        "2026-02",
        "--charge-code",
        "CAM",
        "--apply",
    )
    assert billed.exit_code == 0, billed.output
    assert "1000.00" in billed.output

    invoice = run_cli(
        runner, db_path, "--json", "invoice", "generate", "--lease", "L-1", "--day", "2026-02-10"
    )
    assert invoice.exit_code == 0, invoice.output
    lines = json.loads(invoice.output)["invoice"]
    assert lines["total_cents"] == 300_000 + 100_000


def test_the_true_up_credits_the_estimates_already_billed(tmp_path: Path) -> None:
    """Estimates are billed all year; the true-up bills only what the year turned out to cost.

    If the reconciliation ignored the estimates it would bill the whole allocation on top of
    them, which is the tenant paying twice for the same year.
    """
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    created = run_cli(
        runner,
        db_path,
        "--json",
        "cam",
        "create",
        "--property",
        "P1",
        "--year",
        "2026",
        "--name",
        "Operating",
        "--total-cents",
        "1200000",
        "--budget-cents",
        "1200000",
    )
    assert created.exit_code == 0, created.output
    pool_id = str(json.loads(created.output)["id"])
    allocated = run_cli(runner, db_path, "cam", "allocate", pool_id, "--as-of", "2026-01-01")
    assert allocated.exit_code == 0, allocated.output

    for month in ("2026-01", "2026-02"):
        billed = run_cli(
            runner,
            db_path,
            "cam",
            "estimates",
            "--property",
            "P1",
            "--year",
            "2026",
            "--month",
            month,
            "--charge-code",
            "CAM",
            "--apply",
        )
        assert billed.exit_code == 0, billed.output
        generated = run_cli(
            runner,
            db_path,
            "--json",
            "invoice",
            "generate",
            "--lease",
            "L-1",
            "--day",
            f"{month}-10",
        )
        assert generated.exit_code == 0, generated.output
        number = json.loads(generated.output)["invoice"]["number"]
        assert run_cli(runner, db_path, "invoice", "issue", number).exit_code == 0

    reconciliation = run_cli(runner, db_path, "--json", "cam", "reconcile", pool_id)
    assert reconciliation.exit_code == 0, reconciliation.output
    figures = json.loads(reconciliation.output)
    first = figures["rows"][0] if isinstance(figures, dict) and "rows" in figures else figures[0]
    assert first["billed_cents"] == 200_000
    assert first["allocated_cents"] == 1_200_000

    # The difference the true-up would bill is the allocation less the estimates already on
    # the invoices: ten months of budget, not a second full year.
    true_up = run_cli(runner, db_path, "--json", "cam", "true-up", pool_id)
    assert true_up.exit_code == 0, true_up.output
    row = json.loads(true_up.output)[0]
    assert row["difference_cents"] == 1_000_000
