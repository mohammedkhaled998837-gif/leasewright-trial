"""How many months of rent the deposits held would cover.

Its own module rather than another command on `report_cmd`, which is already past the size where the
next report belongs somewhere else.
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import AS_OF_OPTION, csv_option
from leasewright.cli.render import choose, money_column, section
from leasewright.cli.report_cmd import PROPERTY_OPTION, report_group, write_sheet_answer
from leasewright.io.exports import deposit_runway_csv
from leasewright.service.deposit_runway import DepositRunwayService


@report_group.command("deposit-runway")
@AS_OF_OPTION
@PROPERTY_OPTION
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_deposit_runway(
    app: AppContext,
    as_of: datetime | None,
    property_code: str | None,
    csv_path: str | None,
) -> tuple[int, str]:
    """The deposits held divided by the monthly rent they secure."""
    service = DepositRunwayService(app.database, app.audit)
    runway = service.build(as_of=app.day_of(as_of), property_code=property_code)
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, deposit_runway_csv([runway]), unit="rows")
    answer = section(
        f"deposits held   {money_column(runway.held_cents)}",
        f"monthly rent    {money_column(runway.rent_cents)}",
        f"the deposits cover {runway.months_bp / 10_000:.2f} months of the roll",
    )
    return EXIT_ANSWERED, choose(app.json_mode, asdict(runway), answer)


GROUPS = ()
