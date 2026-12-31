"""How many months of rent the guarantees behind the roll would pay.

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
from leasewright.io.exports import guarantee_cover_csv
from leasewright.service.guarantee_cover import GuaranteeCoverService


@report_group.command("guarantee-cover")
@AS_OF_OPTION
@PROPERTY_OPTION
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_guarantee_cover(
    app: AppContext,
    as_of: datetime | None,
    property_code: str | None,
    csv_path: str | None,
) -> tuple[int, str]:
    """The capped guarantee money against the rent it secures, the uncapped counted apart."""
    service = GuaranteeCoverService(app.database, app.audit)
    rows, total = service.rows(as_of=app.day_of(as_of), property_code=property_code)
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, guarantee_cover_csv(rows), unit="properties")
    body = table(
        ["property", "guarantees", "uncapped", "capped money", "rent", "cover"],
        [
            [
                row.property_code,
                str(row.guarantees),
                str(row.uncapped),
                money_column(row.capped_cents),
                money_column(row.rent_cents),
                f"{row.cover_bp / 10_000:.2f} months",
            ]
            for row in rows
        ],
    )
    answer = section(
        body,
        f"the capped guarantees cover {total.cover_bp / 10_000:.2f} months of the roll, "
        f"{total.uncapped} of them uncapped",
    )
    payload = {"properties": [asdict(row) for row in rows], "total": asdict(total)}
    return EXIT_ANSWERED, choose(app.json_mode, payload, answer or "no lease carries a guarantee")


GROUPS = ()
