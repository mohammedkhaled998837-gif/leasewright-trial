"""Click options that several commands spell the same way.

A command line is a surface a user learns once. When two commands ask for the same
thing with different wording, a default that drifts or a range that disagrees, the
surface stops being learnable. These are written once and shared, so the flags stay
identical wherever they appear.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TypeVar

import click

FC = TypeVar("FC", bound=Callable[..., object])

AS_OF_OPTION = click.option(
    "--as-of",
    default=None,
    type=click.DateTime(formats=["%Y-%m-%d"]),
    help="Defaults to today.",
)

LIMIT_OPTION = click.option("--limit", default=100, show_default=True, type=click.IntRange(1, 1000))

LEASE_REQUIRED_OPTION = click.option("--lease", "lease_code", required=True)

AMOUNT_CENTS_OPTION = click.option("--amount-cents", required=True, type=int)

# A bill raised outside the monthly run takes its rate the way the monthly run does.
SEPARATE_BILL_TAX_OPTION = click.option(
    "--tax-rate-bp",
    default=None,
    type=click.IntRange(0, 10_000),
    help="For a new bill. Defaults to the lease's rate, then $LEASEWRIGHT_TAX_RATE_BP, then zero.",
)

REASON_OPTION = click.option("--reason", required=True)

CODE_REQUIRED_OPTION = click.option("--code", required=True)


def csv_option(help_text: str) -> Callable[[FC], FC]:
    """``--csv PATH``, the same flag and path rules everywhere; only the help differs."""
    return click.option(
        "--csv",
        "csv_path",
        default=None,
        type=click.Path(dir_okay=False, writable=True),
        help=help_text,
    )
