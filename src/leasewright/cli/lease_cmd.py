"""Commands for leases, their escalations and their recurring charges."""

from __future__ import annotations

from datetime import date, datetime

import click

from leasewright.calendar_math import ProrationBasis
from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.answer import answer_table
from leasewright.cli.options import (
    CODE_REQUIRED_OPTION,
    LIMIT_OPTION,
    REASON_OPTION,
    csv_option,
)
from leasewright.cli.render import choose, key_values, money_column
from leasewright.cli.report_cmd import write_sheet_answer
from leasewright.domain.escalations import build_schedule, rent_on
from leasewright.domain.leases import TransitionRequest, check_transition
from leasewright.errors import RuleViolation
from leasewright.io.exports import leases_csv
from leasewright.models.enums import LeaseStatus
from leasewright.models.lease import Lease
from leasewright.store.cpi import CpiStore
from leasewright.store.lease_terms import EscalationStore
from leasewright.store.leases import LeaseStore
from leasewright.store.portfolio import PartyStore, PropertyStore
from leasewright.store.units import UnitStore


def render_lease(record: Lease) -> str:
    return key_values(
        [
            ("id", str(record.id)),
            ("code", record.code),
            ("status", record.status.value),
            ("term", f"{record.start_date} to {record.end_date or 'open ended'}"),
            ("base rent", money_column(record.base_rent_cents)),
            ("tax rate (bp)", str(record.tax_rate_bp) if record.tax_rate_bp is not None else "-"),
            ("billing day", str(record.billing_day)),
            ("proration", record.proration_basis.value),
            ("deposit", money_column(record.deposit_cents)),
            ("notice days", str(record.notice_days)),
            ("terminated on", str(record.terminated_on) if record.terminated_on else "-"),
            ("termination reason", record.termination_reason or "-"),
        ]
    )


def parse_day(value: str | None) -> date | None:
    return None if value is None else date.fromisoformat(value)


@click.group()
def lease_group() -> None:
    """Manage leases."""


@lease_group.command("create")
@CODE_REQUIRED_OPTION
@click.option("--unit", "unit_code", required=True, help="Unit code inside the property.")
@click.option(
    "--property", "property_code", required=True, help="Property code the unit belongs to."
)
@click.option("--tenant", "tenant_code", required=True, help="Tenant code.")
@click.option("--start", "start_date", required=True, type=click.DateTime(formats=["%Y-%m-%d"]))
@click.option("--end", "end_date", default=None, type=click.DateTime(formats=["%Y-%m-%d"]))
@click.option("--base-rent-cents", required=True, type=int)
@click.option(
    "--proration",
    default=ProrationBasis.ACTUAL_ACTUAL.value,
    show_default=True,
    type=click.Choice([member.value for member in ProrationBasis]),
)
@click.option("--billing-day", default=1, show_default=True, type=click.IntRange(1, 31))
@click.option("--deposit-cents", default=0, show_default=True, type=int)
@click.option("--notice-days", default=0, show_default=True, type=int)
@click.option("--tax-rate-bp", default=None, type=click.IntRange(0, 10_000))
@pass_app
def lease_create(
    app: AppContext,
    code: str,
    unit_code: str,
    property_code: str,
    tenant_code: str,
    start_date: datetime,
    end_date: datetime | None,
    base_rent_cents: int,
    proration: str,
    billing_day: int,
    deposit_cents: int,
    notice_days: int,
    tax_rate_bp: int | None,
) -> tuple[int, str]:
    """Create a lease in draft."""

    owner = PropertyStore(app.database, app.audit).by_code(property_code)
    unit = UnitStore(app.database, app.audit).by_code(owner.id, unit_code)
    tenant = PartyStore(app.database, app.audit).by_code(tenant_code)
    record = LeaseStore(app.database, app.audit).create(
        **app.stamp_kwargs(),
        code=code,
        unit_id=unit.id,
        party_id=tenant.id,
        start_date=start_date.date(),
        end_date=None if end_date is None else end_date.date(),
        base_rent_cents=base_rent_cents,
        proration_basis=proration,
        billing_day=billing_day,
        deposit_cents=deposit_cents,
        notice_days=notice_days,
        tax_rate_bp=tax_rate_bp,
    )
    return EXIT_ANSWERED, choose(app.json_mode, record, render_lease(record))


@lease_group.command("list")
@click.option("--status", "status_filter", default=None)
@click.option("--property", "property_code", default=None, help="Only leases in this property.")
@LIMIT_OPTION
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def lease_list(
    app: AppContext,
    status_filter: str | None,
    property_code: str | None,
    limit: int,
    csv_path: str | None,
) -> tuple[int, str]:
    """List leases."""

    status = LeaseStatus.parse(status_filter, field="status") if status_filter else None
    records = LeaseStore(app.database, app.audit).all(
        status=status, property_code=property_code, limit=limit
    )
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, leases_csv(records), unit="leases")
    return answer_table(
        app,
        ["code", "status", "start", "end", "rent"],
        [
            [
                record.code,
                record.status.value,
                record.start_date.isoformat(),
                record.end_date.isoformat() if record.end_date else "-",
                money_column(record.base_rent_cents),
            ]
            for record in records
        ],
        payload=records,
        empty="no leases",
    )


