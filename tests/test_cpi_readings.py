"""A CPI escalation is billed from a recorded index change.

The domain has known how to apply a CPI step with a floor and a cap for a while, and refused
to guess a missing reading - but nothing in the application ever supplied one, so a lease
with a CPI step could not be invoiced at all. This is the missing half: the published change
is recorded once, against the date it applies from, and every CPI step reads it.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date

import pytest

from leasewright.audit import AuditTrail
from leasewright.db.connection import Database
from leasewright.errors import Conflict, RuleViolation
from leasewright.models.enums import EscalationKind
from leasewright.models.lease import Lease
from leasewright.service.invoicing import InvoiceService
from leasewright.store.billing import InvoiceStore
from leasewright.store.cpi import CpiStore
from leasewright.store.lease_terms import EscalationStore
from leasewright.store.leases import LeaseStore

STAMP = "2026-01-05T09:00:00+02:00"


@pytest.fixture
def cpi_lease(
    make_lease: Callable[..., Lease],
    leases: LeaseStore,
    escalations: EscalationStore,
) -> Lease:
    """A lease that runs into 2027 and steps with CPI on the first of that year."""
    created = make_lease(code="L-CPI", end_date=date(2027, 12, 31))
    running = leases.set_status(created.id, "active", actor="trial", occurred_at=STAMP)
    escalations.add(
        actor="trial",
        occurred_at=STAMP,
        lease_id=running.id,
        effective_date=date(2027, 1, 1),
        kind=EscalationKind.CPI,
        floor_bp=200,
        cap_bp=800,
    )
    return running


def test_the_recorded_change_is_billed_and_the_cap_holds(
    cpi_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    CpiStore(database, audit).record(
        actor="trial",
        occurred_at=STAMP,
        effective=date(2027, 1, 1),
        change_bp=900,
        source="BLS CPI-U, December release",
    )
    invoice = InvoiceService(database, audit).generate_for_lease(
        lease_code=cpi_lease.code, day=date(2027, 1, 15), actor="trial", occurred_at=STAMP
    )
    lines = InvoiceStore(database, audit).lines(invoice.id)
    assert [line.amount_cents for line in lines] == [324_000]


def test_the_month_before_the_step_still_bills_the_old_rent(
    cpi_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    CpiStore(database, audit).record(
        actor="trial",
        occurred_at=STAMP,
        effective=date(2027, 1, 1),
        change_bp=900,
        source="BLS CPI-U, December release",
    )
    invoice = InvoiceService(database, audit).generate_for_lease(
        lease_code=cpi_lease.code, day=date(2026, 12, 15), actor="trial", occurred_at=STAMP
    )
    lines = InvoiceStore(database, audit).lines(invoice.id)
    assert [line.amount_cents for line in lines] == [300_000]


def test_a_cpi_step_with_no_reading_is_still_refused_and_says_which_date(
    cpi_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    with pytest.raises(RuleViolation) as caught:
        InvoiceService(database, audit).generate_for_lease(
            lease_code=cpi_lease.code, day=date(2027, 1, 15), actor="trial", occurred_at=STAMP
        )
    assert "2027-01-01" in str(caught.value)


def test_one_reading_per_date_and_a_different_one_needs_a_replacement(
    database: Database, audit: AuditTrail
) -> None:
    store = CpiStore(database, audit)
    first = store.record(
        actor="trial",
        occurred_at=STAMP,
        effective=date(2027, 1, 1),
        change_bp=300,
        source="provisional",
    )
    again = store.record(
        actor="trial",
        occurred_at=STAMP,
        effective=date(2027, 1, 1),
        change_bp=300,
        source="provisional",
    )
    assert again.change_bp == first.change_bp
    with pytest.raises(Conflict):
        store.record(
            actor="trial",
            occurred_at=STAMP,
            effective=date(2027, 1, 1),
            change_bp=350,
            source="revised",
        )
    replaced = store.record(
        actor="trial",
        occurred_at=STAMP,
        effective=date(2027, 1, 1),
        change_bp=350,
        source="revised",
        replace=True,
    )
    assert replaced.change_bp == 350
    assert store.readings() == {date(2027, 1, 1): 350}


def test_recording_a_reading_is_audited(database: Database, audit: AuditTrail) -> None:
    CpiStore(database, audit).record(
        actor="trial",
        occurred_at=STAMP,
        effective=date(2027, 1, 1),
        change_bp=300,
        source="BLS",
    )
    actions = [row["action"] for row in database.query("SELECT action FROM audit_log")]
    assert "cpi.record" in actions
