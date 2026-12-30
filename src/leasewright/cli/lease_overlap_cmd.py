"""Two running leases on one unit over the same days."""

from __future__ import annotations

from dataclasses import asdict

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import csv_option
from leasewright.cli.render import choose, money_column, section, table
from leasewright.cli.report_cmd import report_group, write_sheet_answer
from leasewright.io.exports import lease_overlap_csv
from leasewright.service.lease_overlap import LeaseOverlapService


@report_group.command("lease-overlap")
@csv_option("Write the same pairs to a spreadsheet instead of printing them.")
@pass_app
def report_lease_overlap(app: AppContext, csv_path: str | None) -> tuple[int, str]:
    """Which units are let to two running leases at once."""
    service = LeaseOverlapService(app.database, app.audit)
    rows, total = service.rows()
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, lease_overlap_csv(rows), unit="pairs")
    body = table(
        ["property", "unit", "first", "second", "days", "rent claimed"],
        [
            [
                row.property_code,
                row.unit_code,
                f"{row.first_code} {row.first_start}..{row.first_end}",
                f"{row.second_code} {row.second_start}..{row.second_end}",
                str(row.overlap_days),
                money_column(row.rent_cents),
            ]
            for row in rows
        ],
    )
    answer = section(
        body,
        f"{total.overlaps} units carry two running leases for {total.days} days between them, "
        f"claiming {money_column(total.rent_cents)} a month of {total.units} units",
    )
    payload = {"pairs": [asdict(row) for row in rows], "total": asdict(total)}
    return EXIT_ANSWERED, choose(app.json_mode, payload, answer or "no unit is let twice")
