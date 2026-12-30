"""What an invoice said when it was issued: one subtraction, read from one place.

A statement shows the invoice at what it said on the day, and every credit note as its own
dated line, so the tenant can follow the arithmetic. That "as issued" figure is the current
total less the adjustments recorded against it, and it used to be written out in two queries
in the same module - the same rule in two places, which is how the two drift apart.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

from leasewright.audit import AuditTrail
from leasewright.calendar_math import Period
from leasewright.db.connection import Database
from leasewright.models.lease import Lease
from leasewright.service.invoicing import InvoiceService
from leasewright.service.statements import StatementService
from leasewright.store.billing import InvoiceStore

SQL_MODULES = {"schema.py", "migration_sql.py"}

STAMP = "2026-01-05T09:00:00+02:00"
YEAR = Period(date(2026, 1, 1), date(2026, 12, 31))


def test_the_statement_shows_the_invoice_as_it_was_issued(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    invoice = InvoiceService(database, audit).generate_for_lease(
        lease_code=active_lease.code, day=date(2026, 1, 10), actor="trial", occurred_at=STAMP
    )
    issued = InvoiceStore(database, audit).issue(invoice.id, actor="trial", occurred_at=STAMP)
    InvoiceStore(database, audit).adjust(
        issued.id,
        amount_cents=-50_000,
        reason="credit note for overbilled CAM",
        actor="trial",
        occurred_at=STAMP,
    )
    statement = StatementService(database, audit).build(lease_code=active_lease.code, period=YEAR)
    assert statement.billed_cents == issued.subtotal_cents + issued.tax_cents
    assert statement.credited_cents == 50_000
    assert statement.closing_balance_cents == statement.billed_cents - 50_000


def test_the_as_issued_figure_is_written_in_one_place() -> None:
    """A module that subtracts the adjustments by hand is the defect this guards."""
    root = Path(__file__).resolve().parent.parent / "src" / "leasewright"
    # The two schema modules are where a rule is defined; everywhere else reads it.
    offenders: list[str] = []
    for path in root.rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        restates = (
            "total_cents - COALESCE((SELECT sum(a.amount_cents) FROM invoice_adjustments" in text
        )
        if restates and path.name not in SQL_MODULES:
            offenders.append(str(path.relative_to(root)))
    assert offenders == []
