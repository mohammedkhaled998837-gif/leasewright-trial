"""Lease terms: escalation steps, recurring charges, abatements and guarantors.

These are the parts of an agreement that change what an invoice says without
changing the lease itself, so they live beside the lease rather than inside it.
"""

from __future__ import annotations

from datetime import date, timedelta

from leasewright.constants import BASIS_POINTS
from leasewright.errors import Conflict, NotFound, RuleViolation, UnusableInput
from leasewright.models.enums import EscalationKind, Frequency
from leasewright.models.lease import Abatement, Escalation, LeaseCharge
from leasewright.store.base import as_optional_text, as_text, require_row
from leasewright.store.leases import LeaseStore
from leasewright.wiring import AuditedComponent


class EscalationStore(AuditedComponent):
    def add(
        self,
        *,
        actor: str,
        occurred_at: str,
        lease_id: int,
        effective_date: date,
        kind: EscalationKind | str,
        percent_bp: int | None = None,
        amount_cents: int | None = None,
        floor_bp: int | None = None,
        cap_bp: int | None = None,
        note: str | None = None,
    ) -> Escalation:
        escalation_kind = EscalationKind.coerce(kind, field="kind")
        _validate_escalation_shape(escalation_kind, percent_bp, amount_cents, floor_bp, cap_bp)
        with self._database.transaction():
            lease = LeaseStore(self._database, self._audit).get(lease_id)
            same_day = self._database.query_one(
                "SELECT id FROM lease_escalations WHERE lease_id = ? AND effective_date = ?",
                (lease_id, effective_date.isoformat()),
            )
            if same_day is not None:
                # Two steps on one date leave the ladder unable to say which one the rent took,
                # and the second one silently doubles an increase the tenant was told once.
                raise Conflict(
                    f"lease {lease.code} already has a step on {effective_date.isoformat()}; "
                    "one date carries one step",
                    lease_code=lease.code,
                    effective_date=effective_date.isoformat(),
                )
            if effective_date < lease.start_date:
                raise RuleViolation(
                    f"a step on {effective_date.isoformat()} is before lease {lease.code} starts "
                    f"on {lease.start_date.isoformat()}",
                    lease_code=lease.code,
                    effective_date=effective_date.isoformat(),
                )
            escalation_id = self.insert_audited(
                table="lease_escalations",
                values={
                    "lease_id": lease_id,
                    "effective_date": effective_date.isoformat(),
                    "kind": escalation_kind.value,
                    "percent_bp": percent_bp,
                    "amount_cents": amount_cents,
                    "floor_bp": floor_bp,
                    "cap_bp": cap_bp,
                    "note": as_optional_text(note),
                },
                actor=actor,
                occurred_at=occurred_at,
                entity="lease",
                entity_id=lease_id,
                action="lease.escalation.add",
                details={
                    "effective_date": effective_date.isoformat(),
                    "kind": escalation_kind.value,
                    "percent_bp": percent_bp,
                    "amount_cents": amount_cents,
                },
            )
        return self.get(escalation_id)

    def get(self, escalation_id: int) -> Escalation:
        row = self._database.query_one(
            "SELECT * FROM lease_escalations WHERE id = ?", (escalation_id,)
        )
        return Escalation.from_row(require_row(row, "escalation", escalation_id))

    def remove(self, escalation_id: int, *, actor: str, occurred_at: str, today: date) -> None:
        """Take back a step that has not bitten yet.

        A step entered against the wrong date or the wrong lease is a typo, and until it takes
        effect nothing has been billed on it, so removing it is the correction. Once it has taken
        effect the rent it produced is on invoices the tenant already has, so this refuses rather
        than quietly repricing the past: that correction is a new step forward, not a deletion.
        """
        escalation = self.get(escalation_id)
        if escalation.effective_date <= today:
            raise Conflict(
                "that step has already taken effect, so it cannot be removed; correct it forward",
                field="effective_date",
            )
        with self._database.transaction():
            self._database.execute("DELETE FROM lease_escalations WHERE id = ?", (escalation_id,))
            self._audit.record(
                actor=actor,
                occurred_at=occurred_at,
                entity="lease",
                entity_id=escalation.lease_id,
                action="lease.escalation.remove",
                details={
                    "effective_date": escalation.effective_date.isoformat(),
                    "kind": escalation.kind.value,
                    "percent_bp": escalation.percent_bp,
                    "amount_cents": escalation.amount_cents,
                },
            )

    def all(self, lease_id: int) -> list[Escalation]:
        rows = self._database.query(
            "SELECT * FROM lease_escalations WHERE lease_id = ? ORDER BY effective_date",
            (lease_id,),
        )
        return [Escalation.from_row(row) for row in rows]


