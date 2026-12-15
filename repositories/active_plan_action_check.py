# Dosya Yolu: REPO_ROOT/repositories/active_plan_action_check.py
# Amac: Aktif goal plani ile durable action intent eslesmesini okumak
# Repo - Python
# Version: 0.1.0
# Aciklama: Caller transaction icinde unique plan ve tam step eslesmesi.
# Bagimli Oldugu Katman: Repository

import sqlite3
from enum import Enum


class PlanActionObservation(str, Enum):
    MISSING = "MISSING"
    AMBIGUOUS = "AMBIGUOUS"
    ENVELOPE_MISMATCH = "ENVELOPE_MISMATCH"
    STEP_MISSING = "STEP_MISSING"
    STEP_MISMATCH = "STEP_MISMATCH"
    MATCHED = "MATCHED"


# @dev-id NOVA10-ACTION-PLAN-001
# @purpose Read the exact persisted action and current plan in the caller's transaction.
# @contract No writes, no independent transaction, no execution grant.
def observe_active_plan_action(
    connection: sqlite3.Connection, action_id: str,
) -> PlanActionObservation:
    rows = connection.execute(
        """
        SELECT CASE WHEN p.authority_envelope_id = a.authority_envelope_id
                    THEN 1 ELSE 0 END AS envelope_matches,
               CASE WHEN s.plan_id IS NOT NULL THEN 1 ELSE 0 END AS step_present,
               CASE WHEN s.capability = a.capability AND s.resource = a.resource
                     AND s.risk_level = a.risk_level AND s.plugin_id = a.plugin_id
                     AND s.operation = a.operation AND s.payload_json = a.payload_json
                     AND s.delivery_mode = a.delivery_mode
                    THEN 1 ELSE 0 END AS step_matches
        FROM action_ledger AS a
        JOIN goal_execution_plans AS p ON p.goal_id = a.goal_id AND p.state = ?
        LEFT JOIN goal_execution_plan_steps AS s ON s.plan_id = p.plan_id
            AND s.sequence = a.sequence
        WHERE a.action_id = ?
        LIMIT 2
        """,
        ("ACTIVE", action_id),
    ).fetchall()
    if not rows:
        return PlanActionObservation.MISSING
    if len(rows) != 1:
        return PlanActionObservation.AMBIGUOUS
    envelope_matches, step_present, step_matches = rows[0]
    if envelope_matches != 1:
        return PlanActionObservation.ENVELOPE_MISMATCH
    if step_present != 1:
        return PlanActionObservation.STEP_MISSING
    if step_matches != 1:
        return PlanActionObservation.STEP_MISMATCH
    return PlanActionObservation.MATCHED
