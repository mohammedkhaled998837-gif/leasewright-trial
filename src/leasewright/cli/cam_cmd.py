"""Commands for CAM pools: create, allocate, post and reconcile."""

from __future__ import annotations

from datetime import datetime

import click

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.answer import answer_table
from leasewright.cli.options import csv_option
from leasewright.cli.render import choose, key_values, money_column, section, table
from leasewright.cli.report_cmd import write_sheet_answer
from leasewright.errors import RuleViolation
from leasewright.io.exports import cam_pools_csv
from leasewright.models.enums import AllocationBasis
from leasewright.service.cam_reconciliation import CamReconciliationService
from leasewright.store.cam import CamPoolStore
from leasewright.store.portfolio import PropertyStore


@click.group()
def cam_group() -> None:
    """Manage common-area maintenance pools."""


@cam_group.command("create")
@click.option("--property", "property_code", required=True)
@click.option("--year", "fiscal_year", required=True, type=int)
@click.option("--name", required=True)
@click.option("--total-cents", required=True, type=int)
@click.option("--budget-cents", default=None, type=int, help="What the year was expected to cost.")
@pass_app
def cam_create(
    app: AppContext,
    property_code: str,
    fiscal_year: int,
    name: str,
    total_cents: int,
    budget_cents: int | None,
) -> tuple[int, str]:
    """Create a CAM pool for one property and fiscal year."""
    owner = PropertyStore(app.database, app.audit).by_code(property_code)
    pool = CamPoolStore(app.database, app.audit).create(
        **app.stamp_kwargs(),
        property_id=owner.id,
        fiscal_year=fiscal_year,
        name=name,
        total_cents=total_cents,
        budget_cents=budget_cents,
    )
    text = key_values(
        [
            ("id", str(pool.id)),
            ("property", property_code),
            ("year", str(pool.fiscal_year)),
            ("name", pool.name),
            ("total", money_column(pool.total_cents)),
            (
                "budget",
                "not budgeted" if pool.budget_cents is None else money_column(pool.budget_cents),
            ),
            ("status", pool.status.value),
        ]
    )
    return EXIT_ANSWERED, choose(app.json_mode, pool, text)


@cam_group.command("allocate")
@click.argument("pool_id", type=int)
@click.option("--as-of", "as_of", default=None, type=click.DateTime(formats=["%Y-%m-%d"]))
@click.option(
    "--basis",
    default=None,
    help="Defaults to the CAM code allocation basis, then area.",
    type=click.Choice([member.value for member in AllocationBasis]),
)
@pass_app
def cam_allocate(
    app: AppContext, pool_id: int, as_of: datetime | None, basis: str | None
) -> tuple[int, str]:
    """Spread a pool across the leases in force on a date."""
    target = app.day_of(as_of)
    result = CamPoolStore(app.database, app.audit).allocate(
        pool_id,
        **app.stamp_kwargs(),
        as_of=target,
        basis=basis,
    )
    body = table(
        ["lease", "share bp", "amount"],
        [
            [str(item.lease_id), str(item.share_bp), money_column(item.amount_cents)]
            for item in result.allocations
        ],
    )
    summary = f"allocated  {money_column(result.allocated_cents)}"
    if result.unallocated_cents:
        summary += f"\nunallocated (caps)  {money_column(result.unallocated_cents)}"
    return EXIT_ANSWERED, choose(app.json_mode, result, section(body, summary))


@cam_group.command("post")
@click.argument("pool_id", type=int)
@pass_app
def cam_post(app: AppContext, pool_id: int) -> tuple[int, str]:
    """Freeze a pool's allocation so it can be billed."""
    pool = CamPoolStore(app.database, app.audit).post(
        pool_id, actor=app.require_actor(), occurred_at=app.stamp()
    )
    text = key_values([("id", str(pool.id)), ("name", pool.name), ("status", pool.status.value)])
    return EXIT_ANSWERED, choose(app.json_mode, pool, text)


