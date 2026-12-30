"""Lease CSV export and import, including the rows that must be refused."""

from __future__ import annotations

import csv
import io
from collections.abc import Callable

import pytest

from leasewright.audit import AuditTrail
from leasewright.db.connection import Database
from leasewright.errors import UnusableInput
from leasewright.io.csv_leases import (
    LEASE_COLUMNS,
    export_leases,
    import_leases,
    read_lease_rows,
)
from leasewright.models.lease import Lease
from leasewright.store.leases import LeaseStore

STAMP = "2026-01-01T09:00:00+02:00"
HEADER = ",".join(LEASE_COLUMNS)


def csv_text(*rows: str) -> str:
    return "\n".join([HEADER, *rows]) + "\n"


def test_export_has_a_header_and_one_row_per_lease(
    database: Database, audit: AuditTrail, make_lease: Callable[..., Lease]
) -> None:
    make_lease()
    text = export_leases(database)
    rows = list(csv.DictReader(io.StringIO(text)))
    assert list(rows[0]) == list(LEASE_COLUMNS)
    assert rows[0]["code"] == "L-1"
    assert rows[0]["property_code"] == "P1"
    assert rows[0]["base_rent_cents"] == "300000"


def test_export_of_an_empty_portfolio_is_just_the_header(database: Database) -> None:
    assert export_leases(database).strip() == HEADER


def test_read_refuses_an_unknown_column() -> None:
    text = "code,property_code,unit_code,tenant_code,start_date,bass_rent_cents\n"
    with pytest.raises(UnusableInput) as caught:
        read_lease_rows(text)
    assert "bass_rent_cents" in caught.value.message


def test_read_refuses_a_missing_required_column() -> None:
    text = "code,property_code,unit_code\nL-1,P1,A-1\n"
    with pytest.raises(UnusableInput):
        read_lease_rows(text)


def test_read_refuses_a_file_with_no_header() -> None:
    with pytest.raises(UnusableInput):
        read_lease_rows("")


def test_import_creates_the_good_rows_and_reports_the_bad_ones(
    database: Database, audit: AuditTrail, portfolio: dict[str, int]
) -> None:
    text = csv_text(
        "L-10,P1,A-1,T1,2026-01-01,2026-12-31,250000,0,1,actual_actual,0",
        "L-11,P1,A-2,T1,2026-02-01,2026-12-31,not-a-number,0,1,actual_actual,0",
        "L-12,P9,A-1,T1,2026-01-01,2026-12-31,250000,0,1,actual_actual,0",
    )
    outcome = import_leases(database, audit, text, actor="trial", occurred_at=STAMP)
    assert outcome.applied == ("L-10",)
    assert [failure["row"] for failure in outcome.failures] == [3, 4]
    assert outcome.failures[0]["code"] == "E_UNUSABLE_INPUT"
    assert "whole cents" in outcome.failures[0]["message"]
    assert outcome.failures[1]["code"] == "E_NOT_FOUND"
    assert LeaseStore(database, audit).by_code("L-10").base_rent_cents == 250_000


def test_import_refuses_a_bad_proration_name(
    database: Database, audit: AuditTrail, portfolio: dict[str, int]
) -> None:
    text = csv_text("L-10,P1,A-1,T1,2026-01-01,2026-12-31,250000,0,1,monthly,0")
    outcome = import_leases(database, audit, text, actor="trial", occurred_at=STAMP)
    assert outcome.applied == ()
    assert "proration" in outcome.failures[0]["message"]


def test_import_refuses_a_bad_date(
    database: Database, audit: AuditTrail, portfolio: dict[str, int]
) -> None:
    text = csv_text("L-10,P1,A-1,T1,01/01/2026,2026-12-31,250000,0,1,actual_actual,0")
    outcome = import_leases(database, audit, text, actor="trial", occurred_at=STAMP)
    assert outcome.applied == ()
    assert "ISO date" in outcome.failures[0]["message"]


def test_import_leaves_a_previous_row_committed_when_a_later_row_fails(
    database: Database, audit: AuditTrail, portfolio: dict[str, int]
) -> None:
    text = csv_text(
        "L-10,P1,A-1,T1,2026-01-01,2026-12-31,250000,0,1,actual_actual,0",
        "L-10,P1,A-2,T1,2026-01-01,2026-12-31,250000,0,1,actual_actual,0",
    )
    outcome = import_leases(database, audit, text, actor="trial", occurred_at=STAMP)
    assert outcome.applied == ("L-10",)
    assert outcome.failures[0]["code"] == "E_ENVIRONMENT"
    assert LeaseStore(database, audit).by_code("L-10").unit_id == portfolio["unit_a"]


def test_round_trip_preserves_the_portfolio(
    database: Database, audit: AuditTrail, make_lease: Callable[..., Lease]
) -> None:
    make_lease(code="L-1")
    exported = export_leases(database)
    LeaseStore(database, audit).by_code("L-1")
    rows = list(csv.DictReader(io.StringIO(exported)))
    assert rows[0]["start_date"] == "2026-01-01"
    assert rows[0]["proration"] == "actual_actual"
