# Dosya Yolu: REPO_ROOT/tools/nemotron_goal_plan_bridge.py
# Amac: Nemotron onerilerini mevcut GoalPlanService dogrulamasina baglar
# Modul - Python Tool
# Version: 0.1.0
# Aciklama: Salt proposal; plan kaydi, authority grant veya dispatch yok
# Bagimli Oldugu Katman: Tool | Service

from collections.abc import Callable
from typing import Protocol

from services.goal_plan_contracts import GoalPlanRequest, GoalPlanStepRequest
from tools.aura_goal_proposal import AURA_CAPABILITY, AURA_RESOURCE

ERROR_APPROVAL = "NEMOTRON_BRIDGE_APPROVAL_REQUIRED"
ERROR_DISABLED = "NEMOTRON_BRIDGE_DISABLED"
ERROR_PROPOSAL = "NEMOTRON_BRIDGE_PROPOSAL_MISMATCH"


class ProposalProvider(Protocol):
    def propose(self, goal_id: str) -> GoalPlanRequest: ...


class NemotronGoalPlanBridge:
    def __init__(self, validate: Callable[[GoalPlanRequest], None],
                 build_provider: Callable[[str], ProposalProvider | None]) -> None:
        self._validate = validate
        self._build_provider = build_provider

    # @dev-id NOVA10-NEMOTRON-BRIDGE-010
    # @purpose Validate the fixed pilot goal before and after provider inference.
    # @reason Revoked authority must not turn a late response into a usable plan.
    # @contract Trusted host only; caller still needs normal submission approval.
    def prepare(self, goal_id: str, *, approved_endpoint: str) -> GoalPlanRequest:
        if not isinstance(approved_endpoint, str) or not approved_endpoint.strip():
            raise PermissionError(ERROR_APPROVAL)
        if not isinstance(goal_id, str) or not goal_id.strip():
            raise ValueError(ERROR_PROPOSAL)
        expected = GoalPlanRequest(goal_id, (GoalPlanStepRequest(
            AURA_CAPABILITY, AURA_RESOURCE, "{}"),))
        self._validate(expected)
        provider = self._build_provider(approved_endpoint)
        if provider is None:
            raise RuntimeError(ERROR_DISABLED)
        result = provider.propose(goal_id)
        if result != expected:
            raise ValueError(ERROR_PROPOSAL)
        self._validate(result)
        return result
