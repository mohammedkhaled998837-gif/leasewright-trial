"""Late payment interest: whole months after a grace period, rounded down."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest
from click.testing import CliRunner

from leasewright.calendar_math import Period, ProrationBasis
from leasewright.domain.billing import rent_lines
from leasewright.domain.escalations import RentStep
from leasewright.domain.tax import credit_split
from leasewright.errors import UnusableInput
from leasewright.money import apply_ratio
from leasewright.service.late_fees import late_fee_cents, months_late
from test_cli import run_cli, seed


@pytest.mark.parametrize(
    ("days_late", "grace", "expected"),
    [(0, 0, 0), (29, 0, 0), (30, 0, 1), (59, 0, 1), (60, 0, 2), (45, 30, 0), (60, 30, 1)],
)
def test_only_whole_months_are_charged(days_late: int, grace: int, expected: int) -> None:
    """A partial month is not billed: a fee that rounds up cannot be checked against a lease."""
    assert months_late(days_late, grace_days=grace) == expected


def test_the_fee_is_the_rate_on_the_whole_months_late() -> None:
    """Two percent a month on 1,000.00 for two months is 40.00, and never a cent more."""
    assert late_fee_cents(100_000, days_late=75, percent_bp=200, grace_days=5) == 4_000


def test_a_credit_has_no_interest() -> None:
    """Interest runs on money owed, so a negative balance is refused rather than inverted."""
    with pytest.raises(UnusableInput):
        late_fee_cents(-100, days_late=90, percent_bp=200, grace_days=0)


def test_the_report_charges_an_overdue_invoice(tmp_path: Path) -> None:
    """The number a manager quotes on the phone: principal plus interest to the day asked about."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    generated = run_cli(
        runner, db_path, "--json", "invoice", "generate", "--lease", "L-1", "--day", "2026-02-01"
    )
    number = json.loads(generated.output)["invoice"]["number"]
    assert run_cli(runner, db_path, "invoice", "issue", number).exit_code == 0
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "late-fees",
        "--as-of",
        "2026-06-30",
        "--percent-bp",
        "200",
    )
    assert result.exit_code == 0, result.output
    rows = json.loads(result.output)["rows"]
    assert [row["invoice_number"] for row in rows] == [number]
    assert rows[0]["months_charged"] == 3
    assert rows[0]["fee_cents"] == 300_000 * 200 * 3 // 10_000


def test_the_grace_period_and_the_minimum_are_both_honoured(tmp_path: Path) -> None:
    """A lease that gives thirty days of grace charges nothing for the first month."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    generated = run_cli(
        runner, db_path, "--json", "invoice", "generate", "--lease", "L-1", "--day", "2026-02-01"
    )
    number = json.loads(generated.output)["invoice"]["number"]
    assert run_cli(runner, db_path, "invoice", "issue", number).exit_code == 0
    grace = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "late-fees",
        "--as-of",
        "2026-03-05",
        "--percent-bp",
        "200",
        "--grace-days",
        "30",
    )
    assert grace.exit_code == 0, grace.output
    assert json.loads(grace.output)["fee_cents"] == 0
    skipped = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "late-fees",
        "--as-of",
        "2026-06-30",
        "--percent-bp",
        "200",
        "--min-days",
        "200",
    )
    assert skipped.exit_code == 0, skipped.output
    assert json.loads(skipped.output)["rows"] == []


def test_a_credit_takes_back_the_tax_half_up() -> None:
    """1.01 off an invoice of 2.00 with 1.00 taxable takes 51 cents of base, not 50.

    The share is a division of cents, so it is rounded the way the rest of the money in the
    repository is rounded. Python's round() on a float breaks the tie to the even cent, which
    loses a cent of base and a cent of tax on every such credit.
    """
    split = credit_split(
        amount_cents=-101,
        subtotal_cents=200,
        taxable_base_cents=100,
        invoice_tax_cents=100,
    )
    assert split.taxable_cents == -51
    assert split.tax_cents == -51


@pytest.mark.parametrize("amount", [10_002, 10_001, 10_003, 9_999, 100_005])
def test_a_month_split_into_chunks_still_bills_the_whole_month(amount: int) -> None:
    """Three chunks of a 31-day month must add up to the month, not a cent either side.

    Rounding every chunk on its own loses or gains a cent whenever the month does not divide
    evenly, which the file's own docstring calls exact proration. The rounding belongs to the
    total, and the cents are then handed to the chunks that lost the most in the division.
    """
    period = Period(date(2026, 1, 1), date(2026, 1, 31))
    schedule = [
        RentStep(amount_cents=amount, start=date(2026, 1, 1), end=date(2026, 1, 10)),
        RentStep(amount_cents=amount, start=date(2026, 1, 11), end=date(2026, 1, 20)),
        RentStep(amount_cents=amount, start=date(2026, 1, 21), end=date(2026, 1, 31)),
    ]
    lines = rent_lines(
        schedule=schedule,
        period=period,
        basis=ProrationBasis.ACTUAL_ACTUAL,
        charge_code_id=1,
    )
    assert len(lines) == 3
    assert sum(line.amount_cents for line in lines) == apply_ratio(amount, 31, 31)


def test_the_late_fees_take_one_lease(tmp_path: Path) -> None:
    """A call about one tenant reads one tenant's interest."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    generated = run_cli(
        runner, db_path, "--json", "invoice", "generate", "--lease", "L-1", "--day", "2026-02-01"
    )
    number = json.loads(generated.output)["invoice"]["number"]
    assert run_cli(runner, db_path, "invoice", "issue", number).exit_code == 0
    other = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "late-fees",
        "--as-of",
        "2026-06-30",
        "--percent-bp",
        "200",
        "--lease",
        "L-9",
    )
    assert other.exit_code == 0, other.output
    assert json.loads(other.output)["rows"] == []


def test_the_interest_adds_up_per_property(tmp_path: Path) -> None:
    """The number a report quotes is per building, not per invoice."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    generated = run_cli(
        runner, db_path, "--json", "invoice", "generate", "--lease", "L-1", "--day", "2026-02-01"
    )
    number = json.loads(generated.output)["invoice"]["number"]
    assert run_cli(runner, db_path, "invoice", "issue", number).exit_code == 0
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "late-fees",
        "--as-of",
        "2026-06-30",
        "--percent-bp",
        "200",
        "--by-property",
    )
    assert result.exit_code == 0, result.output
    rows = json.loads(result.output)
    assert [(row["key"], row["rows"]) for row in rows] == [("P1", 1)]
    assert rows[0]["total"] == 300_000 * 200 * 3 // 10_000


def test_the_interest_summary_can_leave_as_a_sheet(tmp_path: Path) -> None:
    """The per-property summary is what a report pack needs, so it has to reach the file."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    generated = run_cli(
        runner, db_path, "--json", "invoice", "generate", "--lease", "L-1", "--day", "2026-02-01"
    )
    number = json.loads(generated.output)["invoice"]["number"]
    assert run_cli(runner, db_path, "invoice", "issue", number).exit_code == 0
    sheet = tmp_path / "fees-by-property.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "late-fees",
        "--as-of",
        "2026-06-30",
        "--percent-bp",
        "200",
        "--by-property",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    lines = sheet.read_text(encoding="utf-8").strip().splitlines()
    assert lines[0] == "key,rows,total"
    assert lines[1].startswith("P1,1,")
