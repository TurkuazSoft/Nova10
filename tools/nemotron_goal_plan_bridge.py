# Dosya Yolu: REPO_ROOT/tools/nemotron_goal_plan_bridge.py
# Amac: Nemotron onerilerini mevcut GoalPlanService dogrulamasina baglar
# Modul - Python Tool
# Version: 0.6.0
# Aciklama: Salt proposal; plan kaydi, authority grant veya dispatch yok
# Bagimli Oldugu Katman: Tool | Service

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Protocol

from services.goal_plan_contracts import GoalPlanRequest, GoalPlanStepRequest
from services.project_memory_consent import MemoryConsentService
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


class MemoryDisclosureGate(Protocol):
    """Trusted native adapter contract; each phase has separate semantics."""
    def preflight(self, candidate: NativeDisclosureCandidate) -> bool: ...
    def begin(self, candidate: NativeDisclosureCandidate) -> bool: ...
    def finish(self, candidate: NativeDisclosureCandidate) -> bool: ...
    def revoke(self, candidate: NativeDisclosureCandidate) -> None: ...


class NemotronGoalPlanBridge:
    def __init__(self, validate: Callable[[GoalPlanRequest], None],
                 build_provider: Callable[[str], ProposalProvider | None], *,
                 memory_context: MemoryContextBridge | None = None,
                 disclosure_gate: MemoryDisclosureGate | None = None,
                 authorize_memory_goal: Callable[[str, str], bool] | None = None,
                 authorize_memory_membership: Callable[[str, str, int], bool] | None = None,
                 memory_consent: MemoryConsentService | None = None) -> None:
        self._validate = validate
        self._build_provider = build_provider
        self._memory_context, self._disclosure_gate = memory_context, disclosure_gate
        self._authorize_memory_goal = authorize_memory_goal
        self._authorize_memory_membership = authorize_memory_membership
        self._memory_consent = memory_consent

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
                    or memory.scope.goal_id != goal_id or memory.scope.principal_id is None
                    or memory.scope.membership_revision is None
                    or not callable(self._authorize_memory_membership)
                    or self._authorize_memory_membership(memory.scope.project_id, memory.scope.principal_id,
                                                         memory.scope.membership_revision) is not True
                    or not callable(self._authorize_memory_goal)
                    or self._authorize_memory_goal(memory.scope.principal_id, goal_id) is not True
                    or self._memory_context is None or self._disclosure_gate is None
                    or self._memory_consent is None
                    or not all(callable(getattr(self._memory_consent, name, None))
                               for name in ("preflight", "begin", "finish", "revoke"))
                    or not all(callable(getattr(self._disclosure_gate, name, None))
                               for name in ("preflight", "begin", "finish", "revoke"))):
                raise PermissionError(ERROR_MEMORY)
            candidate = self._memory_context.disclosure_candidate(
                memory.scope, memory.prepared, token_budget=memory.token_budget)
            if (not isinstance(candidate, NativeDisclosureCandidate)
                    or candidate.membership_revision != memory.scope.membership_revision
                    or self._memory_consent.preflight(candidate) is not True
                    or self._disclosure_gate.preflight(candidate) is not True):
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

            gate = self._disclosure_gate
            consent = self._memory_consent
            attempted = False
            finished = False

            def current_binding(bound):
                self._validate(expected)
                if (self._authorize_memory_membership(candidate.project_id, candidate.principal_id,
                                                      candidate.membership_revision) is not True
                        or self._authorize_memory_goal(candidate.principal_id, goal_id) is not True):
                    return False
                current = self._memory_context.disclosure_candidate(
                    memory.scope, memory.prepared, token_budget=memory.token_budget)
                return bound == candidate == current

            # Consume only immediately before the transport, never at preflight.
            def begin(bound):
                nonlocal attempted
                if attempted or not current_binding(bound):
                    return False
                attempted = True
                return consent.begin(bound) is True and gate.begin(bound) is True

            try:
                result = provider.propose_with_memory(
                    goal_id, memory.prepared.draft.payload_json, candidate, authorize=begin)
                if (not attempted or result != expected or not current_binding(candidate)
                        or gate.finish(candidate) is not True
                        or consent.finish(candidate) is not True):
                    raise PermissionError(ERROR_MEMORY)
                finished = True
            finally:
                # If transport, decoding, policy, or validation fails after the
                # send attempt, burn the grant; never automatically retry.
                if attempted and not finished:
                    try:
                        consent.revoke(candidate)
                    finally:
                        gate.revoke(candidate)
        if result != expected:
            raise ValueError(ERROR_PROPOSAL)
        self._validate(result)
        return result
