"""How long a tenancy actually lasts, which is what a letting budget is built on.

Its own module rather than another command on `report_cmd`, which is already past the size where the
next report belongs somewhere else.
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import AS_OF_OPTION, csv_option
from leasewright.cli.render import choose, section, table
from leasewright.cli.report_cmd import PROPERTY_OPTION, report_group, write_sheet_answer
from leasewright.io.exports import tenancy_length_csv
from leasewright.service.tenancy_length import TenancyLengthService
from leasewright.service.tenancy_length import by_property as length_by_property


@report_group.command("tenancy-length")
@AS_OF_OPTION
@PROPERTY_OPTION
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_tenancy_length(
    app: AppContext,
    as_of: datetime | None,
    property_code: str | None,
    csv_path: str | None,
) -> tuple[int, str]:
    """The months each ended tenancy ran, added up per property."""
    service = TenancyLengthService(app.database, app.audit)
    rows = service.rows(as_of=app.day_of(as_of), property_code=property_code)
    totals = service.totals(rows)
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, tenancy_length_csv(rows), unit="tenancies")
    body = table(
        ["property", "tenancies", "average months", "shortest", "longest"],
        [
            [
                item.property_code,
                str(item.tenancies),
                f"{item.average_months:.1f}",
                str(item.shortest_months),
                str(item.longest_months),
            ]
            for item in length_by_property(rows)
        ],
    )
    answer = section(
        body,
        f"{totals.tenancies} ended tenancies ran {totals.average_months:.1f} months on average",
    )
    payload = {
        "properties": [asdict(item) for item in length_by_property(rows)],
        "total": asdict(totals),
    }
    return EXIT_ANSWERED, choose(app.json_mode, payload, answer)


GROUPS = ()
