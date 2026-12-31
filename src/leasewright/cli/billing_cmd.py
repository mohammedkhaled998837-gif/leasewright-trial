"""Commands for invoices and payments."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime
from typing import Any

import click

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import LEASE_REQUIRED_OPTION, LIMIT_OPTION, csv_option
from leasewright.cli.render import choose, key_values, money_column, section, table
from leasewright.cli.report_cmd import write_sheet_answer
from leasewright.domain.billing import doubled_rent_lines
from leasewright.io.exports import invoice_preview_csv, invoices_csv
from leasewright.models.enums import InvoiceStatus
from leasewright.models.money_docs import Invoice, InvoiceLine
from leasewright.service.invoicing import InvoiceService
from leasewright.store.billing import InvoiceStore
from leasewright.store.charge_codes import ChargeCodeStore
from leasewright.store.portfolio import PropertyStore

DAY_OPTION = click.DateTime(formats=["%Y-%m-%d"])

BILLING_OPTIONS = (
    click.option(
        "--day", default=None, type=DAY_OPTION, help="Any day inside the period; defaults to today."
    ),
    click.option(
        "--tax-rate-bp",
        default=None,
        type=click.IntRange(0, 10_000),
        help="Sets an unset lease rate. Defaults to the lease rate, then $LEASEWRIGHT_TAX_RATE_BP.",
    ),
    click.option("--due-days", default=30, show_default=True, type=click.IntRange(0, 365)),
)


def billing_options(command: Any) -> Any:
    """The day, tax rate and due-days options both generate commands take."""
    for option in reversed(BILLING_OPTIONS):
        command = option(command)
    return command


def _invoice_service(app: AppContext) -> InvoiceService:
    return InvoiceService(app.database, app.audit, default_tax_rate_bp=app.config.tax_rate_bp)


def generation_call(
    app: AppContext, day: datetime | None, tax_rate_bp: int | None, due_days: int
) -> dict[str, Any]:
    """The arguments both generate commands pass to the service, built once.

    Keep an omitted rate distinct from zero so each lease gets its own default.
    """
    return {
        "day": app.today if day is None else day.date(),
        "actor": app.require_actor(),
        "occurred_at": app.stamp(),
        "tax_rate_bp": tax_rate_bp,
        "due_days": due_days,
    }


def render_invoice(record: Invoice) -> str:
    return key_values(
        [
            ("number", record.number),
            *([("replaces", record.replaces)] if record.replaces else []),
            *(
                [("voided", record.voided_on or "day not recorded")]
                if record.status.value == "void"
                else []
            ),
            ("lease", str(record.lease_id)),
            ("period", f"{record.period_start} to {record.period_end}"),
            ("status", record.status.value),
            ("issued", record.issue_date.isoformat()),
            ("due", record.due_date.isoformat()),
            ("subtotal", money_column(record.subtotal_cents)),
            ("tax", money_column(record.tax_cents)),
            ("total", money_column(record.total_cents)),
        ]
    )


@click.group()
def invoice_group() -> None:
    """Bill leases."""


@invoice_group.command("generate")
@LEASE_REQUIRED_OPTION
@billing_options
@pass_app
def invoice_generate(
    app: AppContext,
    lease_code: str,
    day: datetime | None,
    tax_rate_bp: int | None,
    due_days: int,
) -> tuple[int, str]:
    """Generate the invoice for one lease's month."""

    record = _invoice_service(app).generate_for_lease(
        lease_code=lease_code, **generation_call(app, day, tax_rate_bp, due_days)
    )
    lines = InvoiceStore(app.database, app.audit).lines(record.id)
    text = (
        render_invoice(record)
        + "\n\n"
        + table(
            ["description", "period", "amount"],
            [
                [
                    line.description,
                    f"{line.period_start} to {line.period_end}",
                    money_column(line.amount_cents),
                ]
                for line in lines
            ],
        )
    )
    return EXIT_ANSWERED, choose(app.json_mode, {"invoice": record, "lines": lines}, text)


@invoice_group.command("generate-all")
@click.option(
    "--day", default=None, type=DAY_OPTION, help="Any day inside the period; defaults to today."
)
@click.option(
    "--tax-rate-bp",
    default=None,
    type=click.IntRange(0, 10_000),
    help="Defaults to each lease's tax rate, then $LEASEWRIGHT_TAX_RATE_BP, then zero.",
)
@click.option("--due-days", default=30, show_default=True, type=click.IntRange(0, 365))
@click.option(
    "--property",
    "property_code",
    default=None,
    help="Bill one property, leaving the rest of the portfolio alone.",
)
@pass_app
def invoice_generate_all(
    app: AppContext,
    day: datetime | None,
    tax_rate_bp: int | None,
    due_days: int,
    property_code: str | None,
) -> tuple[int, str]:
    """Generate running and final invoices, reporting what was refused."""

    service = _invoice_service(app)
    if property_code is not None:
        # A mistyped property code must not read as a quiet month: the run bills nothing and
        # the operator would file that as "already billed".
        PropertyStore(app.database, app.audit).by_code(property_code)
    result = service.generate_portfolio(
        **generation_call(app, day, tax_rate_bp, due_days), property_code=property_code
    )
    text = table(
        ["number", "lease", "total"],
        [
            [invoice.number, str(invoice.lease_id), money_column(invoice.total_cents)]
            for invoice in result.invoices
        ],
    )
    if result.failures:
        text += "\n\nrefused:\n" + table(
            ["lease", "code", "message"],
            [[item["lease_code"], item["code"], item["message"]] for item in result.failures],
        )
    output = choose(
        app.json_mode,
        {"invoices": result.invoices, "failures": result.failures},
        text or "nothing to bill",
    )
    # The refused leases are the operator's next job, so the run prints what it did
    # before it fails: raising first left a text-mode user with an error and no list.
    if result.failures:
        click.echo(output)
    service.raise_for_failures(result)
    return EXIT_ANSWERED, output