@cam_group.command("show")
@click.argument("pool_id", type=int)
@pass_app
def cam_show(app: AppContext, pool_id: int) -> tuple[int, str]:
    """Show a pool, its stored allocations and how far its year has been settled."""
    store = CamPoolStore(app.database, app.audit)
    pool = store.get(pool_id)
    allocations = store.allocations(pool_id)
    codes = {
        row["id"]: row["code"]
        for row in app.database.query(
            "SELECT id, code FROM leases WHERE id IN (SELECT lease_id FROM cam_allocations "
            "WHERE pool_id = ?)",
            (pool_id,),
        )
    }
    text = key_values(
        [
            ("id", str(pool.id)),
            ("name", pool.name),
            ("year", str(pool.fiscal_year)),
            ("total", money_column(pool.total_cents)),
            (
                "budget",
                "not budgeted" if pool.budget_cents is None else money_column(pool.budget_cents),
            ),
            ("status", pool.status.value),
        ]
    )
    if allocations:
        reconciliation = CamReconciliationService(app.database, app.audit).reconcile(pool_id)
        text += "\n\n" + key_values(
            [
                ("billed", money_column(reconciliation.billed_cents)),
                ("trued up", money_column(reconciliation.true_up_cents)),
                ("open difference", money_column(reconciliation.difference_cents)),
            ]
        )
    text += "\n\n" + table(
        ["lease", "share bp", "amount"],
        [
            [
                codes.get(item.lease_id, str(item.lease_id)),
                str(item.share_bp),
                money_column(item.amount_cents),
            ]
            for item in allocations
        ],
    )
    return EXIT_ANSWERED, choose(
        app.json_mode,
        {
            "pool": pool,
            "allocations": allocations,
            "reconciliation": None if not allocations else reconciliation,
        },
        text,
    )


@cam_group.command("list")
@click.option("--property", "property_code", default=None)
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def cam_list(app: AppContext, property_code: str | None, csv_path: str | None) -> tuple[int, str]:
    """List CAM pools."""
    property_id = None
    if property_code is not None:
        property_id = PropertyStore(app.database, app.audit).by_code(property_code).id
    pools = CamPoolStore(app.database, app.audit).all(property_id=property_id)
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, cam_pools_csv(pools), unit="pools")
    return answer_table(
        app,
        ["id", "year", "name", "total", "status"],
        [
            [
                str(pool.id),
                str(pool.fiscal_year),
                pool.name,
                money_column(pool.total_cents),
                pool.status.value,
            ]
            for pool in pools
        ],
        payload=pools,
        empty="no pools",
    )


GROUPS = (cam_group,)


@cam_group.command("close")
@click.argument("pool_id", type=int)
@click.option("--note", default=None, help="Why the year is being closed.")
@pass_app
def cam_close(app: AppContext, pool_id: int, note: str | None) -> tuple[int, str]:
    """Close a pool's year once every difference has been billed or credited."""
    with app.database.transaction():
        rows = CamReconciliationService(app.database, app.audit).reconcile(pool_id)
        if rows.drafts:
            raise RuleViolation(
                f"still a draft, so not counted in the year: {', '.join(rows.drafts)}; "
                "issue or void it first",
                pool_id=pool_id,
            )
        outstanding = [row for row in rows.rows if row.difference_cents]
        if outstanding:
            described = ", ".join(row.lease_code for row in outstanding)
            raise RuleViolation(
                f"{len(outstanding)} lease(s) still have a CAM difference: {described}",
                pool_id=pool_id,
            )
        pool = CamPoolStore(app.database, app.audit).close(pool_id, note=note, **app.stamp_kwargs())
    text = key_values(
        [
            ("pool", pool.name),
            ("year", str(pool.fiscal_year)),
            ("status", pool.status.value),
            ("total", money_column(pool.total_cents)),
        ]
    )
    return EXIT_ANSWERED, choose(app.json_mode, pool, text)
