"""Invoice adjustments: credits, write-offs and late fees.

Issuing, generating, listing and showing an invoice live in :mod:`billing_cmd`; this module is
what happens to a bill after it exists, and it is separate because the billing module had grown
past five hundred lines by collecting every one of those commands.
"""

from __future__ import annotations

import click

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.billing_cmd import invoice_group, render_invoice
from leasewright.cli.options import REASON_OPTION
from leasewright.cli.render import choose, key_values, money_column, table
from leasewright.domain.late_fees import LateFeePolicy
from leasewright.errors import UnusableInput
from leasewright.service.bill_correction import BillCorrectionService
from leasewright.service.write_off import WriteOffService
from leasewright.store.billing import InvoiceStore


@invoice_group.command("write-off")
@click.argument("number")
@click.option("--amount-cents", required=True, type=int, help="How much of the debt is lost.")
@REASON_OPTION
@pass_app
def invoice_write_off(
    app: AppContext, number: str, amount_cents: int, reason: str
) -> tuple[int, str]:
    """Give up on part of a debt, keeping the bill that was raised."""
    invoice = WriteOffService(app.database, app.audit).write_off(
        number=number,
        amount_cents=amount_cents,
        reason=reason,
        actor=app.require_actor(),
        occurred_at=app.stamp(),
    )
    outstanding = InvoiceStore(app.database, app.audit).outstanding(invoice.id)
    text = key_values(
        [
            ("invoice", invoice.number),
            ("billed", money_column(invoice.total_cents)),
            ("written off", money_column(amount_cents)),
            ("still owed", money_column(outstanding)),
            ("reason", reason),
        ]
    )
    return EXIT_ANSWERED, choose(
        app.json_mode,
        {
            "invoice": invoice.number,
            "written_off_cents": amount_cents,
            "outstanding_cents": outstanding,
            "reason": reason,
        },
        text,
    )


@invoice_group.command("write-off-reverse")
@click.argument("number")
@REASON_OPTION
@pass_app
def invoice_write_off_reverse(app: AppContext, number: str, reason: str) -> tuple[int, str]:
    """Put a written-off debt back on the books, with the reason it came back."""
    invoice = WriteOffService(app.database, app.audit).reverse(
        number=number,
        reason=reason,
        actor=app.require_actor(),
        occurred_at=app.stamp(),
    )
    outstanding = InvoiceStore(app.database, app.audit).outstanding(invoice.id)
    text = key_values(
        [
            ("invoice", invoice.number),
            ("billed", money_column(invoice.total_cents)),
            ("owed again", money_column(outstanding)),
            ("reason", reason),
        ]
    )
    return EXIT_ANSWERED, choose(
        app.json_mode,
        {"invoice": invoice.number, "outstanding_cents": outstanding, "reason": reason},
        text,
    )


@invoice_group.command("adjust")
@click.argument("number")
@click.option("--amount-cents", required=True, type=int, help="Negative for a credit.")
@click.option(
    "--taxable/--exempt",
    default=None,
    help="For an added amount: --taxable adds the bill's own tax on top of it, --exempt adds none.",
)
@REASON_OPTION
@pass_app
def invoice_adjust(
    app: AppContext, number: str, amount_cents: int, taxable: bool | None, reason: str
) -> tuple[int, str]:
    """Bill more on an invoice, or credit part of it, with the reason.

    An added amount is before tax. A negative one includes its tax, like a credit note.
    """
    store = InvoiceStore(app.database, app.audit)
    record = store.by_number(number)
    if amount_cents > 0:
        adjusted = BillCorrectionService(app.database, app.audit).add(
            number,
            amount_cents=amount_cents,
            taxable=taxable,
            reason=reason,
            **app.stamp_kwargs(),
        )
    elif taxable is None:
        adjusted = store.adjust(
            record.id, amount_cents=amount_cents, reason=reason, **app.stamp_kwargs()
        )
    else:
        raise UnusableInput(
            "--taxable and --exempt are for an added amount; a credit takes its tax from the bill",
            field="taxable",
        )
    adjustments = store.adjustments(record.id)
    moved = adjustments[-1]
    text = "\n\n".join(
        [
            render_invoice(adjusted),
            key_values(
                [
                    ("before tax", money_column(moved["amount_cents"] - moved["tax_cents"])),
                    ("tax", money_column(moved["tax_cents"])),
                    ("this change", money_column(moved["amount_cents"])),
                    ("adjustments", str(len(adjustments))),
                ]
            ),
        ]
    )
    return EXIT_ANSWERED, choose(
        app.json_mode, {"invoice": adjusted, "adjustments": adjustments}, text
    )


@invoice_group.command("credit-note")
@click.argument("number")
@click.option(
    "--amount-cents",
    required=True,
    type=click.IntRange(min=1),
    help="How much to credit, in whole cents. Stored as a negative adjustment.",
)
@REASON_OPTION
@pass_app
def invoice_credit_note(
    app: AppContext, number: str, amount_cents: int, reason: str
) -> tuple[int, str]:
    """Credit a tenant against an invoice, with the reason on the record.

    A credit note is an adjustment that reduces the bill, so it goes through the
    same check as any other adjustment: it cannot take the invoice below zero or
    below what the tenant has already paid.
    """
    store = InvoiceStore(app.database, app.audit)
    record = store.by_number(number)
    credited = store.adjust(
        record.id,
        amount_cents=-amount_cents,
        source="credit_note",
        reason=reason,
        **app.stamp_kwargs(),
    )
    outstanding = store.outstanding(record.id)
    text = key_values(
        [
            ("invoice", credited.number),
            ("credited", money_column(amount_cents)),
            ("reason", reason.strip()),
            ("total", money_column(credited.total_cents)),
            ("outstanding", money_column(outstanding)),
        ]
    )
    return EXIT_ANSWERED, choose(
        app.json_mode,
        {
            "invoice": credited,
            "credited_cents": amount_cents,
            "outstanding_cents": outstanding,
        },
        text,
    )


@invoice_group.command("late-fees")
@click.option("--grace-days", default=None, type=click.IntRange(min=0))
@click.option("--percent-bp", default=None, type=click.IntRange(0, 10_000))
@click.option("--flat-cents", default=None, type=click.IntRange(min=0))
@click.option("--cap-cents", default=None, type=int)
@click.option("--apply/--no-apply", default=False, show_default=True)
@pass_app
def invoice_late_fees(
    app: AppContext,
    grace_days: int | None,
    percent_bp: int | None,
    flat_cents: int | None,
    cap_cents: int | None,
    apply: bool,
) -> tuple[int, str]:
    """Assess late fees on overdue invoices, applying them when asked.

    Every flag defaults to the configured policy, so a manager sets the policy once
    in the environment and passes a flag only to try a different one.
    """
    config = app.config
    policy = LateFeePolicy(
        grace_days=config.late_fee_grace_days if grace_days is None else grace_days,
        percent_bp=config.late_fee_bp if percent_bp is None else percent_bp,
        flat_cents=config.late_fee_flat_cents if flat_cents is None else flat_cents,
        cap_cents=config.late_fee_cap_cents if cap_cents is None else cap_cents,
    )
    assessed = InvoiceStore(app.database, app.audit).assess_late_fees(
        policy=policy,
        today=app.today,
        **app.stamp_kwargs(),
        apply=apply,
    )
    text = table(
        ["invoice", "fee"],
        [[invoice.number, money_column(fee)] for invoice, fee in assessed],
    )
    return EXIT_ANSWERED, choose(
        app.json_mode,
        [{"number": invoice.number, "fee_cents": fee} for invoice, fee in assessed],
        text or "no late fees due",
    )
