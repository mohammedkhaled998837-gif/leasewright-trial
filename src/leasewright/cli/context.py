"""What a command needs to run: the context, its actor and its clock.

Every command is handed one of these, and the rules that used to be repeated in each of them -
who is acting, what time it is, which lease a code points at - live here instead.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import date, datetime
from typing import TypedDict

from leasewright.audit import AuditTrail
from leasewright.config import AppConfig
from leasewright.db.connection import Database
from leasewright.db.migrations import apply_migrations
from leasewright.errors import UnusableInput
from leasewright.models.lease import Lease
from leasewright.store.leases import LeaseStore
from leasewright.store.periods import PeriodStore, install_guard
from leasewright.store.unit_transitions import apply_due

ACTOR_ENV_VAR = "LEASEWRIGHT_ACTOR"


class StampKwargs(TypedDict):
    """The actor and timestamp a write takes, as a keyword mapping."""

    actor: str
    occurred_at: str


@dataclass
class AppContext:
    """Everything a command needs, built once from the global options."""

    config: AppConfig
    database: Database
    audit: AuditTrail
    json_mode: bool = False

    def require_actor(self) -> str:
        actor = self.config.actor.strip()
        if not actor:
            raise UnusableInput(
                "this command changes data and needs an actor: "
                f"pass --actor or set {ACTOR_ENV_VAR}",
                field="actor",
            )
        return actor

    def stamp(self) -> str:
        return datetime.now().astimezone().replace(microsecond=0).isoformat()

    def lease(self, code: str) -> Lease:
        """The lease a command was pointed at, or the not-found failure.

        Twenty commands were building the store just to resolve one code; the
        lookup lives here so a command cannot skip the resolution.
        """
        return LeaseStore(self.database, self.audit).by_code(code)

    def stamp_kwargs(self) -> StampKwargs:
        """The actor and timestamp pair every write takes, built in one place.

        Every mutating command was spelling out the same two keyword arguments,
        which is one more place for a command to forget the actor check.
        """
        return {"actor": self.require_actor(), "occurred_at": self.stamp()}

    @property
    def today(self) -> date:
        return self.config.now_date()

    def day_of(self, as_of: datetime | None) -> date:
        """The day a report is asked about: the one given, or today.

        Every dated report resolved this the same way, and a report that read the
        clock on its own would answer a different day than its neighbours.
        """
        return self.today if as_of is None else as_of.date()


def build_context(database_path: str, actor: str, json_mode: bool) -> AppContext:
    config = AppConfig.from_env(database_path=database_path, actor=actor)
    database = Database.open(database_path)
    try:
        apply_migrations(database)
        audit = AuditTrail(database)
        install_guard(database, PeriodStore(database, audit), today=config.now_date())
        app = AppContext(
            config=config,
            database=database,
            audit=audit,
            json_mode=json_mode,
        )
        apply_due(database, app.stamp())
        return app
    except BaseException:
        database.close()
        raise


def resolve_actor(option_value: str | None) -> str:
    return (option_value or os.environ.get(ACTOR_ENV_VAR) or "").strip()
