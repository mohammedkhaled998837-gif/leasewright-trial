"""The rent roll as a spreadsheet: the columns, the cents and the period."""

from __future__ import annotations

import csv
import io
from datetime import date

from leasewright.audit import AuditTrail
from leasewright.db.connection import Database
from leasewright.io.exports import RENT_ROLL_COLUMNS, rent_roll_csv
from leasewright.models.lease import Lease
from leasewright.store.lease_terms import EscalationStore


def test_a_running_lease_becomes_one_row_with_its_rent_in_cents(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    text = rent_roll_csv(database, audit, as_of=date(2026, 3, 1))
    rows = list(csv.DictReader(io.StringIO(text)))
    assert len(rows) == 1
    row = rows[0]
    assert list(row) == list(RENT_ROLL_COLUMNS)
    assert row["lease_code"] == active_lease.code
    assert int(row["rent_cents"]) == active_lease.base_rent_cents
    assert int(row["annual_rent_cents"]) == active_lease.base_rent_cents * 12
    assert row["as_of"] == "2026-03-01"
    assert row["end_date"] == "2026-12-31"


def test_an_escalation_shows_the_rent_in_force_not_the_starting_rent(
    active_lease: Lease,
    database: Database,
    audit: AuditTrail,
    escalations: EscalationStore,
) -> None:
    escalations.add(
        actor="trial",
        occurred_at="2026-01-05T09:00:00+02:00",
        lease_id=active_lease.id,
        effective_date=date(2026, 7, 1),
        kind="fixed_percent",
        percent_bp=300,
    )
    before = list(
        csv.DictReader(io.StringIO(rent_roll_csv(database, audit, as_of=date(2026, 6, 1))))
    )
    after = list(
        csv.DictReader(io.StringIO(rent_roll_csv(database, audit, as_of=date(2026, 8, 1))))
    )
    assert int(after[0]["rent_cents"]) > int(before[0]["rent_cents"])


def test_the_roll_is_empty_when_nothing_is_running(database: Database, audit: AuditTrail) -> None:
    text = rent_roll_csv(database, audit, as_of=date(2026, 3, 1))
    assert text.strip().splitlines() == [",".join(RENT_ROLL_COLUMNS)]
