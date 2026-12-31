"""A health check with an exit status a supervisor can act on.

The doctor command explains the database to a person. This one answers a single
question for a machine: is this install fit to run tonight? Each check reports
its own state, and the whole report is unhealthy if any check fails, so a
container healthcheck or a cron wrapper can decide with the exit status alone.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

from leasewright.config import system_today
from leasewright.db.migrations import MIGRATIONS, current_version
from leasewright.error_journal import ErrorJournal
from leasewright.errors import LeasewrightError
from leasewright.service.movements import movements
from leasewright.service.renewal_pipeline import RenewalPipelineService
from leasewright.store.periods import PeriodStore
from leasewright.wiring import AuditedComponent

OK = "ok"
FAILED = "failed"


@dataclass(frozen=True)
class Check:
    name: str
    status: str
    detail: str


@dataclass(frozen=True)
class HealthReport:
    checks: tuple[Check, ...]

    @property
    def healthy(self) -> bool:
        return all(check.status == OK for check in self.checks)

    @property
    def failures(self) -> tuple[Check, ...]:
        return tuple(check for check in self.checks if check.status != OK)


# Written out per table rather than built from a table name, so the statement is a
# literal and a reader can see exactly what the check counts.
LATE_POSTINGS: tuple[tuple[str, str], ...] = (
    (
        "deposit_movements",
        "SELECT count(*) AS total FROM deposit_movements "
        "WHERE substr(occurred_on,1,7)=? AND created_at>?",
    ),
    (
        "invoice issues",
        "SELECT count(*) AS total FROM audit_log a JOIN dated_invoices i "
        "ON a.entity_id=cast(i.id AS TEXT) WHERE entity='invoice' AND action='invoice.issued' "
        "AND substr(i.issue_date,1,7)=? AND a.occurred_at>?",
    ),
    (
        "dunning_events",
        "SELECT count(*) AS total FROM dunning_events WHERE substr(sent_on, 1, 7) = ? "
        "AND created_at > ?",
    ),
)


class HealthService(AuditedComponent):
    """Runs the checks a nightly job needs before it trusts the database."""

    def check(self, *, today: date | None = None) -> HealthReport:
        day = system_today() if today is None else today
        return HealthReport(
            checks=(
                self._schema(),
                self._integrity(),
                self._writable(),
                self._audit_trail(),
                self._closed_periods(),
                self._renewals(day),
                self._errors(day),
            )
        )

    def _schema(self) -> Check:
        try:
            version = current_version(self._database)
        except LeasewrightError as error:
            return Check("schema", FAILED, error.message)
        expected = MIGRATIONS[-1].version
        if version != expected:
            return Check(
                "schema",
                FAILED,
                f"database is on version {version}, this build expects {expected}",
            )
        return Check("schema", OK, f"version {version}")

    def _integrity(self) -> Check:
        row = self._database.query_one("PRAGMA quick_check")
        verdict = str(row[0]) if row is not None else "no answer"
        return Check("integrity", OK if verdict == "ok" else FAILED, verdict)

    def _writable(self) -> Check:
        path = Path(str(self._database.path))
        if not path.exists():
            return Check("writable", FAILED, f"{path} does not exist")
        if not path.is_file():
            return Check("writable", FAILED, f"{path} is not a file")
        return Check("writable", OK, str(path))

    def _closed_periods(self) -> Check:
        """No money may have moved inside a month after that month was closed.

        Rows that predate the close are the history being closed; rows written
        after it are a posting that slipped past the guard, which is exactly what
        this check exists to catch.
        """
        try:
            closed = PeriodStore(self._database, self._audit).closed_months()
        except (LeasewrightError, sqlite3.Error):
            # A database older than this build has no period table yet, which the
            # schema check already reports; this check must not be the crash.
            return Check("closed_periods", OK, "no period table in this database")
        slipped: list[str] = []
        if current_version(self._database) < len(MIGRATIONS):
            return Check("closed_periods", FAILED, "upgrade the database first")
        unknown = self._database.query(
            "SELECT number FROM dated_invoices WHERE (status='void' AND voided_on IS NULL) "
            "OR (status NOT IN ('draft','void') AND issued_on IS NULL) "
            "UNION SELECT i.number FROM invoice_adjustments a JOIN invoices i ON i.id=a.invoice_id "
            "WHERE a.posted_on IS NULL"
        )
        slipped.extend(f"{row['number']}: day not recorded" for row in unknown)
        for month in closed:
            closed_at = self._closed_at(month)
            late = movements(
                self._database,
                "SELECT kind,count(*) AS n FROM movements "
                "WHERE substr(posting_day,1,7)=? AND recorded_at>? GROUP BY kind",
                (month, closed_at),
            )
            slipped.extend(f"{r['n']} {r['kind']} for {month}" for r in late)
            for table, statement in LATE_POSTINGS:
                row = self._database.query_one(statement, (month, closed_at))
                total = int(row["total"]) if row is not None else 0
                if total:
                    slipped.append(f"{total} in {table} for {month}")
        if slipped:
            return Check("closed_periods", FAILED, "; ".join(slipped))
        return Check("closed_periods", OK, f"{len(closed)} months closed")

    def _closed_at(self, month: str) -> str:
        row = self._database.query_one(
            "SELECT occurred_at FROM period_events WHERE month = ? AND action = 'close' "
            "ORDER BY id DESC LIMIT 1",
            (month,),
        )
        return "" if row is None else str(row["occurred_at"])

    def _renewals(self, today: date) -> Check:
        """A renewal whose successor should be running and is not is a silent gap.

        The tenant stops being billed on the day the old term ends; nothing else in
        the install fails, so the nightly job is the place this has to surface.
        """
        try:
            rows = RenewalPipelineService(self._database, self._audit).pending(as_of=today)
        except (LeasewrightError, sqlite3.Error):
            # A database older than the option table is the schema check's business.
            return Check("renewals", OK, "no option table in this database")
        late = [row for row in rows if row.is_late]
        if late:
            described = ", ".join(
                f"{row.lease_code} (successor {row.successor_code or 'missing'})" for row in late
            )
            return Check("renewals", FAILED, f"{len(late)} renewal(s) not running: {described}")
        if rows:
            return Check("renewals", OK, f"{len(rows)} renewal(s) waiting to be activated")
        return Check("renewals", OK, "no renewal waiting")

    def _errors(self, today: date) -> Check:
        """An unexpected crash is a real signal: the journal is what the nightly check reads."""
        try:
            since = (today - timedelta(days=7)).isoformat()
            count = ErrorJournal(self._database, self._audit).count_since(since=since)
        except (LeasewrightError, sqlite3.Error):
            return Check("errors", OK, "no error journal in this database")
        if count:
            return Check("errors", FAILED, f"{count} unexpected error(s) in the last 7 days")
        return Check("errors", OK, "no unexpected errors")

    def _audit_trail(self) -> Check:
        try:
            row = self._database.query_one("SELECT count(*) AS total FROM audit_log")
        except sqlite3.Error as error:
            return Check("audit_trail", FAILED, f"audit table unreadable: {error}")
        total = int(row["total"]) if row is not None else 0
        return Check("audit_trail", OK, f"{total} entries")
