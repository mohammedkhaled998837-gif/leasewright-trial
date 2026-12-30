"""Undoing a renewal: the one command the renewal pipeline did not have.

`lease renew` is one-way. A tenant who never takes possession leaves an exercised
option and a draft lease behind, and the product had no way to put that back.
"""

from __future__ import annotations

import click

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.lease_cmd import lease_group
from leasewright.cli.render import choose, key_values
from leasewright.service.renewal_cancel import RenewalCancelService


@lease_group.command("renew-cancel")
@click.argument("successor_code")
@click.option("--reason", required=True, help="Why the renewal is being undone.")
@pass_app
def lease_renew_cancel(app: AppContext, successor_code: str, reason: str) -> tuple[int, str]:
    """Cancel a draft renewal successor and put the option back to open."""
    result = RenewalCancelService(app.database, app.audit).cancel(
        successor_code=successor_code,
        reason=reason,
        **app.stamp_kwargs(),
    )
    text = key_values(
        [
            ("cancelled", result.successor.code),
            ("predecessor", result.predecessor_code),
            ("option reopened", str(result.option_id)),
            (
                "term restored to",
                "not recorded; left as it was"
                if result.restored_end is None
                else result.restored_end.isoformat(),
            ),
        ]
    )
    return EXIT_ANSWERED, choose(
        app.json_mode,
        {
            "successor": result.successor,
            "predecessor": result.predecessor_code,
            "option_id": result.option_id,
            "restored_end": result.restored_end,
        },
        text,
    )
