"""The lease abstract: one document that states a lease's terms without the file.

A property manager asks for the abstract when a lease is sold, refinanced or handed to a new
accountant, and what they want is the terms on one page: who holds it, for how long, what the
rent does and when, what else is charged, what is held as a deposit and who stands behind it.
Every fact here is read from the same stores the commands write, so the abstract cannot drift
from the lease it describes.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import click

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.lease_cmd import lease_group
from leasewright.cli.render import choose, money_column
from leasewright.domain.escalations import build_schedule
from leasewright.models.lease import Lease
from leasewright.store.base import require_row
from leasewright.store.charge_codes import ChargeCodeStore
from leasewright.store.cpi import CpiStore
from leasewright.store.deposits import DepositStore
from leasewright.store.guarantees import GuarantorStore
from leasewright.store.lease_terms import EscalationStore, LeaseChargeStore
from leasewright.store.leases import LeaseStore
from leasewright.store.options import OptionStore

TENANT_SQL = (
    "SELECT pt.legal_name, pt.contact_name, pt.email, pt.phone, "
    "p.code AS property_code, p.name AS property_name, u.code AS unit_code, "
    "u.area_milli_sqm "
    "FROM leases l JOIN parties pt ON pt.id = l.party_id "
    "JOIN units u ON u.id = l.unit_id JOIN properties p ON p.id = u.property_id "
    "WHERE l.id = ?"
)


def _line(label: str, value: str) -> str:
    return f"| {label} | {value} |"


def _table(heading: list[str], rows: list[list[str]]) -> str:
    head = "| " + " | ".join(heading) + " |"
    rule = "| " + " | ".join("---" for _ in heading) + " |"
    body = "\n".join("| " + " | ".join(row) + " |" for row in rows)
    return "\n".join([head, rule, body]) if rows else "\n".join([head, rule])


def abstract_document(app: AppContext, lease: Lease, *, as_of: date) -> str:
    """The abstract as markdown: terms, rent schedule, charges, options, deposit and guarantors."""
    facts = require_row(app.database.query_one(TENANT_SQL, (lease.id,)), "lease", lease.code)
    escalations = EscalationStore(app.database, app.audit).all(lease.id)
    schedule = build_schedule(
        lease_code=lease.code,
        start_date=lease.start_date,
        base_rent_cents=lease.base_rent_cents,
        escalations=escalations,
        term_end=lease.end_date,
        cpi_readings=CpiStore(app.database, app.audit).readings(),
    )
    codes = {code.id: code.code for code in ChargeCodeStore(app.database, app.audit).all()}
    charges = LeaseChargeStore(app.database, app.audit).all(lease.id)
    options = OptionStore(app.database, app.audit).for_lease(lease.id)
    guarantors = GuarantorStore(app.database, app.audit)
    names = guarantors.names(lease.id)
    ledger = DepositStore(app.database, app.audit).ledger(lease.id)
    parts = [
        f"# Lease {lease.code}",
        "",
        f"{facts['property_name']} ({facts['property_code']}), unit {facts['unit_code']}, "
        f"{facts['area_milli_sqm'] / 1000:.3f} sqm",
        "",
        "## Terms",
        "",
        "| Term | Value |",
        "| --- | --- |",
        _line("tenant", facts["legal_name"]),
        _line("contact", facts["contact_name"] or "-"),
        _line("email", facts["email"] or "-"),
        _line("phone", facts["phone"] or "-"),
        _line("status", lease.status.value),
        _line("term", f"{lease.start_date} to {lease.end_date or 'open ended'}"),
        _line("base rent", money_column(lease.base_rent_cents)),
        _line("billing day", str(lease.billing_day)),
        _line("notice", f"{lease.notice_days} days"),
        _line("proration", lease.proration_basis.value),
        "",
        "## Rent schedule",
        "",
        _table(
            ["from", "rent"],
            [[step.start.isoformat(), money_column(step.amount_cents)] for step in schedule],
        ),
        "",
        "## Other charges",
        "",
        _table(
            ["charge", "amount", "frequency", "from", "to"],
            [
                [
                    codes.get(row.charge_code_id, str(row.charge_code_id)),
                    money_column(row.amount_cents),
                    row.frequency.value,
                    row.start_date.isoformat(),
                    "" if row.end_date is None else row.end_date.isoformat(),
                ]
                for row in charges
            ],
        ),
        "",
        "## Escalation steps",
        "",
        _table(
            ["effective", "kind", "percent", "amount"],
            [
                [
                    step.effective_date.isoformat(),
                    step.kind.value,
                    "" if step.percent_bp is None else f"{step.percent_bp / 100:.2f}",
                    "" if step.amount_cents is None else money_column(step.amount_cents),
                ]
                for step in escalations
            ],
        ),
        "",
        "## Options",
        "",
        _table(
            ["kind", "window", "decide by", "state today"],
            [
                [
                    row.kind.value,
                    f"{row.window_start} to {row.window_end}",
                    row.as_option().notice_deadline.isoformat(),
                    row.as_option().state_on(as_of).value,
                ]
                for row in options
            ],
        ),
        "",
        "## Guarantors",
        "",
        _table(
            ["guarantor", "cap", "expires"],
            [
                [
                    names.get(row.party_id, str(row.party_id)),
                    "" if row.cap_cents is None else money_column(row.cap_cents),
                    "" if row.expires_on is None else row.expires_on.isoformat(),
                ]
                for row in guarantors.all(lease.id)
            ],
        ),
        "",
        "## Deposit",
        "",
        _table(
            ["movement", "amount", "date", "reason"],
            [
                [
                    item.kind,
                    money_column(item.amount_cents),
                    item.occurred_on.isoformat(),
                    item.reason or "",
                ]
                for item in ledger.movements
            ],
        ),
        "",
        f"held {money_column(ledger.held_cents)}, "
        f"deducted {money_column(ledger.deducted_cents)}, "
        f"refunded {money_column(ledger.refunded_cents)}",
        "",
    ]
    return "\n".join(parts)


@lease_group.command("abstract")
@click.argument("code")
@click.option(
    "--out",
    "out_path",
    default=None,
    type=click.Path(dir_okay=False, writable=True),
    help="Write the abstract to this file instead of printing it.",
)
@pass_app
def lease_abstract(app: AppContext, code: str, out_path: str | None) -> tuple[int, str]:
    """State a lease's terms on one page, ready to hand over."""

    lease = LeaseStore(app.database, app.audit).by_code(code)
    document = abstract_document(app, lease, as_of=app.today)
    if out_path is not None:
        Path(out_path).write_text(document, encoding="utf-8")
        body = f"abstract written  {out_path}\nlines  {document.count(chr(10)) + 1}"
        return EXIT_ANSWERED, choose(app.json_mode, {"path": out_path, "document": document}, body)
    return EXIT_ANSWERED, choose(
        app.json_mode, {"lease": lease.code, "document": document}, document
    )
