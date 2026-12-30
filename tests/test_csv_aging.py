"""Aged receivables as a spreadsheet: the bucket, the days and the cents."""

from __future__ import annotations

import csv
import io
from datetime import date

from leasewright.audit import AuditTrail
from leasewright.db.connection import Database
from leasewright.io.exports import AGING_COLUMNS, aging_csv
from leasewright.models.lease import Lease
from leasewright.service.invoicing import InvoiceService
from leasewright.store.billing import InvoiceStore

STAMP = "2026-01-05T09:00:00+02:00"


def _issued(active_lease: Lease, database: Database, audit: AuditTrail) -> str:
    invoice = InvoiceService(database, audit).generate_for_lease(
        lease_code=active_lease.code, day=date(2026, 1, 10), actor="trial", occurred_at=STAMP
    )
    InvoiceStore(database, audit).issue(invoice.id, actor="trial", occurred_at=STAMP)
    return invoice.number


def test_an_overdue_invoice_lands_in_the_right_bucket(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    number = _issued(active_lease, database, audit)
    text = aging_csv(database, audit, as_of=date(2026, 3, 5))
    rows = list(csv.DictReader(io.StringIO(text)))
    assert list(rows[0]) == list(AGING_COLUMNS)
    assert rows[0]["invoice_number"] == number
    assert rows[0]["bucket"] == "31-60"
    assert int(rows[0]["days_late"]) > 30
    assert int(rows[0]["outstanding_cents"]) > 0
    assert rows[0]["as_of"] == "2026-03-05"


def test_an_invoice_still_inside_its_terms_is_current(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    _issued(active_lease, database, audit)
    rows = list(csv.DictReader(io.StringIO(aging_csv(database, audit, as_of=date(2026, 1, 15)))))
    assert rows[0]["bucket"] == "current"


def test_the_sheet_is_empty_when_nothing_is_owed(database: Database, audit: AuditTrail) -> None:
    text = aging_csv(database, audit, as_of=date(2026, 3, 5))
    assert text.strip().splitlines() == [",".join(AGING_COLUMNS)]
