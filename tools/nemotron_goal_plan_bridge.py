# Dosya Yolu: REPO_ROOT/tools/nemotron_goal_plan_bridge.py
# Amac: Nemotron onerilerini mevcut GoalPlanService dogrulamasina baglar
# Modul - Python Tool
# Version: 0.8.0
# Aciklama: Salt proposal; plan kaydi, authority grant veya dispatch yok
# Bagimli Oldugu Katman: Tool | Service

from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import Protocol

from services.goal_plan_contracts import GoalPlanRequest, GoalPlanStepRequest
from services.project_memory_consent import (MemoryConsentPreview, MemoryConsentReceipt,
                                             MemoryConsentService, nemotron_target_digest)
from services.project_memory_host import (HostMemoryScope, MemoryContextBridge,
                                          NativeDisclosureCandidate, PreparedMemoryContext)
from services.project_memory_retrieval import SearchRequest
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
                 memory_consent: MemoryConsentService | None = None,
                 read_memory_target: Callable[[str], tuple[str, str] | None] | None = None) -> None:
        self._validate = validate
        self._build_provider = build_provider
        self._memory_context, self._disclosure_gate = memory_context, disclosure_gate
        self._authorize_memory_goal = authorize_memory_goal
        self._authorize_memory_membership = authorize_memory_membership
        self._memory_consent = memory_consent
        self._read_memory_target = read_memory_target

    # @dev-id NOVA10-PROJECTMEM-360
    # @contract Trusted host prepares a target-bound draft; not a grant, no
    # provider construction, consent, credential lookup or native dispatch.
    def prepare_memory_context(self, scope: HostMemoryScope, request: SearchRequest, *,
                               approved_endpoint: str, token_budget: int) -> MemoryPlanContext:
        if (not isinstance(scope, HostMemoryScope) or scope.target_id != "nemotron"
                or scope.target_sha256 is not None or scope.principal_id is None
                or scope.session_id is None or scope.goal_id is None
                or scope.membership_revision is None or self._memory_context is None
                or not isinstance(self._memory_consent, MemoryConsentService)
                or not callable(self._read_memory_target)
                or not callable(self._authorize_memory_membership)
                or not callable(self._authorize_memory_goal)):
            raise PermissionError(ERROR_MEMORY)
        if type(approved_endpoint) is not str or not approved_endpoint.strip():
            raise PermissionError(ERROR_APPROVAL)
        if not isinstance(request, SearchRequest) or request.include_unverified:
            raise ValueError(ERROR_MEMORY)

        expected = GoalPlanRequest(scope.goal_id, (GoalPlanStepRequest(
            AURA_CAPABILITY, AURA_RESOURCE, "{}"),))

        def current_target():
            if (not self._memory_consent.authenticate_session(scope.principal_id, scope.session_id)
                    or self._authorize_memory_membership(scope.project_id, scope.principal_id,
                                                         scope.membership_revision) is not True
                    or self._authorize_memory_goal(scope.principal_id, scope.goal_id) is not True):
                raise PermissionError(ERROR_MEMORY)
            self._validate(expected)
            target = self._read_memory_target(approved_endpoint)
            if target is None:
                raise RuntimeError(ERROR_DISABLED)
            if type(target) is not tuple or len(target) != 2 or target[0] != approved_endpoint:
                raise PermissionError(ERROR_APPROVAL)
            return nemotron_target_digest(*target)

        digest = current_target()
        bound_scope = replace(scope, target_sha256=digest)
        prepared = self._memory_context.prepare(bound_scope, request, token_budget=token_budget)
        # Reject empty context explicitly; the host may separately choose the
        # existing no-memory path. A changed destination requires a new draft.
        if current_target() != digest:
            raise PermissionError(ERROR_MEMORY)
        self._memory_context.disclosure_candidate(bound_scope, prepared, token_budget=token_budget)
        return MemoryPlanContext(bound_scope, prepared, token_budget)

    # @dev-id NOVA10-PROJECTMEM-350
    # @purpose Host-only review of the same goal/context before native send admission.
    # @contract No live transport, credential access, or native grant.
    def review_memory(self, goal_id: str, *, approved_endpoint: str,
                      memory: MemoryPlanContext) -> MemoryConsentReceipt:
        if not isinstance(approved_endpoint, str) or not approved_endpoint.strip():
            raise PermissionError(ERROR_APPROVAL)
        if (not isinstance(memory, MemoryPlanContext) or not isinstance(memory.scope, HostMemoryScope)
                or memory.scope.goal_id != goal_id or memory.scope.principal_id is None
                or memory.scope.session_id is None or memory.scope.membership_revision is None
                or not isinstance(self._memory_consent, MemoryConsentService)
                or self._memory_context is None or not callable(self._read_memory_target)
                or not callable(self._authorize_memory_membership)
                or not callable(self._authorize_memory_goal)):
            raise PermissionError(ERROR_MEMORY)
        scope = memory.scope
        expected = GoalPlanRequest(goal_id, (GoalPlanStepRequest(
            AURA_CAPABILITY, AURA_RESOURCE, "{}"),))

        def preview_current():
            if (not self._memory_consent.authenticate_session(scope.principal_id, scope.session_id)
                    or self._authorize_memory_membership(scope.project_id, scope.principal_id,
                                                         scope.membership_revision) is not True
                    or self._authorize_memory_goal(scope.principal_id, goal_id) is not True):
                raise PermissionError(ERROR_MEMORY)
            self._validate(expected)
            target = self._read_memory_target(approved_endpoint)
            if target is None:
                raise RuntimeError(ERROR_DISABLED)
            endpoint, model = target
            if endpoint != approved_endpoint:
                raise PermissionError(ERROR_APPROVAL)
            candidate = self._memory_context.disclosure_candidate(
                scope, memory.prepared, token_budget=memory.token_budget)
            return MemoryConsentPreview(candidate, memory.prepared.draft.payload_json, endpoint, model)

        preview = preview_current()
        return self._memory_consent.confirm(
            preview, revalidate=lambda: preview_current() == preview)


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