@invoice_group.command("issue")
@click.argument("number")
@pass_app
def invoice_issue(app: AppContext, number: str) -> tuple[int, str]:
    """Move a draft invoice to issued."""

    store = InvoiceStore(app.database, app.audit)
    draft = store.by_number(number)
    record = store.issue(draft.id, actor=app.require_actor(), occurred_at=app.stamp())
    return EXIT_ANSWERED, choose(app.json_mode, record, render_invoice(record))


@invoice_group.command("issue-all")
@click.option(
    "--property",
    "property_code",
    default=None,
    help="Issue one property's drafts, leaving the rest alone.",
)
@pass_app
def invoice_issue_all(app: AppContext, property_code: str | None) -> tuple[int, str]:
    """Issue every draft invoice, reporting the ones that refused."""
    service = InvoiceService(app.database, app.audit)
    result = service.issue_portfolio(
        actor=app.require_actor(), occurred_at=app.stamp(), property_code=property_code
    )
    text = table(
        ["number", "lease", "total"],
        [
            [invoice.number, str(invoice.lease_id), money_column(invoice.total_cents)]
            for invoice in result.invoices
        ],
    )
    if result.failures:
        text += "\n\nrefused:\n" + table(
            ["invoice", "code", "message"],
            [[item["invoice"], item["code"], item["message"]] for item in result.failures],
        )
    output = choose(
        app.json_mode,
        {"invoices": result.invoices, "failures": result.failures},
        text or "no draft invoice is waiting",
    )
    if result.failures:
        click.echo(output)
    service.raise_for_failures(result)
    return EXIT_ANSWERED, output


@invoice_group.command("void")
@click.argument("number")
@pass_app
def invoice_void(app: AppContext, number: str) -> tuple[int, str]:
    """Void an invoice that carries no payments."""

    store = InvoiceStore(app.database, app.audit)
    record = store.by_number(number)
    voided = store.set_status(
        record.id, InvoiceStatus.VOID, actor=app.require_actor(), occurred_at=app.stamp()
    )
    return EXIT_ANSWERED, choose(app.json_mode, voided, render_invoice(voided))


@invoice_group.command("list")
@click.option("--lease", "lease_code", default=None)
@click.option("--status", "status_filter", default=None)
@click.option("--from", "period_from", default=None, type=DAY_OPTION, help="First period start.")
@click.option("--to", "period_to", default=None, type=DAY_OPTION, help="Last period start.")
@click.option("--property", "property_code", default=None, help="Only invoices in this property.")
@LIMIT_OPTION
@click.option("--offset", default=0, show_default=True, type=click.IntRange(min=0))
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def invoice_list(
    app: AppContext,
    lease_code: str | None,
    status_filter: str | None,
    period_from: datetime | None,
    period_to: datetime | None,
    property_code: str | None,
    limit: int,
    offset: int,
    csv_path: str | None,
) -> tuple[int, str]:
    """List invoices with what is still outstanding, newest period first."""

    store = InvoiceStore(app.database, app.audit)
    lease_id = None
    if lease_code is not None:
        lease_id = app.lease(lease_code).id
    status = InvoiceStatus.parse(status_filter, field="status") if status_filter else None
    records = store.all(
        lease_id=lease_id,
        status=status,
        period_from=None if period_from is None else period_from.date(),
        period_to=None if period_to is None else period_to.date(),
        property_code=property_code,
        limit=limit,
        offset=offset,
    )
    outstanding = {record.id: store.outstanding(record.id) for record in records}
    if csv_path is not None:
        sheet_rows = [
            {
                "number": record.number,
                "period_start": record.period_start.isoformat(),
                "status": record.status.value,
                "total_cents": record.total_cents,
                "outstanding_cents": outstanding[record.id],
            }
            for record in records
        ]
        return write_sheet_answer(app, csv_path, invoices_csv(sheet_rows), unit="invoices")
    text = table(
        ["number", "period", "status", "total", "outstanding"],
        [
            [
                record.number,
                record.period_start.isoformat(),
                record.status.value,
                money_column(record.total_cents),
                money_column(outstanding[record.id]),
            ]
            for record in records
        ],
    )
    return EXIT_ANSWERED, choose(
        app.json_mode,
        [{"invoice": record, "outstanding_cents": outstanding[record.id]} for record in records],
        text or "no invoices",
    )


