"""What the rent-free windows give away, in money.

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
from leasewright.io.exports import rent_free_value_csv
from leasewright.service.rent_free_value import RentFreeValueService


@report_group.command("rent-free-value")
@AS_OF_OPTION
@PROPERTY_OPTION
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_rent_free_value(
    app: AppContext,
    as_of: datetime | None,
    property_code: str | None,
    csv_path: str | None,
) -> tuple[int, str]:
    """The abatements in force priced at the rent each lease carries."""
    service = RentFreeValueService(app.database, app.audit)
    rows, total = service.rows(as_of=app.day_of(as_of), property_code=property_code)
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, rent_free_value_csv(rows), unit="windows")
    body = table(
        ["lease", "tenant", "from", "to", "days", "abated", "given away"],
        [
            [
                row.lease_code,
                row.tenant,
                row.start_date.isoformat(),
                row.end_date.isoformat(),
                str(row.days),
                f"{row.percent_bp / 100:.1f}%",
                money_column(row.given_cents),
            ]
            for row in rows
        ],
    )
    answer = section(
        body,
        f"{total.windows} windows give away {money_column(total.given_cents)}, "
        f"{total.share_bp / 100:.2f}% of the roll",
    )
    payload = {"windows": [asdict(row) for row in rows], "total": asdict(total)}
    return EXIT_ANSWERED, choose(app.json_mode, payload, answer or "nothing is abated")


GROUPS = ()
