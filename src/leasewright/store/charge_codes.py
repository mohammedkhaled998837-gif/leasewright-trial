"""Charge codes: what an invoice line is for, and how it behaves.

A charge code carries the tax treatment and the allocation basis, so a line
never has to repeat either. They are seeded once and then read by every billing
path, which is why they live apart from the portfolio records.
"""

from __future__ import annotations

from leasewright.errors import UnusableInput
from leasewright.models.enums import AllocationBasis, ChargeKind
from leasewright.models.portfolio import ChargeCode
from leasewright.store.base import as_bool, as_text, require_row
from leasewright.wiring import AuditedComponent


class ChargeCodeStore(AuditedComponent):
    def create(
        self,
        *,
        actor: str,
        occurred_at: str,
        code: str,
        name: str,
        kind: ChargeKind | str,
        allocation_basis: AllocationBasis | str = AllocationBasis.AREA,
        taxable: bool = False,
    ) -> ChargeCode:
        with self._database.transaction():
            code_id = self._database.insert(
                "INSERT INTO charge_codes (code, name, kind, taxable, allocation_basis, "
                "created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (
                    as_text(code),
                    as_text(name),
                    ChargeKind.coerce(kind, field="kind").value,
                    as_bool(taxable),
                    AllocationBasis.coerce(allocation_basis, field="allocation_basis").value,
                    occurred_at,
                ),
            )
            self._audit.record(
                actor=actor,
                action="charge_code.create",
                entity="charge_code",
                entity_id=code_id,
                occurred_at=occurred_at,
                details={"code": code, "kind": ChargeKind.coerce(kind, field="kind").value},
            )
        return self.get(code_id)

    def update(
        self,
        *,
        actor: str,
        occurred_at: str,
        code: str,
        name: str | None = None,
        taxable: bool | None = None,
        allocation_basis: AllocationBasis | str | None = None,
    ) -> ChargeCode:
        """Change what a code says, keeping the code itself and every line already posted to it.

        A code's code is the handle invoices, imports and reports are written against, so renaming
        it would break every saved sheet; the name, the tax flag and the allocation basis are the
        parts that change. Nothing is rewritten retrospectively: the tax flag applies to the lines
        billed from now on, which is why the audit records what each field was before.
        """
        record = self.by_code(code)
        changes: dict[str, object] = {}
        if name is not None:
            changes["name"] = as_text(name)
        if taxable is not None:
            changes["taxable"] = as_bool(taxable)
        if allocation_basis is not None:
            changes["allocation_basis"] = AllocationBasis.coerce(
                allocation_basis, field="allocation_basis"
            ).value
        if not changes:
            raise UnusableInput("a change needs at least one field to set", field="name")
        assignments = ", ".join(f"{column} = ?" for column in changes)
        with self._database.transaction():
            self._database.execute(
                f"UPDATE charge_codes SET {assignments} WHERE id = ?",  # noqa: S608
                (*changes.values(), record.id),
            )
            self._audit.record(
                actor=actor,
                action="charge_code.update",
                entity="charge_code",
                entity_id=record.id,
                occurred_at=occurred_at,
                details={
                    "code": code,
                    "before": {
                        "name": record.name,
                        "taxable": record.taxable,
                        "allocation_basis": record.allocation_basis.value,
                    },
                    "after": {column: str(value) for column, value in changes.items()},
                },
            )
        return self.get(record.id)

    def get(self, code_id: int) -> ChargeCode:
        row = self._database.query_one("SELECT * FROM charge_codes WHERE id = ?", (code_id,))
        return ChargeCode.from_row(require_row(row, "charge_code", code_id))

    def by_code(self, code: str) -> ChargeCode:
        row = self._database.query_one("SELECT * FROM charge_codes WHERE code = ?", (code,))
        return ChargeCode.from_row(require_row(row, "charge_code", code))

    def all(self) -> list[ChargeCode]:
        rows = self._database.query("SELECT * FROM charge_codes ORDER BY code")
        return [ChargeCode.from_row(row) for row in rows]
