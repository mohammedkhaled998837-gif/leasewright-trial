"""CAM reports: what the pools were budgeted, billed and settled.

The lifecycle of a pool - create, allocate, post, close - lives in :mod:`cam_cmd`; these are
the read-only commands that answer questions about it, and they are their own module because a
command module that grows by appending is how a file reaches five hundred lines.
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import date
from typing import Any

import click

from leasewright.calendar_math import month_end
from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.answer import answer_table
from leasewright.cli.cam_cmd import cam_group
from leasewright.cli.options import REASON_OPTION, SEPARATE_BILL_TAX_OPTION
from leasewright.cli.render import choose, key_values, money_column, section, table
from leasewright.service.cam_budget import CamBudgetService
from leasewright.service.cam_estimate import CamEstimateService
from leasewright.service.cam_reconciliation import CamReconciliationService
from leasewright.service.cam_true_up import CamTrueUpService
from leasewright.store.cam import CamPoolStore
from leasewright.store.charge_codes import ChargeCodeStore
from leasewright.store.lease_terms import LeaseChargeStore
from leasewright.store.portfolio import PropertyStore


@cam_group.command("budget")
@click.option("--property", "property_code", required=True)
@click.option("--year", "fiscal_year", required=True, type=int)
@click.option("--name", required=True)
@click.option("--budget-cents", required=True, type=int)
@REASON_OPTION
@pass_app
def cam_budget(
    app: AppContext, property_code: str, fiscal_year: int, name: str, budget_cents: int, reason: str
) -> tuple[int, str]:
    """Revise what a pool is expected to cost, and record why."""
    owner = PropertyStore(app.database, app.audit).by_code(property_code)
    store = CamPoolStore(app.database, app.audit)
    pool = store.by_name(owner.id, fiscal_year, name)
    revised = store.set_budget(
        pool.id,
        budget_cents=budget_cents,
        reason=reason,
        actor=app.require_actor(),
        occurred_at=app.stamp(),
    )
    text = key_values(
        [
            ("pool", revised.name),
            ("budget", money_column(budget_cents)),
            ("actual", money_column(revised.total_cents)),
            ("reason", reason),
        ]
    )
    return EXIT_ANSWERED, choose(
        app.json_mode,
        {"pool": revised.name, "budget_cents": budget_cents, "reason": reason},
        text,
    )


@cam_group.command("estimates")
@click.option("--property", "property_code", required=True)
@click.option("--year", "fiscal_year", required=True, type=int)
@click.option("--month", "month_text", required=True, help="YYYY-MM")
@click.option("--charge-code", "charge_code", default="CAM", show_default=True)
@click.option("--apply/--no-apply", default=False, help="Bill the estimate as a lease charge.")
@pass_app
def cam_estimates(
    app: AppContext,
    property_code: str,
    fiscal_year: int,
    month_text: str,
    charge_code: str,
    apply: bool,
) -> tuple[int, str]:
    """Bill each lease its share of one month of the pool's budget."""
    try:
        month = date.fromisoformat(f"{month_text}-01")
    except ValueError as error:
        raise click.BadParameter("the month is written YYYY-MM", param_hint="--month") from error
    owner = PropertyStore(app.database, app.audit).by_code(property_code)
    pools = [
        pool
        for pool in CamPoolStore(app.database, app.audit).all(property_id=owner.id)
        if pool.fiscal_year == fiscal_year
    ]
    if not pools:
        return EXIT_ANSWERED, choose(app.json_mode, [], "no pools for that property and year")
    code = ChargeCodeStore(app.database, app.audit).by_code(charge_code)
    service = CamEstimateService(app.database, app.audit)
    charges = LeaseChargeStore(app.database, app.audit)
    rows: list[dict[str, Any]] = []
    for pool in pools:
        for row in service.monthly(pool_id=pool.id, month=month, basis=code.allocation_basis):
            rows.append(
                {
                    "pool": pool.name,
                    "lease_code": row.lease_code,
                    "share_bp": row.share_bp,
                    "estimate_cents": row.estimate_cents,
                }
            )
            if apply:
                charges.add(
                    **app.stamp_kwargs(),
                    lease_id=row.lease_id,
                    charge_code_id=code.id,
                    amount_cents=row.estimate_cents,
                    frequency="monthly",
                    start_date=month,
                    end_date=month_end(month),
                )
    text = table(
        ["pool", "lease", "share %", "estimate"],
        [
            [
                row["pool"],
                row["lease_code"],
                f"{row['share_bp'] / 100:.2f}",
                money_column(row["estimate_cents"]),
            ]
            for row in rows
        ],
    )
    if apply and rows:
        text += f"\nbilled {len(rows)} lease charge(s) on {charge_code}"
    return EXIT_ANSWERED, choose(
        app.json_mode, {"rows": rows, "applied": apply}, text if rows else "no leases in force"
    )


