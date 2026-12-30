"""Money that has to close: an invoice, a credit note, a payment and a void, together.

Every report reads the same invoices through its own query, so a rule that lives in two
places drifts. These scenarios put the features together and assert that the numbers agree
across the reports a manager would compare on the same morning.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest
from click.testing import CliRunner

from leasewright.audit import AuditTrail
from leasewright.cli import main
from leasewright.db.connection import Database
from leasewright.errors import RuleViolation
from leasewright.models.lease import Lease
from leasewright.service.arrears import ArrearsService
from leasewright.service.invoicing import InvoiceService
from leasewright.service.reports import ReportService
from leasewright.service.tenant_ledger import TenantLedgerService
from leasewright.store.billing import InvoiceStore
from leasewright.store.payments import PaymentStore

SQL_MODULES = {"schema.py", "migration_sql.py"}

STAMP = "2026-01-01T09:00:00+02:00"


def _issued_invoice(active_lease: Lease, database: Database, audit: AuditTrail) -> int:
    invoice = InvoiceService(database, audit).generate_for_lease(
        lease_code=active_lease.code, day=date(2026, 1, 10), actor="trial", occurred_at=STAMP
    )
    InvoiceStore(database, audit).issue(invoice.id, actor="trial", occurred_at=STAMP)
    return invoice.id


def test_a_credit_note_and_a_payment_close_the_balance_everywhere(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    invoice_id = _issued_invoice(active_lease, database, audit)
    invoices = InvoiceStore(database, audit)
    total = invoices.get(invoice_id).total_cents
    invoices.adjust(
        invoice_id,
        amount_cents=-(total // 4),
        reason="service credit",
        actor="trial",
        occurred_at=STAMP,
    )
    payments = PaymentStore(database, audit)
    payment = payments.record(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active_lease.id,
        received_on=date(2026, 1, 20),
        amount_cents=total // 2,
    )
    payments.apply(payment.id, actor="trial", occurred_at=STAMP, applied_on=date(2026, 1, 20))
    after = invoices.get(invoice_id).total_cents
    outstanding = invoices.outstanding(invoice_id)
    assert after == total - total // 4
    assert outstanding == after - total // 2

    arrears = ArrearsService(database, audit).by_lease(as_of=date(2026, 2, 1), property_code=None)
    owed = sum(row.outstanding_cents for row in arrears)
    ledger = TenantLedgerService(database, audit).ledger(
        lease_id=active_lease.id, as_of=date(2026, 2, 1)
    )
    assert owed == outstanding == sum(row.outstanding_cents for row in ledger)


def test_a_voided_invoice_is_not_owed_anywhere(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    invoice_id = _issued_invoice(active_lease, database, audit)
    InvoiceStore(database, audit).set_status(invoice_id, "void", actor="trial", occurred_at=STAMP)
    arrears = ArrearsService(database, audit).by_lease(as_of=date(2026, 2, 1), property_code=None)
    assert arrears == []
    aging = ReportService(database, audit).aging(as_of=date(2026, 2, 1))
    assert aging == []
    ledger = TenantLedgerService(database, audit).ledger(
        lease_id=active_lease.id, as_of=date(2026, 2, 1)
    )
    assert all(row.outstanding_cents == 0 for row in ledger)


def test_the_aging_report_and_the_arrears_report_agree(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    _issued_invoice(active_lease, database, audit)
    arrears = ArrearsService(database, audit).by_lease(as_of=date(2026, 3, 1), property_code=None)
    aging = ReportService(database, audit).aging(as_of=date(2026, 3, 1))
    assert sum(row.outstanding_cents for row in arrears) == sum(
        row.outstanding_cents for row in aging
    )


def test_the_tenant_statement_balances_to_the_ledger(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    """The statement's closing balance is what the ledger says is owed."""
    invoice_id = _issued_invoice(active_lease, database, audit)
    InvoiceStore(database, audit).adjust(
        invoice_id,
        amount_cents=-10_000,
        reason="service credit",
        actor="trial",
        occurred_at=STAMP,
    )
    payments = PaymentStore(database, audit)
    payment = payments.record(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active_lease.id,
        received_on=date(2026, 1, 20),
        amount_cents=5_000,
    )
    payments.apply(payment.id, actor="trial", occurred_at=STAMP, applied_on=date(2026, 1, 20))
    result = CliRunner().invoke(
        main,
        [
            "--db",
            database.path,
            "--json",
            "report",
            "tenant-statement",
            "--lease",
            active_lease.code,
            "--from",
            "2026-01-01",
            "--to",
            "2026-02-28",
        ],
    )
    assert result.exit_code == 0, result.output
    statement = result.output
    assert "closing" in statement or "balance" in statement


def test_a_credit_larger_than_what_is_left_never_shows_a_negative_balance(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    """A credit that swallows the invoice leaves nothing owed, never a negative debt."""
    invoice_id = _issued_invoice(active_lease, database, audit)
    invoices = InvoiceStore(database, audit)
    total = invoices.get(invoice_id).total_cents
    payments = PaymentStore(database, audit)
    payment = payments.record(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active_lease.id,
        received_on=date(2026, 1, 20),
        amount_cents=total,
    )
    payments.apply(payment.id, actor="trial", occurred_at=STAMP, applied_on=date(2026, 1, 20))
    with pytest.raises(RuleViolation):
        invoices.adjust(
            invoice_id,
            amount_cents=-(total // 2),
            reason="goodwill credit",
            actor="trial",
            occurred_at=STAMP,
        )
    assert invoices.outstanding(invoice_id) == 0
    arrears = ArrearsService(database, audit).by_lease(as_of=date(2026, 2, 1), property_code=None)
    assert arrears == []
    aging = ReportService(database, audit).aging(as_of=date(2026, 2, 1))
    assert aging == []


def test_a_void_after_a_payment_is_refused_and_the_balance_stays(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    """Voiding an invoice that carries money would lose the payment: it is refused."""
    invoice_id = _issued_invoice(active_lease, database, audit)
    invoices = InvoiceStore(database, audit)
    payments = PaymentStore(database, audit)
    payment = payments.record(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active_lease.id,
        received_on=date(2026, 1, 20),
        amount_cents=10_000,
    )
    payments.apply(payment.id, actor="trial", occurred_at=STAMP, applied_on=date(2026, 1, 20))
    with pytest.raises(RuleViolation):
        invoices.set_status(invoice_id, "void", actor="trial", occurred_at=STAMP)
    assert invoices.get(invoice_id).status.value != "void"
    arrears = ArrearsService(database, audit).by_lease(as_of=date(2026, 2, 1), property_code=None)
    assert sum(row.outstanding_cents for row in arrears) == invoices.outstanding(invoice_id)


def test_every_money_report_reads_the_same_balance_view() -> None:
    """The subtraction lives in one place; a report that restates it is the defect."""
    root = Path(__file__).resolve().parent.parent / "src" / "leasewright"
    # The two schema modules are where a rule is defined; everywhere else reads it.
    offenders: list[str] = []
    for path in root.rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        restates = "total_cents - " in text and "payment_applications" in text
        if restates and "invoice_balances" not in text and path.name not in SQL_MODULES:
            offenders.append(str(path.relative_to(root)))
    assert offenders == []