def _validate_escalation_shape(
    kind: EscalationKind,
    percent_bp: int | None,
    amount_cents: int | None,
    floor_bp: int | None,
    cap_bp: int | None,
) -> None:
    """Each escalation kind carries exactly the fields that give it meaning."""
    if kind is EscalationKind.FIXED_PERCENT:
        _check_fixed_percent(percent_bp, amount_cents)
    elif kind is EscalationKind.FIXED_AMOUNT:
        _check_fixed_amount(percent_bp, amount_cents)
    else:
        _check_cpi(percent_bp, amount_cents, floor_bp, cap_bp)
    for label, value in (("floor_bp", floor_bp), ("cap_bp", cap_bp)):
        if value is not None and value < 0:
            raise UnusableInput(f"{label} must not be negative")


def _check_fixed_percent(percent_bp: int | None, amount_cents: int | None) -> None:
    """A percent step has a percent and nothing else, and the percent is not negative."""
    if percent_bp is None or amount_cents is not None:
        raise UnusableInput("a fixed percent step needs percent_bp and no amount")
    if percent_bp < 0:
        raise UnusableInput("an escalation percent must not be negative")


def _check_fixed_amount(percent_bp: int | None, amount_cents: int | None) -> None:
    """An amount step has an amount and nothing else, and the amount is not negative."""
    if amount_cents is None or percent_bp is not None:
        raise UnusableInput("a fixed amount step needs amount_cents and no percent")
    if amount_cents < 0:
        raise UnusableInput("an escalation amount must not be negative")


def _check_cpi(
    percent_bp: int | None,
    amount_cents: int | None,
    floor_bp: int | None,
    cap_bp: int | None,
) -> None:
    """A CPI step reads the index: no percent, no amount, and a floor that fits its cap."""
    if percent_bp is not None or amount_cents is not None:
        raise UnusableInput("a CPI step takes the index reading, not a percent or amount")
    if floor_bp is not None and cap_bp is not None and floor_bp > cap_bp:
        raise UnusableInput("a CPI floor must not exceed its cap")


