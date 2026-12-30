"""The portfolio view of percentage rent, apart from the per-lease commands."""

from __future__ import annotations

from leasewright.cli import AppContext, pass_app
from leasewright.cli.answer import answer_section
from leasewright.cli.lease_percentage_rent_cmd import percentage_rent_group
from leasewright.cli.options import AS_OF_OPTION, csv_option
from leasewright.cli.render import money_column
from leasewright.cli.report_cmd import write_sheet_answer
from leasewright.io.exports import percentage_rent_portfolio_csv
from leasewright.service.percentage_rent_portfolio import PercentageRentPortfolioService


@percentage_rent_group.command("portfolio")
@AS_OF_OPTION
@csv_option("Write the same leases to a spreadsheet instead of printing them.")
@pass_app
def percentage_rent_portfolio(
    app: AppContext, as_of: object, csv_path: str | None
) -> tuple[int, str]:
    """Every lease with a percentage-rent term: sales, billed and still owed."""
    day = app.day_of(as_of)  # type: ignore[arg-type]
    service = PercentageRentPortfolioService(app.database, app.audit)
    rows = service.rows(day=day)
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, percentage_rent_portfolio_csv(rows), unit="leases")
    sales, billed, owed = service.totals(rows)
    return answer_section(
        app,
        ["lease", "tenant", "property", "lease year", "sales", "computed", "billed", "owed"],
        [
            [
                row.lease_code,
                row.tenant,
                row.property_code,
                row.lease_year,
                money_column(row.sales_cents),
                money_column(row.computed_cents),
                money_column(row.billed_cents),
                money_column(row.owed_cents),
            ]
            for row in rows
        ],
        payload=rows,
        footer=(
            f"{len(rows)} lease(s)  sales {money_column(sales)}"
            f"  billed {money_column(billed)}  owed {money_column(owed)}"
        ),
        empty="no running lease carries a percentage-rent term",
    )
