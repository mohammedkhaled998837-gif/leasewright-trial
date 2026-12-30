"""Counters the install keeps about itself, and the report that reads them.

A property manager running a nightly billing job wants to know what the install actually
did - how many invoices it raised, how many payments it applied, how many letters it
sent - without reading the audit log row by row. Each counter is bumped inside the
transaction that does the work, so a counter cannot count an action that rolled back, and
`admin metrics` reads them out in a table or in the exposition format a scraper expects.
"""

from __future__ import annotations

from dataclasses import dataclass

from leasewright.wiring import AuditedComponent

INVOICES_GENERATED = "leasewright_invoices_generated_total"
PAYMENTS_APPLIED = "leasewright_payments_applied_total"
LETTERS_SENT = "leasewright_dunning_letters_sent_total"
RENEWALS_EXERCISED = "leasewright_renewals_exercised_total"
CAM_TRUE_UPS = "leasewright_cam_true_ups_total"
PERCENTAGE_RENT_BILLED = "leasewright_percentage_rent_billed_total"
ERRORS_RECORDED = "leasewright_errors_recorded_total"

HELP = {
    INVOICES_GENERATED: "invoices raised for a lease",
    PAYMENTS_APPLIED: "payments recorded and applied",
    LETTERS_SENT: "dunning letters issued",
    RENEWALS_EXERCISED: "renewal options exercised into a successor lease",
    CAM_TRUE_UPS: "CAM true-ups applied to an invoice",
    PERCENTAGE_RENT_BILLED: "percentage-rent adjustments billed",
    ERRORS_RECORDED: "unexpected errors written to the journal",
}


@dataclass(frozen=True)
class CounterValue:
    name: str
    value: int
    updated_at: str


class Counters(AuditedComponent):
    """A durable counter table; bumps join the caller's transaction."""

    def bump(self, name: str, *, occurred_at: str, by: int = 1) -> None:
        if by < 1:
            raise ValueError("a counter bump has to move the counter forward")
        self._database.execute(
            "INSERT INTO counters (name, value, updated_at) VALUES (?, ?, ?) "
            "ON CONFLICT (name) DO UPDATE SET value = value + excluded.value, "
            "updated_at = excluded.updated_at",
            (name, by, occurred_at),
        )

    def all(self) -> list[CounterValue]:
        rows = self._database.query("SELECT name, value, updated_at FROM counters ORDER BY name")
        return [
            CounterValue(name=row["name"], value=int(row["value"]), updated_at=row["updated_at"])
            for row in rows
        ]

    def exposition(self) -> str:
        """The counters in the text format a Prometheus scraper reads."""
        lines: list[str] = []
        for counter in self.all():
            lines.append(
                f"# HELP {counter.name} {HELP.get(counter.name, 'counted by leasewright')}"
            )
            lines.append(f"# TYPE {counter.name} counter")
            lines.append(f"{counter.name} {counter.value}")
        return "\n".join(lines)
