"""Concessions that overlap on one lease."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import AS_OF_OPTION, csv_option
from leasewright.cli.render import choose, section, table
from leasewright.cli.report_cmd import report_group, write_sheet_answer
from leasewright.io.exports import abatement_stack_csv
from leasewright.service.abatement_stack import AbatementStackService


@report_group.command("abatement-stack")
@AS_OF_OPTION
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_abatement_stack(
    app: AppContext, as_of: datetime | None, csv_path: str | None
) -> tuple[int, str]:
    """Which leases carry two concessions over the same days."""
    service = AbatementStackService(app.database, app.audit)
    rows, total = service.rows(as_of=app.day_of(as_of))
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, abatement_stack_csv(rows), unit="pairs")
    body = table(
        ["lease", "property", "first", "second", "overlap", "days", "stacked bp"],
        [
            [
                row.lease_code,
                row.property_code,
                f"{row.first_start} to {row.first_end}",
                f"{row.second_start} to {row.second_end}",
                f"{row.overlap_start} to {row.overlap_end}",
                str(row.overlap_days),
                str(row.stacked_bp),
            ]
            for row in rows
        ],
    )
    answer = section(
        body,
        f"{total.pairs} pairs of concessions overlap, {total.days} days carrying two of them",
    )
    payload = {
        "pairs": [
            {
                **asdict(row),
                "overlap_days": row.overlap_days,
                "stacked_bp": row.stacked_bp,
            }
            for row in rows
        ],
        "total": asdict(total),
    }
    return EXIT_ANSWERED, choose(app.json_mode, payload, answer or "no concession overlaps another")
