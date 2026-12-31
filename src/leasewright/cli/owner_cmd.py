"""What the owner was paid: compute it, record it, undo it.

The statement says what a property collected; this is the other half of the relationship,
the money leaving. A distribution is derived from the statement for the period, so the fee
and the reserve are visible numbers on the record rather than arithmetic someone did in a
spreadsheet.
"""

from __future__ import annotations

from dataclasses import asdict
from pathlib import Path

import click

from leasewright.calendar_math import Period
from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.answer import answer_table
from leasewright.cli.options import REASON_OPTION, csv_option
from leasewright.cli.render import choose, key_values, money_column, section, table
from leasewright.cli.report_cmd import write_sheet_answer
from leasewright.io.exports import distribution_preview_csv, distributions_csv
from leasewright.service.owner_distribution import OwnerDistributionService
from leasewright.store.portfolio import PropertyStore


@click.group()
def owner_group() -> None:
    """Pay the owner, and read what was paid."""


@owner_group.command("distribute")
@click.option("--property", "property_code", required=True)
@click.option("--start", "period_start", required=True, type=click.DateTime(formats=["%Y-%m-%d"]))
@click.option("--end", "period_end", required=True, type=click.DateTime(formats=["%Y-%m-%d"]))
@click.option(
    "--management-fee-bp",
    default=0,
    show_default=True,
    type=click.IntRange(0, 10_000),
    help="The fee, in basis points of the cash collected in the period.",
)
@click.option(
    "--reserve-cents",
    default=None,
    type=click.IntRange(min=0),
    help="Cash held back for the property, in whole cents. Defaults to the deposit "
    "liability the property is holding; pass 0 when the deposits sit elsewhere.",
)
@pass_app
def owner_distribute(
    app: AppContext,
    property_code: str,
    period_start: object,
    period_end: object,
    management_fee_bp: int,
    reserve_cents: int,
) -> tuple[int, str]:
    """Pay the owner what a period collected, less the fee and the reserve."""
    period = Period(period_start.date(), period_end.date())  # type: ignore[attr-defined]
    distribution = OwnerDistributionService(app.database, app.audit).distribute(
        property_code=property_code,
        period=period,
        management_fee_bp=management_fee_bp,
        reserve_cents=reserve_cents,
        **app.stamp_kwargs(),
    )
    text = key_values(
        [
            ("property", distribution.property_code),
            ("period", f"{distribution.period_start} to {distribution.period_end}"),
            ("collected", money_column(distribution.collected_cents)),
            ("management fee", money_column(distribution.management_fee_cents)),
            ("reserve", money_column(distribution.reserve_cents)),
            ("distributed", money_column(distribution.distributed_cents)),
        ]
    )
    return EXIT_ANSWERED, choose(app.json_mode, distribution, text)


@owner_group.command("reverse")
@click.argument("distribution_id", type=int)
@REASON_OPTION
@pass_app
def owner_reverse(app: AppContext, distribution_id: int, reason: str) -> tuple[int, str]:
    """Undo a distribution, keeping it and the reason on the record."""
    distribution = OwnerDistributionService(app.database, app.audit).reverse(
        distribution_id, reason=reason, **app.stamp_kwargs()
    )
    text = key_values(
        [
            ("distribution", str(distribution.id)),
            ("property", distribution.property_code),
            ("reversed on", distribution.reversed_on or ""),
            ("reason", distribution.reversal_reason or ""),
        ]
    )
    return EXIT_ANSWERED, choose(app.json_mode, distribution, text)


@owner_group.command("list")
@click.option("--property", "property_code", default=None)
@pass_app
def owner_list(app: AppContext, property_code: str | None) -> tuple[int, str]:
    """Every distribution on file, newest period first."""
    service = OwnerDistributionService(app.database, app.audit)
    rows = service.all(property_code=property_code)
    return answer_table(
        app,
        ["id", "property", "period", "collected", "fee", "reserve", "distributed", "status"],
        [
            [
                str(item.id),
                item.property_code,
                f"{item.period_start} to {item.period_end}",
                money_column(item.collected_cents),
                money_column(item.management_fee_cents),
                money_column(item.reserve_cents),
                money_column(item.distributed_cents),
                "reversed" if item.is_reversed else "paid",
            ]
            for item in rows
        ],
        payload=rows,
        empty="no distribution has been made yet",
    )


GROUPS = (owner_group,)


@owner_group.command("export")
@click.option("--path", "csv_path", required=True, type=click.Path(dir_okay=False))
@click.option("--property", "property_code", default=None)
@pass_app
def owner_export(app: AppContext, csv_path: str, property_code: str | None) -> tuple[int, str]:
    """Write the distributions as a spreadsheet for the accountant."""
    service = OwnerDistributionService(app.database, app.audit)
    if property_code is not None:
        property_code = PropertyStore(app.database, app.audit).by_code(property_code).code
    text = distributions_csv(service, property_code)
    Path(csv_path).write_text(text, encoding="utf-8")
    rows_written = max(text.count("\n") - 1, 0)
    body = key_values([("file", csv_path), ("distributions", str(rows_written))])
    return EXIT_ANSWERED, choose(app.json_mode, {"path": csv_path, "rows": rows_written}, body)


@owner_group.command("preview")
@click.option("--start", "period_start", required=True, type=click.DateTime(formats=["%Y-%m-%d"]))
@click.option("--end", "period_end", required=True, type=click.DateTime(formats=["%Y-%m-%d"]))
@click.option("--property", "property_code", default=None)
@click.option(
    "--management-fee-bp",
    default=0,
    show_default=True,
    type=click.IntRange(0, 10_000),
    help="The fee, in basis points of the cash collected in the period.",
)
@click.option(
    "--reserve-cents",
    default=None,
    type=click.IntRange(min=0),
    help="Cash held back for the property, in whole cents. Defaults to the deposit liability.",
)
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def owner_preview(
    app: AppContext,
    period_start: object,
    period_end: object,
    property_code: str | None,
    management_fee_bp: int,
    reserve_cents: int | None,
    csv_path: str | None,
) -> tuple[int, str]:
    """Show what a distribution would pay, without paying anything.

    The statement, the fee and the reserve come from the same arithmetic the posting path uses,
    so the preview cannot disagree with the run it previews, and it writes nothing.
    """
    period = Period(period_start.date(), period_end.date())  # type: ignore[attr-defined]
    rows = OwnerDistributionService(app.database, app.audit).preview(
        period=period,
        management_fee_bp=management_fee_bp,
        reserve_cents=reserve_cents,
        property_code=property_code,
    )
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, distribution_preview_csv(rows), unit="properties")
    text = table(
        ["property", "collected", "fee", "reserve", "to the owner", "state"],
        [
            [
                row.property_code,
                money_column(row.collected_cents),
                money_column(row.management_fee_cents),
                money_column(row.reserve_cents),
                money_column(row.distributable_cents),
                "refused"
                if row.refusal is not None
                else (
                    f"already distributed #{row.existing_id}" if row.existing_id else "would pay"
                ),
            ]
            for row in rows
        ],
    )
    paying = [row for row in rows if row.would_pay]
    total = sum(row.distributable_cents for row in paying)
    answer = section(text, f"would pay {len(paying)} propert(ies) {money_column(total)}")
    payload = [{**asdict(row), "would_pay": row.would_pay} for row in rows]
    return EXIT_ANSWERED, choose(
        app.json_mode, {"rows": payload, "would_pay": len(paying), "total_cents": total}, answer
    )
