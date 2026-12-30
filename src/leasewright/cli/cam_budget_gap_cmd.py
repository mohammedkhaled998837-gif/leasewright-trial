"""The budget a CAM pool was set against the cost it ended up carrying."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import AS_OF_OPTION, csv_option
from leasewright.cli.render import choose, money_column, section, table
from leasewright.cli.report_cmd import report_group, write_sheet_answer
from leasewright.io.exports import cam_budget_gap_csv
from leasewright.service.cam_budget_gap import CamBudgetGapService


@report_group.command("cam-budget-gap")
@AS_OF_OPTION
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_cam_budget_gap(
    app: AppContext, as_of: datetime | None, csv_path: str | None
) -> tuple[int, str]:
    """Which pools ran past the budget the owner set for them."""
    service = CamBudgetGapService(app.database, app.audit)
    rows, total = service.rows(as_of=app.day_of(as_of))
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, cam_budget_gap_csv(rows), unit="pools")
    body = table(
        ["pool", "property", "year", "budget", "total", "variance", "over bp"],
        [
            [
                row.name,
                row.property_code,
                str(row.fiscal_year),
                money_column(row.budget_cents),
                money_column(row.total_cents),
                money_column(row.variance_cents),
                str(row.over_bp),
            ]
            for row in rows
        ],
    )
    answer = section(
        body,
        f"{total.over} of {total.pools} budgeted pools ran over by "
        f"{money_column(total.over_cents)}",
    )
    payload = {
        "pools": [
            {**asdict(row), "variance_cents": row.variance_cents, "over_bp": row.over_bp}
            for row in rows
        ],
        "total": asdict(total),
    }
    return EXIT_ANSWERED, choose(app.json_mode, payload, answer or "no pool carries a budget")
