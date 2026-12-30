"""Runtime settings, injected into the layers that need them.

Nothing below the CLI reads the environment or the clock directly: the caller
builds an :class:`AppConfig` and passes it down. That is what lets a test pin
"today" and get the same invoice every time.
"""

from __future__ import annotations

import os
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import date

from leasewright.constants import BASIS_POINTS, MAX_TAX_RATE_BP
from leasewright.errors import UnusableInput


def system_today() -> date:
    return date.today()


@dataclass(frozen=True)
class AppConfig:
    database_path: str
    actor: str
    today: Callable[[], date] = field(default=system_today)
    tax_rate_bp: int = 0
    late_fee_grace_days: int = 5
    late_fee_bp: int = 0
    late_fee_flat_cents: int = 0
    late_fee_cap_cents: int | None = None

    def __post_init__(self) -> None:
        # A blank actor is allowed here: reports are read-only and must run
        # without one. Every mutating command calls ``require_actor`` instead.
        if not 0 <= self.tax_rate_bp <= MAX_TAX_RATE_BP:
            raise UnusableInput("tax rate must be between 0 and 10000 basis points")
        if self.late_fee_grace_days < 0:
            raise UnusableInput("late fee grace days must not be negative")
        if self.late_fee_bp < 0 or self.late_fee_flat_cents < 0:
            raise UnusableInput("late fee amounts must not be negative")
        if self.late_fee_bp > BASIS_POINTS:
            raise UnusableInput("late fee percent must be at most 10000 basis points")
        if (
            self.late_fee_cap_cents is not None
            and self.late_fee_cap_cents < self.late_fee_flat_cents
        ):
            # Caught here as well as on the policy, so a bad environment variable
            # is named at startup instead of on the first invoice it touches.
            raise UnusableInput(
                "the late fee cap is below the flat fee, so the flat fee could never "
                "be charged in full"
            )

    @classmethod
    def from_env(
        cls,
        *,
        database_path: str,
        actor: str,
        environ: Mapping[str, str] | None = None,
    ) -> AppConfig:
        """Build the settings from the environment, naming any value it refuses.

        These five settings used to be read from nowhere: every command took its
        own flag with a hardcoded default, so setting the variable changed nothing.
        Reading them here makes the documented variables real, and a typo is named
        by its variable instead of surfacing as a wrong number on an invoice.
        """
        source = os.environ if environ is None else environ
        return cls(
            database_path=database_path,
            actor=actor,
            tax_rate_bp=_whole(source, "LEASEWRIGHT_TAX_RATE_BP", 0),
            late_fee_grace_days=_whole(source, "LEASEWRIGHT_LATE_FEE_GRACE_DAYS", 5),
            late_fee_bp=_whole(source, "LEASEWRIGHT_LATE_FEE_BP", 0),
            late_fee_flat_cents=_whole(source, "LEASEWRIGHT_LATE_FEE_FLAT_CENTS", 0),
            late_fee_cap_cents=_optional_whole(source, "LEASEWRIGHT_LATE_FEE_CAP_CENTS"),
        )

    def now_date(self) -> date:
        return self.today()


def _whole(source: Mapping[str, str], variable: str, default: int) -> int:
    raw = (source.get(variable) or "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError as error:
        raise UnusableInput(
            f"{variable} must be a whole number, got {raw!r}", field=variable
        ) from error


def _optional_whole(source: Mapping[str, str], variable: str) -> int | None:
    raw = (source.get(variable) or "").strip()
    return None if not raw else _whole(source, variable, 0)
