"""How much each let unit is behind, which is how arrears compare between properties.

Its own module rather than another command on `report_cmd`, which is already past the size where the
next report belongs somewhere else.
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import AS_OF_OPTION, csv_option
from leasewright.cli.render import choose, money_column, section, table
from leasewright.cli.report_cmd import PROPERTY_OPTION, report_group, write_sheet_answer
from leasewright.io.exports import arrears_intensity_csv
from leasewright.service.arrears_intensity import ArrearsIntensityService


@report_group.command("arrears-intensity")
@AS_OF_OPTION
@PROPERTY_OPTION
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_arrears_intensity(
    app: AppContext,
    as_of: datetime | None,
    property_code: str | None,
    csv_path: str | None,
) -> tuple[int, str]:
    """The open money divided by the units that are let, per property."""
    service = ArrearsIntensityService(app.database, app.audit)
    rows, total = service.rows(as_of=app.day_of(as_of), property_code=property_code)
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, arrears_intensity_csv(rows), unit="properties")
    body = table(
        ["property", "units let", "invoices", "outstanding", "per unit"],
        [
            [
                row.property_code,
                str(row.units),
                str(row.invoices),
                money_column(row.outstanding_cents),
                money_column(row.per_unit_cents),
            ]
            for row in rows
        ],
    )
    answer = section(
        body,
        f"the book is {money_column(total.per_unit_cents)} behind per let unit",
    )
    payload = {"properties": [asdict(row) for row in rows], "total": asdict(total)}
    return EXIT_ANSWERED, choose(app.json_mode, payload, answer or "nothing is outstanding")


GROUPS = ()
