"""Payments: money received, applied to the invoices it settles."""

from __future__ import annotations

from datetime import datetime

import click

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.answer import answer_table
from leasewright.cli.billing_cmd import DAY_OPTION
from leasewright.cli.options import (
    AMOUNT_CENTS_OPTION,
    LEASE_REQUIRED_OPTION,
    LIMIT_OPTION,
    REASON_OPTION,
    csv_option,
)
from leasewright.cli.render import choose, key_values, money_column, section, table
from leasewright.cli.report_cmd import write_sheet_answer
from leasewright.errors import RuleViolation
from leasewright.io.exports import payment_applications_csv, payments_csv
from leasewright.models.enums import PaymentMethod
from leasewright.store.payments import PaymentStore


@click.group()
def payment_group() -> None:
    """Record and apply payments."""


@payment_group.command("record")
@LEASE_REQUIRED_OPTION
@click.option("--received-on", required=True, type=DAY_OPTION)
@AMOUNT_CENTS_OPTION
@click.option(
    "--method",
    default=PaymentMethod.BANK_TRANSFER.value,
    show_default=True,
    type=click.Choice([member.value for member in PaymentMethod]),
)
@click.option("--reference", default=None)
@click.option("--apply/--no-apply", default=True, show_default=True)
@pass_app
def payment_record(
    app: AppContext,
    lease_code: str,
    received_on: datetime,
    amount_cents: int,
    method: str,
    reference: str | None,
    apply: bool,
) -> tuple[int, str]:
    """Record a payment, applying it to open invoices by default."""

    lease = app.lease(lease_code)
    store = PaymentStore(app.database, app.audit)
    record = store.record(
        **app.stamp_kwargs(),
        lease_id=lease.id,
        received_on=received_on.date(),
        amount_cents=amount_cents,
        method=method,
        reference=reference,
    )
    if apply:
        record = store.apply(
            record.id,
            **app.stamp_kwargs(),
            applied_on=received_on.date(),
        )
    applications = store.applications(record.id)
    text = key_values(
        [
            ("payment", str(record.id)),
            ("amount", money_column(record.amount_cents)),
            ("unapplied", money_column(record.unapplied_cents)),
            ("applications", str(len(applications))),
        ]
    )
    return EXIT_ANSWERED, choose(
        app.json_mode, {"payment": record, "applications": applications}, text
    )


@payment_group.command("refund")
@click.argument("payment_id", type=int)
@click.option("--amount-cents", required=True, type=int)
@REASON_OPTION
@pass_app
def payment_refund(
    app: AppContext, payment_id: int, amount_cents: int, reason: str
) -> tuple[int, str]:
    """Send part of an unapplied payment back to the tenant."""
    record = PaymentStore(app.database, app.audit).refund(
        payment_id,
        amount_cents=amount_cents,
        reason=reason,
        actor=app.require_actor(),
        occurred_at=app.stamp(),
    )
    text = key_values(
        [
            ("payment", str(record.id)),
            ("received", money_column(record.amount_cents)),
            ("refunded", money_column(amount_cents)),
            ("still unapplied", money_column(record.unapplied_cents)),
            ("reason", reason),
        ]
    )
    return EXIT_ANSWERED, choose(
        app.json_mode,
        {
            "payment_id": record.id,
            "refunded_cents": amount_cents,
            "unapplied_cents": record.unapplied_cents,
            "reason": reason,
        },
        text,
    )


@payment_group.command("reverse")
@click.argument("payment_id", type=int)
@click.option("--reason", required=True, help="Why the money came back.")
@pass_app
def payment_reverse(app: AppContext, payment_id: int, reason: str) -> tuple[int, str]:
    """Take a payment back: a bounced cheque or a returned transfer.

    The invoices it paid go back to what their remaining payments say they are, so
    a tenant who no longer holds a receipt shows as owing again.
    """
    store = PaymentStore(app.database, app.audit)
    record = store.reverse(
        payment_id, actor=app.require_actor(), occurred_at=app.stamp(), reason=reason
    )
    text = key_values(
        [
            ("payment", str(record.id)),
            ("amount", money_column(record.amount_cents)),
            ("reversed on", record.reversed_on or "-"),
            ("reason", record.reversal_reason or "-"),
        ]
    )
    return EXIT_ANSWERED, choose(app.json_mode, record, text)


