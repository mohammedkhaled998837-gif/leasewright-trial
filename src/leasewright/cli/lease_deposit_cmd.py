"""The security deposit: what is held, what is deducted and what goes back."""

from __future__ import annotations

from datetime import datetime

import click

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.lease_cmd import lease_group
from leasewright.cli.options import AMOUNT_CENTS_OPTION, REASON_OPTION
from leasewright.cli.render import choose, key_values, money_column
from leasewright.domain.deposits import DEDUCTION, HELD, REFUND, Ledger
from leasewright.store.deposits import DepositStore

# The deposit group attaches itself to the lease group when this module is
# imported, so registration is the import itself.
GROUPS: tuple[click.Group, ...] = ()


def deposit_result(
    app: AppContext, lease_code: str, book: Ledger, json_mode: bool
) -> tuple[int, str]:
    """The reply every deposit command gives: the balance, plus the ledger in JSON."""
    text = key_values([("lease", lease_code), ("balance", money_column(book.balance_cents))])
    return EXIT_ANSWERED, choose(json_mode, book, text)


@lease_group.group("deposit")
def deposit_group() -> None:
    """Track the security deposit held against a lease."""


def _record(
    app: AppContext,
    lease_code: str,
    *,
    kind: str,
    amount_cents: int,
    occurred_on: datetime,
    reason: str | None = None,
) -> tuple[int, str]:
    """Write one deposit movement and print the ledger it leaves behind."""
    lease = app.lease(lease_code)
    book = DepositStore(app.database, app.audit).record(
        **app.stamp_kwargs(),
        lease_id=lease.id,
        kind=kind,
        amount_cents=amount_cents,
        occurred_on=occurred_on.date(),
        reason=reason,
    )
    return deposit_result(app, lease_code, book, app.json_mode)


@deposit_group.command("hold")
@click.argument("lease_code")
@AMOUNT_CENTS_OPTION
@click.option("--on", "occurred_on", required=True, type=click.DateTime(formats=["%Y-%m-%d"]))
@pass_app
def deposit_hold(
    app: AppContext, lease_code: str, amount_cents: int, occurred_on: datetime
) -> tuple[int, str]:
    """Record a deposit received."""

    return _record(app, lease_code, kind=HELD, amount_cents=amount_cents, occurred_on=occurred_on)


@deposit_group.command("deduct")
@click.argument("lease_code")
@AMOUNT_CENTS_OPTION
@click.option("--on", "occurred_on", required=True, type=click.DateTime(formats=["%Y-%m-%d"]))
@REASON_OPTION
@pass_app
def deposit_deduct(
    app: AppContext, lease_code: str, amount_cents: int, occurred_on: datetime, reason: str
) -> tuple[int, str]:
    """Deduct part of the deposit, with the reason on the record."""

    return _record(
        app,
        lease_code,
        kind=DEDUCTION,
        amount_cents=amount_cents,
        occurred_on=occurred_on,
        reason=reason,
    )


@deposit_group.command("refund")
@click.argument("lease_code")
@AMOUNT_CENTS_OPTION
@click.option("--on", "occurred_on", required=True, type=click.DateTime(formats=["%Y-%m-%d"]))
@pass_app
def deposit_refund(
    app: AppContext, lease_code: str, amount_cents: int, occurred_on: datetime
) -> tuple[int, str]:
    """Refund part or all of the deposit after the lease ends."""

    return _record(app, lease_code, kind=REFUND, amount_cents=amount_cents, occurred_on=occurred_on)


@deposit_group.command("show")
@click.argument("lease_code")
@pass_app
def deposit_show(app: AppContext, lease_code: str) -> tuple[int, str]:
    """Show the deposit ledger for a lease."""

    lease = app.lease(lease_code)
    book = DepositStore(app.database, app.audit).ledger(lease.id)
    text = key_values(
        [
            ("lease", lease_code),
            ("held", money_column(book.held_cents)),
            ("deducted", money_column(book.deducted_cents)),
            ("refunded", money_column(book.refunded_cents)),
            ("balance", money_column(book.balance_cents)),
        ]
    )
    return EXIT_ANSWERED, choose(app.json_mode, book, text)


GROUPS = ()