class LeaseChargeStore(AuditedComponent):
    def add(
        self,
        *,
        actor: str,
        occurred_at: str,
        lease_id: int,
        charge_code_id: int,
        amount_cents: int,
        frequency: Frequency | str,
        start_date: date,
        end_date: date | None = None,
    ) -> LeaseCharge:
        if amount_cents < 0:
            raise UnusableInput("a recurring charge must not be negative", field="amount_cents")
        if amount_cents == 0:
            # A charge of nothing bills nothing, so the lease shows a service it never pays for
            # and the register carries a line that adds zero to every month.
            raise UnusableInput(
                "a recurring charge of zero bills nothing; leave it off the lease",
                field="amount_cents",
            )
        if end_date is not None and end_date < start_date:
            raise UnusableInput("charge ends before it starts", field="end_date")
        with self._database.transaction():
            lease = LeaseStore(self._database, self._audit).get(lease_id)
            if start_date < lease.start_date:
                raise RuleViolation(
                    f"charge starts on {start_date.isoformat()}, before lease "
                    f"{lease.code} starts on {lease.start_date.isoformat()}",
                    lease_code=lease.code,
                )
            if end_date is not None and lease.end_date is not None and end_date > lease.end_date:
                raise RuleViolation(
                    f"charge runs to {end_date.isoformat()}, past lease {lease.code} ending "
                    f"{lease.end_date.isoformat()}",
                    lease_code=lease.code,
                )
            clash = self._database.query_one(
                "SELECT c.id, c.start_date, c.end_date, code.code AS code_text "
                "FROM lease_charges c JOIN charge_codes code ON code.id = c.charge_code_id "
                "WHERE c.lease_id = ? AND c.charge_code_id = ? AND c.frequency = ? "
                "AND c.start_date <= ? AND (c.end_date IS NULL OR c.end_date >= ?)",
                (
                    lease_id,
                    charge_code_id,
                    Frequency.coerce(frequency, field="frequency").value,
                    "9999-12-31" if end_date is None else end_date.isoformat(),
                    start_date.isoformat(),
                ),
            )
            if clash is not None:
                # Two charges on one code at one frequency over the same days bill the tenant
                # the same thing twice. A monthly charge beside an annual one is two bills, and a
                # change of amount is a revision, which ends the old charge before the new one.
                raise Conflict(
                    f"lease {lease.code} already bills {clash['code_text']} from "
                    f"{clash['start_date']}; revise that charge instead of adding a second",
                    lease_code=lease.code,
                    charge_id=clash["id"],
                )
            charge_id = self.insert_audited(
                table="lease_charges",
                values={
                    "lease_id": lease_id,
                    "charge_code_id": charge_code_id,
                    "amount_cents": amount_cents,
                    "frequency": Frequency.coerce(frequency, field="frequency").value,
                    "start_date": start_date.isoformat(),
                    "end_date": None if end_date is None else end_date.isoformat(),
                },
                actor=actor,
                occurred_at=occurred_at,
                entity="lease",
                entity_id=lease_id,
                action="lease.charge.add",
                details={"charge_code_id": charge_code_id, "amount_cents": amount_cents},
            )
        return self.get(charge_id)

    def revise(
        self,
        *,
        actor: str,
        occurred_at: str,
        lease_id: int,
        charge_code_id: int,
        amount_cents: int,
        on_date: date,
    ) -> tuple[LeaseCharge, LeaseCharge]:
        """Change what a running charge bills from a date, in one step and with no gap.

        Ending the old charge and adding a new one as two commands leaves a hole whenever the
        second one is refused: the lease stops billing and nobody notices until the tenant does.
        This does both inside one transaction and records one audit entry naming the old amount,
        the new amount and the date the change starts, which is what a rent review is.
        """
        if amount_cents < 0:
            raise UnusableInput("a recurring charge must not be negative", field="amount_cents")
        rows = self._database.query(
            "SELECT * FROM lease_charges WHERE lease_id = ? AND charge_code_id = ? "
            "ORDER BY start_date, id",
            (lease_id, charge_code_id),
        )
        if not rows:
            raise NotFound("charge on that code for this lease", "lease_charges")
        running = [
            row
            for row in rows
            if row["start_date"] <= on_date.isoformat()
            and (row["end_date"] is None or row["end_date"] >= on_date.isoformat())
        ]
        if not running:
            raise Conflict("no charge on that code runs on the date given", field="on_date")
        row = running[-1]
        if on_date <= date.fromisoformat(row["start_date"]):
            raise UnusableInput(
                "a revision has to start after the charge it replaces; end it and add a new one",
                field="on_date",
            )
        if int(row["amount_cents"]) == amount_cents:
            raise Conflict("that charge already bills that amount", field="amount_cents")
        day_before = on_date - timedelta(days=1)
        with self._database.transaction():
            self._database.execute(
                "UPDATE lease_charges SET end_date = ? WHERE id = ?",
                (day_before.isoformat(), int(row["id"])),
            )
            new_id = self._database.insert(
                "INSERT INTO lease_charges "
                "(lease_id, charge_code_id, amount_cents, frequency, start_date, end_date, "
                "created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    lease_id,
                    charge_code_id,
                    amount_cents,
                    row["frequency"],
                    on_date.isoformat(),
                    row["end_date"],
                    occurred_at,
                ),
            )
            self._audit.record(
                actor=actor,
                occurred_at=occurred_at,
                entity="lease",
                entity_id=lease_id,
                action="lease.charge.revise",
                details={
                    "charge_code_id": charge_code_id,
                    "previous_charge_id": int(row["id"]),
                    "previous_amount_cents": int(row["amount_cents"]),
                    "amount_cents": amount_cents,
                    "on_date": on_date.isoformat(),
                },
            )
        return self.get(int(row["id"])), self.get(new_id)

    def end(
        self,
        *,
        actor: str,
        occurred_at: str,
        lease_id: int,
        charge_code_id: int,
        end_date: date,
    ) -> LeaseCharge:
        """Stop a recurring charge on a date, keeping what it billed before it.

        A charge that runs open ended is the normal shape for a recurring term, and the office
        stops it when the tenant takes the service over or the term ends. Ending it is a change to
        the term, not a deletion: the invoices already raised keep their lines, and the audit says
        which date the charge stopped and what its end date was before.
        """
        rows = self._database.query(
            "SELECT * FROM lease_charges WHERE lease_id = ? AND charge_code_id = ? "
            "ORDER BY start_date, id",
            (lease_id, charge_code_id),
        )
        if not rows:
            raise NotFound("charge on that code for this lease", "lease_charges")
        open_ended = [row for row in rows if row["end_date"] is None]
        covering = [
            row
            for row in rows
            if row["end_date"] is not None
            and row["start_date"] <= end_date.isoformat() <= row["end_date"]
        ]
        candidates = open_ended or covering
        if not candidates:
            raise Conflict("that charge has already ended before the date given", field="end_date")
        row = candidates[-1]
        if end_date < date.fromisoformat(row["start_date"]):
            raise UnusableInput("a charge cannot end before it starts", field="end_date")
        lease = LeaseStore(self._database, self._audit).get(lease_id)
        if lease.end_date is not None and end_date > lease.end_date:
            # A charge that ends after the term leaves a window the lease cannot bill, and the
            # register would show a service running on a lease that has ended.
            raise RuleViolation(
                f"the charge cannot end on {end_date.isoformat()}, past lease {lease.code} "
                f"ending {lease.end_date.isoformat()}",
                lease_code=lease.code,
                end_date=end_date.isoformat(),
            )
        with self._database.transaction():
            self._database.execute(
                "UPDATE lease_charges SET end_date = ? WHERE id = ?",
                (end_date.isoformat(), int(row["id"])),
            )
            self._audit.record(
                actor=actor,
                occurred_at=occurred_at,
                entity="lease",
                entity_id=lease_id,
                action="lease.charge.end",
                details={
                    "charge_id": int(row["id"]),
                    "charge_code_id": charge_code_id,
                    "end_date": end_date.isoformat(),
                    "previous_end_date": row["end_date"],
                },
            )
        return self.get(int(row["id"]))

    def get(self, charge_id: int) -> LeaseCharge:
        row = self._database.query_one("SELECT * FROM lease_charges WHERE id = ?", (charge_id,))
        return LeaseCharge.from_row(require_row(row, "lease_charge", charge_id))

    def all(self, lease_id: int) -> list[LeaseCharge]:
        rows = self._database.query(
            "SELECT * FROM lease_charges WHERE lease_id = ? ORDER BY start_date, id", (lease_id,)
        )
        return [LeaseCharge.from_row(row) for row in rows]