@payment_group.command("apply")
@click.argument("payment_id", type=int)
@click.option("--applied-on", default=None, type=DAY_OPTION)
@pass_app
def payment_apply(app: AppContext, payment_id: int, applied_on: datetime | None) -> tuple[int, str]:
    """Apply a payment's remainder to open invoices, oldest first."""

    target = app.today if applied_on is None else applied_on.date()
    if target > app.today:
        raise RuleViolation(f"a payment application dated {target} is in the future")
    store = PaymentStore(app.database, app.audit)
    record = store.apply(
        payment_id, actor=app.require_actor(), occurred_at=app.stamp(), applied_on=target
    )
    applications = store.applications(record.id)
    body = table(
        ["invoice", "amount"],
        [[str(item.invoice_id), money_column(item.amount_cents)] for item in applications],
    )
    answer = section(body, f"unapplied  {money_column(record.unapplied_cents)}")
    return EXIT_ANSWERED, choose(
        app.json_mode, {"payment": record, "applications": applications}, answer
    )


@payment_group.command("applications")
@click.argument("payment_id", type=int)
@csv_option("Write the same applications to a spreadsheet instead of printing them.")
@pass_app
def payment_applications(app: AppContext, payment_id: int, csv_path: str | None) -> tuple[int, str]:
    """List where a payment was applied, so a wrong match can be named by its id."""
    store = PaymentStore(app.database, app.audit)
    record = store.get(payment_id)
    applications = store.applications(payment_id)
    if csv_path is not None:
        return write_sheet_answer(
            app, csv_path, payment_applications_csv(applications), unit="applications"
        )
    body = table(
        ["id", "invoice", "amount", "applied on"],
        [
            [
                str(item.id),
                str(item.invoice_id),
                money_column(item.amount_cents),
                item.applied_on.isoformat(),
            ]
            for item in applications
        ],
    )
    answer = section(body, f"unapplied  {money_column(record.unapplied_cents)}")
    return EXIT_ANSWERED, choose(
        app.json_mode,
        {"payment": record, "applications": applications},
        answer or "this payment is not applied to anything",
    )


@payment_group.command("unapply")
@click.argument("application_id", type=int)
@click.option("--reason", required=True, help="Why the match was wrong, in the audit's words.")
@pass_app
def payment_unapply(app: AppContext, application_id: int, reason: str) -> tuple[int, str]:
    """Take one application back, because it was put against the wrong invoice."""
    store = PaymentStore(app.database, app.audit)
    record = store.unapply(
        application_id, actor=app.require_actor(), occurred_at=app.stamp(), reason=reason
    )
    text = key_values(
        [
            ("payment", str(record.id)),
            ("unapplied", money_column(record.unapplied_cents)),
            ("reason", reason),
        ]
    )
    return EXIT_ANSWERED, choose(app.json_mode, record, text)


@payment_group.command("list")
@click.option("--lease", "lease_code", default=None)
@click.option("--method", "method_filter", default=None, help="Only payments by this method.")
@LIMIT_OPTION
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def payment_list(
    app: AppContext,
    lease_code: str | None,
    method_filter: str | None,
    limit: int,
    csv_path: str | None,
) -> tuple[int, str]:
    """List recorded payments."""

    lease_id = None
    if lease_code is not None:
        lease_id = app.lease(lease_code).id
    rows = app.database.query(
        "SELECT p.*, l.code AS lease_code, "
        "COALESCE((SELECT sum(r.amount_cents) FROM payment_refunds r "
        "          WHERE r.payment_id = p.id), 0) AS refunded_cents "
        "FROM payments p JOIN leases l ON l.id = p.lease_id "
        "WHERE (? IS NULL OR p.lease_id = ?) AND (? IS NULL OR p.method = ?) "
        "ORDER BY p.received_on DESC, p.id DESC LIMIT ?",
        (lease_id, lease_id, method_filter, method_filter, limit),
    )
    if csv_path is not None:
        return write_sheet_answer(
            app, csv_path, payments_csv([dict(row) for row in rows]), unit="payments"
        )
    return answer_table(
        app,
        ["id", "lease", "received", "amount", "unapplied", "refunded", "method"],
        [
            [
                str(row["id"]),
                row["lease_code"],
                row["received_on"],
                money_column(row["amount_cents"]),
                money_column(row["unapplied_cents"]),
                money_column(row["refunded_cents"]),
                row["method"],
            ]
            for row in rows
        ],
        payload=[dict(row) for row in rows],
        empty="no payments",
    )


GROUPS = (payment_group,)