@lease_group.command("show")
@click.argument("code")
@pass_app
def lease_show(app: AppContext, code: str) -> tuple[int, str]:
    """Show a lease with the rent in force today."""

    lease = LeaseStore(app.database, app.audit).by_code(code)
    schedule = build_schedule(
        lease_code=lease.code,
        start_date=lease.start_date,
        base_rent_cents=lease.base_rent_cents,
        escalations=EscalationStore(app.database, app.audit).all(lease.id),
        term_end=lease.end_date,
        cpi_readings=CpiStore(app.database, app.audit).readings(),
    )
    try:
        current = rent_on(schedule, app.today)
    except RuleViolation:
        # The rent in force today is informational: a lease outside its term
        # has none, and saying so is better than refusing the whole command.
        current = None
    text = (
        render_lease(lease)
        + "\nrent today  "
        + (money_column(current) if current is not None else "outside the term")
    )
    payload = {"lease": lease, "rent_today_cents": current, "schedule": schedule}
    return EXIT_ANSWERED, choose(app.json_mode, payload, text)


@lease_group.command("update")
@click.argument("code")
@click.option("--base-rent-cents", default=None, type=int)
@click.option("--end", "end_date", default=None, type=click.DateTime(formats=["%Y-%m-%d"]))
@click.option("--billing-day", default=None, type=click.IntRange(1, 31))
@click.option("--deposit-cents", default=None, type=int)
@click.option("--notice-days", default=None, type=int)
@click.option("--tax-rate-bp", default=None, type=click.IntRange(0, 10_000))
@pass_app
def lease_update(
    app: AppContext,
    code: str,
    base_rent_cents: int | None,
    end_date: datetime | None,
    billing_day: int | None,
    deposit_cents: int | None,
    notice_days: int | None,
    tax_rate_bp: int | None,
) -> tuple[int, str]:
    """Update lease terms."""

    changes: dict[str, object] = {}
    for key, value in (
        ("base_rent_cents", base_rent_cents),
        ("billing_day", billing_day),
        ("deposit_cents", deposit_cents),
        ("notice_days", notice_days),
        ("tax_rate_bp", tax_rate_bp),
    ):
        if value is not None:
            changes[key] = value
    if end_date is not None:
        changes["end_date"] = end_date.date()
    store = LeaseStore(app.database, app.audit)
    record = store.update(
        store.by_code(code).id, changes, actor=app.require_actor(), occurred_at=app.stamp()
    )
    return EXIT_ANSWERED, choose(app.json_mode, record, render_lease(record))


def _move(app: AppContext, code: str, target: LeaseStatus) -> tuple[int, str]:
    """Ask the state machine, then record the move - the shape every transition shares."""
    store = LeaseStore(app.database, app.audit)
    lease = store.by_code(code)
    check_transition(TransitionRequest(lease, target, app.today))
    record = store.set_status(lease.id, target, actor=app.require_actor(), occurred_at=app.stamp())
    return EXIT_ANSWERED, choose(app.json_mode, record, render_lease(record))


@lease_group.command("activate")
@click.argument("code")
@pass_app
def lease_activate(app: AppContext, code: str) -> tuple[int, str]:
    """Move a draft lease to active."""

    return _move(app, code, LeaseStatus.ACTIVE)


@lease_group.command("holdover")
@click.argument("code")
@pass_app
def lease_holdover(app: AppContext, code: str) -> tuple[int, str]:
    """Move a lease that ran past its end date into holdover."""

    return _move(app, code, LeaseStatus.HOLDOVER)


@lease_group.command("terminate")
@click.argument("code")
@click.option("--on", "terminated_on", required=True, type=click.DateTime(formats=["%Y-%m-%d"]))
@REASON_OPTION
@pass_app
def lease_terminate(
    app: AppContext, code: str, terminated_on: datetime, reason: str
) -> tuple[int, str]:
    """End a lease early."""

    store = LeaseStore(app.database, app.audit)
    lease = store.by_code(code)
    record = store.terminate(
        lease.id,
        terminated_on=terminated_on.date(),
        reason=reason,
        **app.stamp_kwargs(),
    )
    return EXIT_ANSWERED, choose(app.json_mode, record, render_lease(record))


@lease_group.command("expire-sweep")
@pass_app
def lease_expire_sweep(app: AppContext) -> tuple[int, str]:
    """Mark every lease whose term has run out as expired."""

    expired = LeaseStore(app.database, app.audit).expire_due(
        today=app.today, actor=app.require_actor(), occurred_at=app.stamp()
    )
    return answer_table(
        app,
        ["code", "ended"],
        [[lease.code, lease.end_date.isoformat() if lease.end_date else "-"] for lease in expired],
        payload=expired,
        empty="nothing to expire",
    )


GROUPS = (lease_group,)