@cam_group.command("variance")
@click.option("--property", "property_code", required=True)
@click.option("--year", "fiscal_year", required=True, type=int)
@pass_app
def cam_variance(app: AppContext, property_code: str, fiscal_year: int) -> tuple[int, str]:
    """What each pool was budgeted, what it cost, and the gap."""
    rows = CamBudgetService(app.database, app.audit).variance(
        property_code=property_code, fiscal_year=fiscal_year
    )
    text = table(
        ["pool", "status", "budget", "actual", "variance", "variance %"],
        [
            [
                row.name,
                row.status,
                "unbudgeted" if row.budget_cents is None else money_column(row.budget_cents),
                money_column(row.actual_cents),
                "" if row.variance_cents is None else money_column(row.variance_cents),
                "" if row.variance_bp is None else f"{row.variance_bp / 100:+.2f}%",
            ]
            for row in rows
        ],
    )
    return EXIT_ANSWERED, choose(
        app.json_mode, rows, text if rows else "no pools for that property and year"
    )


@cam_group.command("true-up")
@click.argument("pool_id", type=int)
@click.option(
    "--apply",
    "apply_now",
    is_flag=True,
    help="Adjust the last CAM invoice or issue a separate bill.",
)
@SEPARATE_BILL_TAX_OPTION
@pass_app
def cam_true_up(
    app: AppContext, pool_id: int, apply_now: bool, tax_rate_bp: int | None
) -> tuple[int, str]:
    """Bill or credit the difference the reconciliation found for a pool."""
    rows = CamTrueUpService(app.database, app.audit).true_up(
        pool_id,
        apply=apply_now,
        tax_rate_bp=tax_rate_bp,
        default_tax_rate_bp=app.config.tax_rate_bp,
        **app.stamp_kwargs(),
    )
    return answer_table(
        app,
        ["lease", "difference", "invoice", "applied", "note"],
        [
            [
                row.lease_code,
                money_column(row.difference_cents),
                row.invoice_number or "-",
                "yes" if row.applied else "no",
                row.note,
            ]
            for row in rows
        ],
        payload=rows,
        empty="nothing to true up on that pool",
    )


@cam_group.command("reconcile")
@click.argument("pool_id", type=int)
@pass_app
def cam_reconcile(app: AppContext, pool_id: int) -> tuple[int, str]:
    """Compare each lease's allocation with what its invoices collected."""
    result = CamReconciliationService(app.database, app.audit).reconcile(pool_id)
    body = table(
        ["lease", "allocated", "billed", "applied", "true-up"],
        [
            [
                row.lease_code,
                money_column(row.allocated_cents),
                money_column(row.billed_cents),
                money_column(row.true_up_cents),
                money_column(row.difference_cents),
            ]
            for row in result.rows
        ],
    )
    summary = "\n".join(
        [
            f"pool total  {money_column(result.total_cents)}",
            f"billed      {money_column(result.billed_cents)}",
            f"applied     {money_column(result.true_up_cents)}",
            f"true-up     {money_column(result.difference_cents)}",
            *(f"not counted {number} is still a draft" for number in result.drafts),
        ]
    )
    payload = {
        **asdict(result),
        "billed_cents": result.billed_cents,
        "true_up_cents": result.difference_cents,
        "applied_cents": result.true_up_cents,
        "rows": [
            {
                **asdict(row),
                "applied_cents": row.true_up_cents,
                "true_up_cents": row.difference_cents,
            }
            for row in result.rows
        ],
    }
    return EXIT_ANSWERED, choose(app.json_mode, payload, section(body, summary))
