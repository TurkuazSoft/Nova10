# Dosya Yolu: REPO_ROOT/services/project_memory_goal_guard.py
# Amac: Hafiza islemini kalici goal sahibi ve principal durumuna baglar
# Modul - Python Service
# Version: 0.1.0
# Aciklama: Salt okunur identity preflight; session veya consent grant degil
# Bagimli Oldugu Katman: Domain | Repository | Host

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime

from services.contracts import EnvelopeStatus, GoalAuthorityEnvelope, PrincipalStatus
from services.goal_contracts import GoalState
from services.project_memory import validate_id


@dataclass(frozen=True)
class MemoryGoalIdentity:
    goal_id: str
    principal_id: str = field(repr=False)
    principal_status: PrincipalStatus
    goal_state: GoalState
    authority_envelope_id: str | None
    authority: GoalAuthorityEnvelope | None = field(repr=False)


class MemoryGoalGuard:
    """Live durable owner check; never a login, project ACL, or disclosure grant."""
    def __init__(self, read_identity: Callable[[str], MemoryGoalIdentity | None],
                 now: Callable[[], datetime]):
        self._read = read_identity
        self._now = now

    # @dev-id NOVA10-PROJECTMEM-320
    # @purpose Require actual active principal and goal owner at each memory boundary.
    # @contract Read-only preflight; trusted session, membership and consent remain mandatory.
    def _allows(self, principal_id: str, goal_id: str, state: GoalState) -> bool:
        try:
            validate_id(principal_id)
            validate_id(goal_id)
            identity = self._read(goal_id)
            if (not isinstance(identity, MemoryGoalIdentity)
                    or identity.goal_id != goal_id or identity.principal_id != principal_id
                    or identity.principal_status is not PrincipalStatus.ACTIVE
                    or identity.goal_state is not state):
                return False
            if state is GoalState.COMPLETED:
                # Finalized evidence is independently revalidated by GoalMemoryCapture.
                return True
            grant = identity.authority
            now = self._now()
            return (isinstance(grant, GoalAuthorityEnvelope)
                    and grant.envelope_id == identity.authority_envelope_id
                    and grant.goal_id == goal_id and grant.principal_id == principal_id
                    and grant.status is EnvelopeStatus.ACTIVE
                    and isinstance(now, datetime) and now.utcoffset() is not None
                    and grant.issued_at.utcoffset() is not None
                    and grant.expires_at.utcoffset() is not None
                    and grant.issued_at <= now < grant.expires_at)
        except (ValueError, TypeError, OSError, OverflowError, AttributeError):
            return False

    def ready(self, principal_id: str, goal_id: str) -> bool:
        return self._allows(principal_id, goal_id, GoalState.READY)

    def completed(self, principal_id: str, goal_id: str) -> bool:
        return self._allows(principal_id, goal_id, GoalState.COMPLETED)
