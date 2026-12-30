"""A period's statement reports the deposits held at the end of that period.

The statement used to sum every deposit movement the property ever had, so a January
statement printed in March showed a deposit taken in February: a number that belongs to
another month's story and makes the statement disagree with the day it names.
"""

from __future__ import annotations

from datetime import date

import pytest

from leasewright.audit import AuditTrail
from leasewright.db.connection import Database
from leasewright.domain import deposits as deposits_module
from leasewright.models.lease import Lease
from leasewright.service.owner_statement import OwnerStatementService
from leasewright.store.deposits import DepositStore

STAMP = "2026-01-05T09:00:00+02:00"


@pytest.fixture
def deposit_taken_late(active_lease: Lease, database: Database, audit: AuditTrail) -> int:
    """A deposit recorded on 10 February, after the January statement was closed."""
    DepositStore(database, audit).record(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active_lease.id,
        kind=deposits_module.HELD,
        amount_cents=60_000,
        occurred_on=date(2026, 2, 10),
    )
    return 60_000


def test_a_statement_does_not_show_a_deposit_taken_after_its_period(
    deposit_taken_late: int, database: Database, audit: AuditTrail
) -> None:
    statement = OwnerStatementService(database, audit).build(
        property_code="P1", period_start=date(2026, 1, 1), period_end=date(2026, 1, 31)
    )
    assert statement.deposits_held_cents == 0


def test_a_statement_does_show_a_deposit_taken_inside_its_period(
    deposit_taken_late: int, database: Database, audit: AuditTrail
) -> None:
    statement = OwnerStatementService(database, audit).build(
        property_code="P1", period_start=date(2026, 2, 1), period_end=date(2026, 2, 28)
    )
    assert statement.deposits_held_cents == 60_000


def test_a_later_statement_still_carries_the_deposit(
    deposit_taken_late: int, database: Database, audit: AuditTrail
) -> None:
    statement = OwnerStatementService(database, audit).build(
        property_code="P1", period_start=date(2026, 3, 1), period_end=date(2026, 3, 31)
    )
    assert statement.deposits_held_cents == 60_000
