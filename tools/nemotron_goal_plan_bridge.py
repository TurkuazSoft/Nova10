# Dosya Yolu: REPO_ROOT/tools/nemotron_goal_plan_bridge.py
# Amac: Nemotron onerilerini mevcut GoalPlanService dogrulamasina baglar
# Modul - Python Tool
# Version: 0.2.0
# Aciklama: Salt proposal; plan kaydi, authority grant veya dispatch yok
# Bagimli Oldugu Katman: Tool | Service

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Protocol

from services.goal_plan_contracts import GoalPlanRequest, GoalPlanStepRequest
from services.project_memory_host import (HostMemoryScope, MemoryContextBridge,
                                          NativeDisclosureCandidate, PreparedMemoryContext)
from tools.nemotron_goal_provider import NemotronGoalProvider
from tools.aura_goal_proposal import AURA_CAPABILITY, AURA_RESOURCE

ERROR_APPROVAL = "NEMOTRON_BRIDGE_APPROVAL_REQUIRED"
ERROR_DISABLED = "NEMOTRON_BRIDGE_DISABLED"
ERROR_PROPOSAL = "NEMOTRON_BRIDGE_PROPOSAL_MISMATCH"
ERROR_MEMORY = "NEMOTRON_BRIDGE_MEMORY_DENIED"


@dataclass(frozen=True)
class MemoryPlanContext:
    scope: HostMemoryScope = field(repr=False)
    prepared: PreparedMemoryContext = field(repr=False)
    token_budget: int


class ProposalProvider(Protocol):
    def propose(self, goal_id: str) -> GoalPlanRequest: ...


class NemotronGoalPlanBridge:
    def __init__(self, validate: Callable[[GoalPlanRequest], None],
                 build_provider: Callable[[str], ProposalProvider | None], *,
                 memory_context: MemoryContextBridge | None = None,
                 assess_disclosure: Callable[[NativeDisclosureCandidate], bool] | None = None) -> None:
        self._validate = validate
        self._build_provider = build_provider
        self._memory_context, self._assess_disclosure = memory_context, assess_disclosure

    # @dev-id NOVA10-NEMOTRON-BRIDGE-010
    # @purpose Validate the fixed pilot goal before and after provider inference.
    # @reason Revoked authority must not turn a late response into a usable plan.
    # @contract Trusted host only; caller still needs normal submission approval.
    def prepare(self, goal_id: str, *, approved_endpoint: str,
                memory: MemoryPlanContext | None = None) -> GoalPlanRequest:
        if not isinstance(approved_endpoint, str) or not approved_endpoint.strip():
            raise PermissionError(ERROR_APPROVAL)
        if not isinstance(goal_id, str) or not goal_id.strip():
            raise ValueError(ERROR_PROPOSAL)
        expected = GoalPlanRequest(goal_id, (GoalPlanStepRequest(
            AURA_CAPABILITY, AURA_RESOURCE, "{}"),))
        self._validate(expected)
        candidate = None
        if memory is not None:
            if (not isinstance(memory, MemoryPlanContext) or not isinstance(memory.scope, HostMemoryScope)
                    or memory.scope.goal_id != goal_id
                    or self._memory_context is None or not callable(self._assess_disclosure)):
                raise PermissionError(ERROR_MEMORY)
            candidate = self._memory_context.disclosure_candidate(
                memory.scope, memory.prepared, token_budget=memory.token_budget)
            if (not isinstance(candidate, NativeDisclosureCandidate)
                    or self._assess_disclosure(candidate) is not True):
                raise PermissionError(ERROR_MEMORY)
        provider = self._build_provider(approved_endpoint)
        if provider is None:
            raise RuntimeError(ERROR_DISABLED)
        if candidate is None:
            result = provider.propose(goal_id)
        else:
            if (not isinstance(provider, NemotronGoalProvider)
                    or provider.memory_target_sha256 != candidate.target_sha256):
                raise PermissionError(ERROR_MEMORY)

            # Revalidate current goal, exact context and independently assessed native policy
            # immediately before the provider's single transport call.
            def reauthorize(bound):
                self._validate(expected)
                current = self._memory_context.disclosure_candidate(
                    memory.scope, memory.prepared, token_budget=memory.token_budget)
                return (bound == candidate == current
                        and self._assess_disclosure(current) is True)

            result = provider.propose_with_memory(
                goal_id, memory.prepared.draft.payload_json, candidate, authorize=reauthorize)
            if not reauthorize(candidate):
                raise PermissionError(ERROR_MEMORY)
        if result != expected:
            raise ValueError(ERROR_PROPOSAL)
        self._validate(result)
        return result
