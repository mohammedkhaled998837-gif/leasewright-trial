"""Apply scheduled handbacks and move-ins once, keeping manual discrepancies visible."""

from __future__ import annotations

from leasewright.db.connection import Database


def schedule(database: Database, unit_id: int, effective_on: str, stamp: str) -> None:
    """A tenant pays for the last day, and hands back the unit at its close."""
    database.execute(
        "INSERT INTO unit_transitions(unit_id,effective_on,target_status) "
        "SELECT ?,?,CASE WHEN EXISTS (SELECT 1 FROM tenancies WHERE unit_id=? "
        "AND ? BETWEEN start_date AND through_date AND terminated_on IS NOT ?) "
        "THEN 'occupied' ELSE 'vacant' END "
        "ON CONFLICT(unit_id,effective_on) DO UPDATE SET target_status=excluded.target_status, "
        "previous_status=NULL",
        (unit_id, effective_on, unit_id, effective_on, effective_on),
    )
    apply_due(database, stamp)


def apply_due(database: Database, stamp: str) -> None:
    """Apply only queued transitions, never a blanket repair of the unit register."""
    today = stamp[:10]
    if not database.scalar(
        "SELECT 1 FROM unit_transitions WHERE previous_status IS NULL AND effective_on<=? LIMIT 1",
        (today,),
    ):
        return
    with database.transaction():
        pending = database.query(
            "SELECT unit_id,effective_on FROM unit_transitions WHERE previous_status IS NULL "
            "AND effective_on<=? ORDER BY effective_on",
            (today,),
        )
        for change in pending:
            unit, day = change["unit_id"], change["effective_on"]
            database.execute(
                "UPDATE unit_transitions SET previous_status=(SELECT status FROM units WHERE id=?) "
                "WHERE unit_id=? AND effective_on=?",
                (unit, unit, day),
            )
            # A later lease may already hold the space when a handback is entered late.
            database.execute(
                "UPDATE units SET status=CASE WHEN EXISTS (SELECT 1 FROM tenancies t "
                "WHERE t.unit_id=units.id AND ? BETWEEN t.start_date AND t.through_date "
                "AND t.terminated_on IS NOT ?) THEN 'occupied' ELSE 'vacant' END, updated_at=? "
                "WHERE status IN ('occupied','vacant') AND id=?",
                (today, today, stamp, unit),
            )
