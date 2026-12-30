"""Rent billed twice: warned where the charge is added and where the invoice is read.

A lease with a base rent and a separate rent charge is a real arrangement, so this
is never a refusal. What it must not be is silent: the person who adds the charge
and the person who reviews the invoice are usually not the same person.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import date
from typing import Any

from click.testing import CliRunner

from leasewright.audit import AuditTrail
from leasewright.cli import main
from leasewright.db.connection import Database
from leasewright.domain.billing import (
    double_rent_message,
    doubled_rent_lines,
    rent_charge_overlaps_base_rent,
)
from leasewright.models.lease import Lease
from leasewright.models.money_docs import InvoiceLine
from leasewright.models.portfolio import ChargeCode
from leasewright.service.invoicing import InvoiceService
from leasewright.store.charge_codes import ChargeCodeStore
from leasewright.store.lease_terms import LeaseChargeStore

STAMP = "2026-01-01T09:00:00+02:00"
ACTOR = "trial"


def _codes(database: Database, audit: AuditTrail) -> dict[str, ChargeCode]:
    return {code.code: code for code in ChargeCodeStore(database, audit).all()}


def test_a_rent_charge_on_a_lease_with_base_rent_is_flagged(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    codes = _codes(database, audit)
    assert rent_charge_overlaps_base_rent(active_lease, codes["RENT"])
    assert not rent_charge_overlaps_base_rent(active_lease, codes["CAM"])


def test_a_lease_without_base_rent_is_not_flagged(
    make_lease: Callable[..., Lease], database: Database, audit: AuditTrail
) -> None:
    charge_only = make_lease(code="L-2", base_rent_cents=0)
    assert not rent_charge_overlaps_base_rent(charge_only, _codes(database, audit)["RENT"])


def test_the_message_says_the_amount_and_the_code(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    message = double_rent_message(active_lease, _codes(database, audit)["RENT"])
    assert active_lease.code in message
    assert "3000.00" in message
    assert "RENT" in message


def test_the_cli_warns_when_the_charge_is_added(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    result = CliRunner().invoke(
        main,
        [
            "--db",
            database.path,
            "--actor",
            ACTOR,
            "lease",
            "charge",
            "add",
            active_lease.code,
            "--charge-code",
            "RENT",
            "--amount-cents",
            "100000",
            "--frequency",
            "monthly",
            "--start",
            "2026-02-01",
        ],
    )
    assert result.exit_code == 0, result.output
    assert "warning:" in result.output
    assert "rent twice" in result.output


def test_the_cli_is_quiet_for_a_non_rent_charge(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    result = CliRunner().invoke(
        main,
        [
            "--db",
            database.path,
            "--actor",
            ACTOR,
            "lease",
            "charge",
            "add",
            active_lease.code,
            "--charge-code",
            "CAM",
            "--amount-cents",
            "50000",
            "--frequency",
            "monthly",
            "--start",
            "2026-02-01",
        ],
    )
    assert result.exit_code == 0, result.output
    assert "warning:" not in result.output


def test_the_charge_keeps_the_warning_in_the_json_payload(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    result = CliRunner().invoke(
        main,
        [
            "--db",
            database.path,
            "--actor",
            ACTOR,
            "--json",
            "lease",
            "charge",
            "add",
            active_lease.code,
            "--charge-code",
            "RENT",
            "--amount-cents",
            "100000",
            "--frequency",
            "monthly",
            "--start",
            "2026-02-01",
        ],
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    assert "rent twice" in payload["warning"]


def test_an_invoice_that_bills_rent_twice_is_marked(
    active_lease: Lease,
    database: Database,
    audit: AuditTrail,
    charge_codes: dict[int, ChargeCode],
) -> None:
    """The reviewer sees the marker next to the line and the warning below it."""
    codes = _codes(database, audit)
    LeaseChargeStore(database, audit).add(
        actor=ACTOR,
        occurred_at=STAMP,
        lease_id=active_lease.id,
        charge_code_id=codes["RENT"].id,
        amount_cents=300_000,
        frequency="monthly",
        start_date=date(2026, 1, 1),
    )
    record = InvoiceService(database, audit).generate_for_lease(
        lease_code=active_lease.code, day=date(2026, 1, 15), actor=ACTOR, occurred_at=STAMP
    )
    result = CliRunner().invoke(
        main, ["--db", database.path, "--actor", ACTOR, "invoice", "show", record.number]
    )
    assert result.exit_code == 0, result.output
    assert "rent twice" in result.output
    assert "note" in result.output

    as_json = CliRunner().invoke(
        main,
        ["--db", database.path, "--actor", ACTOR, "--json", "invoice", "show", record.number],
    )
    payload = json.loads(as_json.stdout)
    assert payload["doubled_rent_lines"]
    assert "rent twice" in payload["warning"]


def test_an_ordinary_invoice_has_no_marker_column(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    record = InvoiceService(database, audit).generate_for_lease(
        lease_code=active_lease.code, day=date(2026, 1, 15), actor=ACTOR, occurred_at=STAMP
    )
    result = CliRunner().invoke(
        main, ["--db", database.path, "--actor", ACTOR, "invoice", "show", record.number]
    )
    assert result.exit_code == 0, result.output
    assert "note" not in result.output
    assert "warning" not in result.output


def test_only_the_charge_lines_are_marked(
    database: Database, audit: AuditTrail, charge_codes: dict[int, ChargeCode]
) -> Any:
    def line(identifier: int, source: str, code_id: int, description: str) -> InvoiceLine:
        return InvoiceLine(
            id=identifier,
            invoice_id=1,
            charge_code_id=code_id,
            description=description,
            period_start=date(2026, 1, 1),
            period_end=date(2026, 1, 31),
            amount_cents=1000,
            taxable=False,
            source=source,
        )

    rent_id = next(code.id for code in charge_codes.values() if code.code == "RENT")
    cam_id = next(code.id for code in charge_codes.values() if code.code == "CAM")
    lines = [
        line(1, "rent", rent_id, "Base rent"),
        line(2, "recurring", rent_id, "Rent charge"),
        line(3, "recurring", cam_id, "Common area maintenance"),
    ]
    marked = doubled_rent_lines(lines, charge_codes)
    assert [item.description for item in marked] == ["Rent charge"]


def test_a_lease_billed_only_by_charges_is_not_marked(
    charge_codes: dict[int, ChargeCode],
) -> None:
    rent_id = next(code.id for code in charge_codes.values() if code.code == "RENT")
    lines = [
        InvoiceLine(
            id=1,
            invoice_id=1,
            charge_code_id=rent_id,
            description="Rent charge",
            period_start=date(2026, 1, 1),
            period_end=date(2026, 1, 31),
            amount_cents=1000,
            taxable=False,
            source="recurring",
        )
    ]
    assert doubled_rent_lines(lines, charge_codes) == []
