"""Tenants: the party records a lease points at.

Properties and units stay in :mod:`portfolio_cmd`; the party commands are their own module
because the portfolio module had reached 330 lines with three groups in it.
"""

from __future__ import annotations

import click

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.answer import answer_table
from leasewright.cli.options import CODE_REQUIRED_OPTION, LIMIT_OPTION, csv_option
from leasewright.cli.portfolio_cmd import party_group, render_party
from leasewright.cli.render import choose
from leasewright.cli.report_cmd import write_sheet_answer
from leasewright.io.exports import parties_csv
from leasewright.store.portfolio import PartyStore


@party_group.command("create")
@CODE_REQUIRED_OPTION
@click.option("--legal-name", required=True)
@click.option("--contact-name", default=None)
@click.option("--email", default=None)
@click.option("--phone", default=None)
@click.option("--tax-id", default=None)
@pass_app
def party_create(
    app: AppContext,
    code: str,
    legal_name: str,
    contact_name: str | None,
    email: str | None,
    phone: str | None,
    tax_id: str | None,
) -> tuple[int, str]:
    """Create a tenant."""

    record = PartyStore(app.database, app.audit).create(
        **app.stamp_kwargs(),
        code=code,
        legal_name=legal_name,
        contact_name=contact_name,
        email=email,
        phone=phone,
        tax_id=tax_id,
    )
    return EXIT_ANSWERED, choose(app.json_mode, record, render_party(record))


@party_group.command("update")
@CODE_REQUIRED_OPTION
@click.option("--legal-name", default=None)
@click.option("--contact-name", default=None)
@click.option("--email", default=None, help="Where a statement or a dunning letter goes.")
@click.option("--phone", default=None)
@click.option("--tax-id", default=None)
@pass_app
def party_update(
    app: AppContext,
    code: str,
    legal_name: str | None,
    contact_name: str | None,
    email: str | None,
    phone: str | None,
    tax_id: str | None,
) -> tuple[int, str]:
    """Change a tenant's details, keeping the code every lease and sheet is written against."""
    changes = {
        field: value
        for field, value in (
            ("legal_name", legal_name),
            ("contact_name", contact_name),
            ("email", email),
            ("phone", phone),
            ("tax_id", tax_id),
        )
        if value is not None
    }
    if not changes:
        raise click.UsageError("a change needs at least one field to set")
    store = PartyStore(app.database, app.audit)
    record = store.update(
        store.by_code(code).id, changes, actor=app.require_actor(), occurred_at=app.stamp()
    )
    return EXIT_ANSWERED, choose(app.json_mode, record, render_party(record))


@party_group.command("list")
@LIMIT_OPTION
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def party_list(app: AppContext, limit: int, csv_path: str | None) -> tuple[int, str]:
    """List tenants."""

    records = PartyStore(app.database, app.audit).all(limit=limit)
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, parties_csv(records), unit="tenants")
    return answer_table(
        app,
        ["code", "legal name", "email"],
        [[record.code, record.legal_name, record.email or "-"] for record in records],
        payload=records,
        empty="no tenants",
    )