@invoice_group.command("show")
@click.argument("number")
@pass_app
def invoice_show(app: AppContext, number: str) -> tuple[int, str]:
    """Show one invoice with its lines and what is owed."""

    store = InvoiceStore(app.database, app.audit)
    record = store.by_number(number)
    lines = store.lines(record.id)
    adjustments = store.adjustments(record.id)
    write_offs = store.write_offs(record.id)
    outstanding = store.outstanding(record.id)
    codes = {code.id: code for code in ChargeCodeStore(app.database, app.audit).all()}
    doubled = doubled_rent_lines(lines, codes)
    doubled_ids = {line.id for line in doubled}
    # A reviewer has to see the doubled rent here, not only the person who added
    # the charge: the marker column appears only when there is something to mark.
    headers = ["description", "amount"] + (["note"] if doubled else [])
    line_rows = [
        [line.description, money_column(line.amount_cents)]
        + (["rent twice"] if line.id in doubled_ids else [""] if doubled else [])
        for line in lines
    ]
    warning = _doubled_warning(doubled)
    parts = [
        render_invoice(record),
        table(headers, line_rows),
        *([warning] if warning else []),
        _adjustment_table(adjustments),
        *_write_off_parts(write_offs),
        f"outstanding  {money_column(outstanding)}",
    ]
    answer = section(*parts)
    return EXIT_ANSWERED, choose(
        app.json_mode,
        {
            "invoice": record,
            "lines": lines,
            "adjustments": adjustments,
            "write_offs": write_offs,
            "outstanding_cents": outstanding,
            "doubled_rent_lines": [line.id for line in doubled],
            "warning": warning,
        },
        answer,
    )


def _doubled_warning(doubled: list[InvoiceLine]) -> str | None:
    """The sentence a reviewer reads when the invoice bills rent twice, or nothing."""
    if not doubled:
        return None
    return (
        "warning: this invoice bills rent twice, on the base rent and on "
        + ", ".join(sorted({line.description for line in doubled}))
        + "; keep both only if the lease says so"
    )


def _adjustment_table(adjustments: list[dict[str, Any]]) -> str:
    """Credits and fees shown apart from the lines: the invoice still says what it billed."""
    return table(
        ["adjustment", "reason", "amount"],
        [
            [str(item["id"]), item["reason"], money_column(item["amount_cents"])]
            for item in adjustments
        ],
    )


def _write_off_parts(write_offs: list[dict[str, Any]]) -> list[str]:
    """The write-off table, or nothing at all when the invoice was never written off."""
    if not write_offs:
        return []
    return [
        table(
            ["write-off", "reason", "amount", "on", "reversed"],
            [
                [
                    str(item["id"]),
                    item["reason"],
                    money_column(item["amount_cents"]),
                    item["occurred_at"][:10],
                    (item["reversal_reason"] or item["reversed_on"][:10])
                    if item["reversed_on"]
                    else "",
                ]
                for item in write_offs
            ],
        )
    ]


GROUPS = (invoice_group,)


@invoice_group.command("preview")
@click.option(
    "--day", default=None, type=DAY_OPTION, help="Any day inside the period; defaults to today."
)
@click.option(
    "--tax-rate-bp",
    default=None,
    type=click.IntRange(0, 10_000),
    help="Defaults to each lease's tax rate, then $LEASEWRIGHT_TAX_RATE_BP, then zero.",
)
@click.option("--due-days", default=30, show_default=True, type=click.IntRange(0, 365))
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def invoice_preview(
    app: AppContext,
    day: datetime | None,
    tax_rate_bp: int | None,
    due_days: int,
    csv_path: str | None,
) -> tuple[int, str]:
    """Show what a billing run would issue, without issuing anything.

    The draft is built by the same code the run uses, so the preview cannot disagree with it;
    it writes nothing, which makes it the safe way to look before a month is billed.
    """
    call = generation_call(app, day, tax_rate_bp, due_days)
    rows = _invoice_service(app).preview_portfolio(
        day=call["day"], tax_rate_bp=call["tax_rate_bp"], due_days=call["due_days"]
    )
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, invoice_preview_csv(rows), unit="leases")
    text = table(
        ["lease", "period", "lines", "total", "state"],
        [
            [
                row.lease_code,
                f"{row.period_start} to {row.period_end}",
                str(row.lines),
                money_column(row.total_cents),
                "refused"
                if row.refusal is not None
                else (
                    f"already billed {row.existing_number}"
                    if row.existing_number
                    else "would issue"
                ),
            ]
            for row in rows
        ],
    )
    issuing = [row for row in rows if row.would_issue]
    total = sum(row.total_cents for row in issuing)
    answer = section(
        text,
        f"would issue {len(issuing)} invoice(s) for {money_column(total)}",
    )
    payload = [{**asdict(row), "would_issue": row.would_issue} for row in rows]
    return EXIT_ANSWERED, choose(
        app.json_mode, {"rows": payload, "would_issue": len(issuing), "total_cents": total}, answer
    )
