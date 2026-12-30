"""Invoice adjustments: the rules that keep a corrected invoice honest."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest
from click.testing import CliRunner

from leasewright.calendar_math import Period
from leasewright.cli import main
from leasewright.domain.adjustments import Adjustment, adjusted_total, check_adjustment
from leasewright.domain.billing import assemble_invoice, rent_lines
from leasewright.domain.escalations import build_schedule
from leasewright.domain.late_fees import LateFeePolicy
from leasewright.errors import RuleViolation, UnusableInput
from leasewright.models.lease import Lease
from leasewright.store.billing import InvoiceStore
from leasewright.store.lease_terms import EscalationStore

JANUARY = Period(date(2026, 1, 1), date(2026, 1, 31))


def test_a_credit_is_accepted() -> None:
    check_adjustment(
        Adjustment(invoice_id=1, amount_cents=-25_000, reason="over-billed CAM"),
        invoice_total_cents=300_000,
        applied_cents=0,
    )


def test_a_zero_adjustment_is_refused() -> None:
    with pytest.raises(UnusableInput):
        check_adjustment(
            Adjustment(invoice_id=1, amount_cents=0, reason="typo"),
            invoice_total_cents=300_000,
            applied_cents=0,
        )


def test_an_adjustment_needs_a_reason() -> None:
    with pytest.raises(UnusableInput):
        check_adjustment(
            Adjustment(invoice_id=1, amount_cents=-100, reason="   "),
            invoice_total_cents=300_000,
            applied_cents=0,
        )


def test_an_adjustment_cannot_take_the_invoice_below_zero() -> None:
    with pytest.raises(RuleViolation):
        check_adjustment(
            Adjustment(invoice_id=1, amount_cents=-300_001, reason="too much"),
            invoice_total_cents=300_000,
            applied_cents=0,
        )


def test_an_adjustment_cannot_undercut_payments_already_applied() -> None:
    with pytest.raises(RuleViolation) as caught:
        check_adjustment(
            Adjustment(invoice_id=1, amount_cents=-100_000, reason="credit"),
            invoice_total_cents=300_000,
            applied_cents=250_000,
        )
    assert caught.value.details["applied_cents"] == 250_000


def test_adjustments_apply_in_order() -> None:
    assert adjusted_total(300_000, [-25_000, 10_000]) == 285_000


def test_an_adjustment_changes_the_outstanding_amount(
    invoices: InvoiceStore,
    active_lease: Lease,
    escalations: EscalationStore,
    portfolio: dict[str, int],
) -> None:
    schedule = build_schedule(
        lease_code=active_lease.code,
        start_date=active_lease.start_date,
        base_rent_cents=active_lease.base_rent_cents,
        escalations=escalations.all(active_lease.id),
        term_end=active_lease.end_date,
    )
    rent = rent_lines(
        schedule=schedule,
        period=JANUARY,
        basis=active_lease.proration_basis,
        charge_code_id=portfolio["rent"],
    )
    draft = assemble_invoice(
        lease=active_lease,
        period=JANUARY,
        issue_date=date(2026, 1, 1),
        due_date=date(2026, 1, 31),
        rent=rent,
        recurring=[],
        tax_rate_bp=0,
    )
    created = invoices.create_from_draft(draft, actor="trial", occurred_at="x")
    adjusted = invoices.adjust(
        created.id, amount_cents=-50_000, reason="over-billed", actor="trial", occurred_at="x"
    )
    assert adjusted.total_cents == 250_000
    assert invoices.outstanding(created.id) == 250_000
    assert [item["amount_cents"] for item in invoices.adjustments(created.id)] == [-50_000]


def test_late_fees_are_assessed_and_applied(
    invoices: InvoiceStore,
    active_lease: Lease,
    escalations: EscalationStore,
    portfolio: dict[str, int],
) -> None:
    schedule = build_schedule(
        lease_code=active_lease.code,
        start_date=active_lease.start_date,
        base_rent_cents=active_lease.base_rent_cents,
        escalations=escalations.all(active_lease.id),
        term_end=active_lease.end_date,
    )
    draft = assemble_invoice(
        lease=active_lease,
        period=JANUARY,
        issue_date=JANUARY.start,
        due_date=JANUARY.end,
        rent=rent_lines(
            schedule=schedule,
            period=JANUARY,
            basis=active_lease.proration_basis,
            charge_code_id=portfolio["rent"],
        ),
        recurring=[],
        tax_rate_bp=0,
    )
    created = invoices.create_from_draft(draft, actor="trial", occurred_at="x")
    invoices.issue(created.id, actor="trial", occurred_at="x")
    policy = LateFeePolicy(grace_days=5, percent_bp=500, flat_cents=2_500)
    dry_run = invoices.assess_late_fees(
        policy=policy, today=date(2026, 3, 1), actor="trial", occurred_at="x"
    )
    assert [fee for _, fee in dry_run] == [17_500]
    assert invoices.get(created.id).total_cents == 300_000
    applied = invoices.assess_late_fees(
        policy=policy, today=date(2026, 3, 1), actor="trial", occurred_at="x", apply=True
    )
    assert [fee for _, fee in applied] == [17_500]
    assert invoices.get(created.id).total_cents == 317_500


def test_the_invoice_show_lists_the_adjustments_that_moved_the_total(
    tmp_path: Path,
) -> None:
    db = str(tmp_path / "show.db")
    cli = CliRunner()
    base = ["--db", db, "--actor", "trial"]
    for args in (
        [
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
        ],
        [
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
        ],
        ["party", "create", "--code", "T1", "--legal-name", "Acme"],
        ["charge-code", "create", "--code", "RENT", "--name", "Base rent", "--kind", "rent"],
        [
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
        ],
        ["lease", "activate", "L-1"],
        ["invoice", "generate", "--lease", "L-1", "--day", "2026-01-10"],
        ["invoice", "issue", "L-1/2026-01"],
        [
            "invoice",
            "adjust",
            "L-1/2026-01",
            "--amount-cents",
            "50000",
            "--reason",
            "service charge error",
        ],
    ):
        assert cli.invoke(main, [*base, *args]).exit_code == 0, args
    shown = cli.invoke(main, [*base, "invoice", "show", "L-1/2026-01"])
    assert shown.exit_code == 0
    assert "service charge error" in shown.output
    assert "3500.00" in shown.output
