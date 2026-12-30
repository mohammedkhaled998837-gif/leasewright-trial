"""Units with no market rent on them."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import AS_OF_OPTION, csv_option
from leasewright.cli.render import choose, section, table
from leasewright.cli.report_cmd import report_group, write_sheet_answer
from leasewright.io.exports import unit_market_zero_csv
from leasewright.service.unit_market_zero import UnitMarketZeroService


@report_group.command("unit-market-zero")
@AS_OF_OPTION
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_unit_market_zero(
    app: AppContext, as_of: datetime | None, csv_path: str | None
) -> tuple[int, str]:
    """Which units cannot be priced because their market rent is zero."""
    service = UnitMarketZeroService(app.database, app.audit)
    rows, total = service.rows(as_of=app.day_of(as_of))
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, unit_market_zero_csv(rows), unit="units")
    body = table(
        ["unit", "property", "status", "area"],
        [[row.unit_code, row.property_code, row.status, str(row.area_milli_sqm)] for row in rows],
    )
    answer = section(
        body,
        f"{total.units} units carry no market rent, so nothing can be priced against them",
    )
    payload = {"units": [asdict(row) for row in rows], "total": asdict(total)}
    return EXIT_ANSWERED, choose(
        app.json_mode, payload, answer or "every unit carries a market rent"
    )
