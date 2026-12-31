"""The day the suite runs on, whatever day the machine is on.

The cases type dates into a rent roll that is open in 2026. Read against the machine's own clock
they answer differently once that year has passed. The suite's clock therefore starts at one
fixed instant and moves at the normal pace from there.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

DESK_OPENS = datetime(2026, 12, 30, 9, 0, tzinfo=timezone.utc)
_SHIFT: timedelta = DESK_OPENS - datetime.now(timezone.utc)


def desk_now() -> datetime:
    """The suite's present instant: the opening of the desk plus the time the run has taken."""
    return datetime.now(timezone.utc) + _SHIFT
