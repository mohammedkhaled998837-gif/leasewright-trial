"""Units: the lettable spaces inside a property, and what they are worth.

A unit carries its area, its status and the market rent the portfolio compares
its contracted rent against. It sits beside the property rather than inside it so
a rent roll reads from one place.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from leasewright.errors import UnusableInput
from leasewright.models.enums import UnitStatus
from leasewright.models.portfolio import Unit
from leasewright.store.base import (
    apply_updates,
    as_int,
    as_optional_text,
    as_text,
    paginate,
    require_row,
)
from leasewright.store.leases import LEASE_ORDER_COLUMNS  # noqa: F401 - re-exported for callers
from leasewright.store.portfolio import PropertyStore
from leasewright.store.sql_safety import checked_column, like_pattern
from leasewright.wiring import AuditedComponent

UNIT_ORDER_COLUMNS = ("code", "area_milli_sqm", "market_rent_cents", "status")


class UnitStore(AuditedComponent):
    def create(
        self,
        *,
        actor: str,
        occurred_at: str,
        property_id: int,
        code: str,
        area_milli_sqm: int,
        market_rent_cents: int,
        name: str | None = None,
        floor: str | None = None,
        status: UnitStatus | str = UnitStatus.VACANT,
    ) -> Unit:
        if area_milli_sqm <= 0:
            raise UnusableInput("a unit needs a positive area", field="area_milli_sqm")
        if market_rent_cents < 0:
            raise UnusableInput("market rent must not be negative", field="market_rent_cents")
        with self._database.transaction():
            PropertyStore(self._database, self._audit).get(property_id)
            unit_id = self.insert_audited(
                table="units",
                values={
                    "property_id": property_id,
                    "code": as_text(code),
                    "name": as_optional_text(name),
                    "floor": as_optional_text(floor),
                    "area_milli_sqm": area_milli_sqm,
                    "status": UnitStatus.coerce(status, field="status").value,
                    "market_rent_cents": market_rent_cents,
                    "created_at": occurred_at,
                    "updated_at": occurred_at,
                },
                actor=actor,
                occurred_at=occurred_at,
                entity="unit",
                action="unit.create",
                details={"property_id": property_id, "code": code},
            )
        return self.get(unit_id)

    def get(self, unit_id: int) -> Unit:
        row = self._database.query_one("SELECT * FROM units WHERE id = ?", (unit_id,))
        return Unit.from_row(require_row(row, "unit", unit_id))

    def by_code(self, property_id: int, code: str) -> Unit:
        row = self._database.query_one(
            "SELECT * FROM units WHERE property_id = ? AND code = ?", (property_id, code)
        )
        return Unit.from_row(require_row(row, "unit", code))

    def update(
        self, unit_id: int, changes: Mapping[str, Any], *, actor: str, occurred_at: str
    ) -> Unit:
        coercers = {
            "code": as_text,
            "name": as_optional_text,
            "floor": as_optional_text,
            "area_milli_sqm": as_int,
            "status": lambda value: UnitStatus.parse(str(value), field="status").value,
            "market_rent_cents": as_int,
        }
        with self._database.transaction():
            unit = self.get(unit_id)
            if "area_milli_sqm" in changes and as_int(changes["area_milli_sqm"]) <= 0:
                # Creation refuses a unit with no area, and the update path used to let the column
                # check answer instead, which names a constraint rather than a measurement.
                raise UnusableInput(
                    f"a unit needs a positive area, so {unit.code} cannot take "
                    f"{changes['area_milli_sqm']}",
                    field="area_milli_sqm",
                )
            if "market_rent_cents" in changes and as_int(changes["market_rent_cents"]) < 0:
                raise UnusableInput(
                    f"a market rent must not be negative, so {unit.code} cannot take "
                    f"{changes['market_rent_cents']} cents",
                    field="market_rent_cents",
                )
            apply_updates(
                self._database,
                table="units",
                entity="unit",
                entity_id=unit_id,
                changes=changes,
                coercers=coercers,
                stamp=occurred_at,
            )
            self._audit.record(
                actor=actor,
                action="unit.update",
                entity="unit",
                entity_id=unit_id,
                occurred_at=occurred_at,
                details={"fields": sorted(changes)},
            )
        return self.get(unit_id)

    def all(
        self,
        *,
        property_id: int | None = None,
        status: UnitStatus | None = None,
        order_by: str = "code",
        limit: int = 100,
        offset: int = 0,
    ) -> list[Unit]:
        limit, offset = paginate(limit, offset)
        column = checked_column(order_by, UNIT_ORDER_COLUMNS, field="order_by")
        rows = self._database.query(
            "SELECT * FROM units WHERE (? IS NULL OR property_id = ?) "  # noqa: S608
            "AND (? IS NULL OR status = ?) "
            f"ORDER BY {column} LIMIT ? OFFSET ?",
            (
                property_id,
                property_id,
                status.value if status else None,
                status.value if status else None,
                limit,
                offset,
            ),
        )
        return [Unit.from_row(row) for row in rows]

    def search(self, term: str, *, limit: int = 50) -> list[Unit]:
        limit, _ = paginate(limit, 0)
        rows = self._database.query(
            "SELECT * FROM units WHERE code LIKE ? ESCAPE '\\' ORDER BY code LIMIT ?",
            (like_pattern(term), limit),
        )
        return [Unit.from_row(row) for row in rows]
