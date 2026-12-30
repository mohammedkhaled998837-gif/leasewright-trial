"""Guarantees: who stands behind a lease, and for how much of the arrears."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from leasewright.audit import AuditTrail
from leasewright.db.connection import Database
from leasewright.domain.guarantees import coverage_for
from leasewright.errors import Conflict, NotFound, RuleViolation, UnusableInput
from leasewright.models.lease import Guarantor, Lease
from leasewright.service.disposition import DispositionService
from leasewright.service.invoicing import InvoiceService
from leasewright.store.billing import InvoiceStore
from leasewright.store.deposits import DepositStore
from leasewright.store.guarantees import GuarantorStore
from leasewright.store.leases import LeaseStore

STAMP = "2026-01-05T09:00:00+02:00"


@pytest.fixture
def guarantors(database: Database, audit: AuditTrail) -> GuarantorStore:
    return GuarantorStore(database, audit)


def _guarantor(cap: int | None, expires: date | None) -> Guarantor:
    return Guarantor(
        id=1,
        lease_id=1,
        party_id=2,
        cap_cents=cap,
        expires_on=expires,
        created_at=STAMP,
    )


def test_an_uncapped_guarantee_covers_everything_owed() -> None:
    coverage = coverage_for(
        guarantor=_guarantor(None, None),
        name="Parent Co",
        outstanding_cents=450_000,
        as_of=date(2026, 6, 30),
    )
    assert coverage.covered_cents == 450_000
    assert coverage.limited_by == "full"


def test_a_cap_limits_the_coverage_and_says_so() -> None:
    coverage = coverage_for(
        guarantor=_guarantor(200_000, None),
        name="Parent Co",
        outstanding_cents=450_000,
        as_of=date(2026, 6, 30),
    )
    assert coverage.covered_cents == 200_000
    assert coverage.limited_by == "cap"


def test_a_cap_above_the_arrears_covers_only_the_arrears() -> None:
    coverage = coverage_for(
        guarantor=_guarantor(900_000, None),
        name="Parent Co",
        outstanding_cents=450_000,
        as_of=date(2026, 6, 30),
    )
    assert coverage.covered_cents == 450_000
    assert coverage.limited_by == "full"


def test_an_expired_guarantee_covers_nothing() -> None:
    coverage = coverage_for(
        guarantor=_guarantor(None, date(2026, 3, 31)),
        name="Parent Co",
        outstanding_cents=450_000,
        as_of=date(2026, 6, 30),
    )
    assert coverage.covered_cents == 0
    assert coverage.limited_by == "expired"


def test_nothing_owed_means_nothing_covered() -> None:
    coverage = coverage_for(
        guarantor=_guarantor(None, None),
        name="Parent Co",
        outstanding_cents=0,
        as_of=date(2026, 6, 30),
    )
    assert coverage.covered_cents == 0


def test_the_same_party_cannot_guarantee_a_lease_twice(
    guarantors: GuarantorStore, active_lease: Lease, portfolio: dict[str, int]
) -> None:
    guarantors.create(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active_lease.id,
        party_id=portfolio["party"],
    )
    with pytest.raises(Conflict):
        guarantors.create(
            actor="trial",
            occurred_at=STAMP,
            lease_id=active_lease.id,
            party_id=portfolio["party"],
        )


def test_a_negative_cap_is_refused(guarantors: GuarantorStore, active_lease: Lease) -> None:
    with pytest.raises(UnusableInput):
        guarantors.create(
            actor="trial",
            occurred_at=STAMP,
            lease_id=active_lease.id,
            party_id=1,
            cap_cents=-1,
        )


def test_a_missing_lease_is_reported_as_not_found(guarantors: GuarantorStore) -> None:
    with pytest.raises(NotFound):
        guarantors.create(
            actor="trial", occurred_at=STAMP, lease_id=999, party_id=1, cap_cents=100
        )


def test_the_disposition_shows_what_the_guarantee_covers(
    active_lease: Lease,
    guarantors: GuarantorStore,
    deposits: DepositStore,
    database: Database,
    audit: AuditTrail,
    portfolio: dict[str, int],
) -> None:
    invoice = InvoiceService(database, audit).generate_for_lease(
        lease_code=active_lease.code, day=date(2026, 1, 10), actor="trial", occurred_at=STAMP
    )
    InvoiceStore(database, audit).issue(invoice.id, actor="trial", occurred_at=STAMP)
    deposits.record(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active_lease.id,
        kind="held",
        amount_cents=100_000,
        occurred_on=date(2026, 1, 1),
    )
    guarantors.create(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active_lease.id,
        party_id=portfolio["party"],
        cap_cents=150_000,
    )
    terminated = LeaseStore(database, audit).terminate(
        active_lease.id,
        terminated_on=date(2026, 6, 30),
        reason="tenant relocated",
        actor="trial",
        occurred_at=STAMP,
    )
    disposition = DispositionService(database, audit).build(lease_code=terminated.code)
    assert disposition.tenant_owes_cents > 0
    assert disposition.guarantees[0].covered_cents == min(150_000, disposition.tenant_owes_cents)
    assert disposition.guaranteed_cents <= disposition.tenant_owes_cents


def test_a_cap_of_zero_is_refused(guarantors: GuarantorStore, active_lease: Lease) -> None:
    """Zero and no cap read the same on the file and mean opposite things at the end."""
    with pytest.raises(UnusableInput):
        guarantors.create(
            actor="trial",
            occurred_at=STAMP,
            lease_id=active_lease.id,
            party_id=1,
            cap_cents=0,
        )


def test_a_guarantee_expiring_before_the_lease_starts_is_refused(
    guarantors: GuarantorStore, active_lease: Lease
) -> None:
    """A guarantee that ran out before the tenancy began stands behind nothing."""
    with pytest.raises(RuleViolation):
        guarantors.create(
            actor="trial",
            occurred_at=STAMP,
            lease_id=active_lease.id,
            party_id=1,
            expires_on=active_lease.start_date - timedelta(days=1),
        )