class AbatementStore(AuditedComponent):
    """Free-rent and concession windows, stored as dates and a percentage."""

    def create(
        self,
        *,
        actor: str,
        occurred_at: str,
        lease_id: int,
        start_date: date,
        end_date: date,
        percent_bp: int,
        reason: str,
    ) -> Abatement:
        if end_date < start_date:
            raise UnusableInput("abatement cannot end before it starts", field="end_date")
        if not 0 < percent_bp <= BASIS_POINTS:
            raise UnusableInput(
                "abatement must give up between 1 and 10000 basis points",
                field="percent_bp",
            )
        text = as_text(reason)
        lease = self._database.query(
            "SELECT start_date, end_date FROM leases WHERE id = ?", (lease_id,)
        )
        if not lease:
            raise NotFound("lease", lease_id)
        term_start = date.fromisoformat(lease[0]["start_date"])
        term_end = (
            None if lease[0]["end_date"] is None else date.fromisoformat(lease[0]["end_date"])
        )
        if start_date < term_start or (term_end is not None and start_date > term_end):
            raise UnusableInput("abatement must start inside the lease term", field="start_date")
        details = {
            "start_date": start_date.isoformat(),
            "end_date": end_date.isoformat(),
            "percent_bp": percent_bp,
            "reason": text,
        }
        with self._database.transaction():
            abatement_id = self.insert_audited(
                table="rent_abatements",
                values={
                    "lease_id": lease_id,
                    "start_date": start_date.isoformat(),
                    "end_date": end_date.isoformat(),
                    "percent_bp": percent_bp,
                    "reason": text,
                },
                actor=actor,
                occurred_at=occurred_at,
                entity="lease",
                entity_id=lease_id,
                action="abatement_recorded",
                details=details,
            )
        return self.get(abatement_id)

    def get(self, abatement_id: int) -> Abatement:
        rows = self._database.query("SELECT * FROM rent_abatements WHERE id = ?", (abatement_id,))
        return Abatement.from_row(require_row(rows[0] if rows else None, "abatement", abatement_id))

    def all(self, lease_id: int) -> list[Abatement]:
        rows = self._database.query(
            "SELECT * FROM rent_abatements WHERE lease_id = ? ORDER BY start_date",
            (lease_id,),
        )
        return [Abatement.from_row(row) for row in rows]

    def remove(self, abatement_id: int, *, actor: str, occurred_at: str) -> None:
        with self._database.transaction():
            abatement = self.get(abatement_id)
            self._database.execute("DELETE FROM rent_abatements WHERE id = ?", (abatement_id,))
            self._audit.record(
                actor=actor,
                occurred_at=occurred_at,
                entity="lease",
                entity_id=abatement.lease_id,
                action="abatement_removed",
                details={
                    "start_date": abatement.start_date.isoformat(),
                    "end_date": abatement.end_date.isoformat(),
                    "percent_bp": abatement.percent_bp,
                },
            )
