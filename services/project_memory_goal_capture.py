# Dosya Yolu: REPO_ROOT/services/project_memory_goal_capture.py
# Amac: Kalici tamamlanmis goal kanitini hafiza admission akisana baglamak
# Service - Python
# Version: 0.2.0
# Aciklama: Host kapsamli, minimum olay metni, tekrarsiz kayit ve default deny
# Bagimli Oldugu Katman: Service | Repository

import re
from collections.abc import Callable
from dataclasses import dataclass, field

from services.goal_completion_contracts import FinalizedGoalEvidence
from services.project_memory import Evidence, Kind, validate_id, validate_revision
from services.project_memory_proposals import (
    AdmittedMemory, MemoryProposal, MemoryProposalAdmission, ProposalRepository,
    ProposalScope, SourceKind,
)


@dataclass(frozen=True)
class GoalCaptureScope:
    project_id: str
    request_id: str
    principal_id: str = field(repr=False)
    goal_id: str
    membership_revision: int | None = None

    def __post_init__(self):
        for value in (self.project_id, self.request_id, self.principal_id, self.goal_id):
            validate_id(value)
        if self.membership_revision is not None:
            validate_revision(self.membership_revision)


@dataclass(frozen=True)
class GoalCapturePolicy:
    """Trusted host callbacks, never constructed from model/HTTP input."""

    authorize: Callable[[GoalCaptureScope], bool] = field(repr=False)
    authorize_storage: Callable[[GoalCaptureScope, MemoryProposal], bool] = field(repr=False)

    def __post_init__(self):
        if not callable(self.authorize) or not callable(self.authorize_storage):
            raise ValueError('PROJECT_MEMORY_GOAL_CAPTURE_POLICY_INVALID')


class GoalMemoryCapture:
    def __init__(self, repository: ProposalRepository,
                 read_finalized_evidence: Callable[[str], FinalizedGoalEvidence | None],
                 *, policy: GoalCapturePolicy | None = None):
        self._repo = repository
        self._read = read_finalized_evidence
        self._policy = policy

    def _check(self, scope):
        if (not isinstance(scope, GoalCaptureScope)
                or not isinstance(self._policy, GoalCapturePolicy)
                or self._policy.authorize(scope) is not True):
            raise PermissionError('PROJECT_MEMORY_GOAL_CAPTURE_DENIED')

    def _current(self, scope):
        self._check(scope)
        event = self._read(scope.goal_id)
        if event is None:
            return None
        if (not isinstance(event, FinalizedGoalEvidence)
                or event.goal_id != scope.goal_id
                or event.principal_id != scope.principal_id):
            raise PermissionError('PROJECT_MEMORY_GOAL_CAPTURE_SOURCE_DENIED')
        for value in (event.plan_id, event.authority_envelope_id, event.assignment_id):
            validate_id(value)
        if type(event.plan_checksum) is not str or not re.fullmatch(r'[0-9a-f]{64}', event.plan_checksum):
            raise ValueError('PROJECT_MEMORY_GOAL_CAPTURE_EVIDENCE_INVALID')
        validate_revision(event.goal_revision)
        validate_revision(event.completion_revision)
        self._check(scope)
        return event

    # @dev-id NOVA10-PROJECTMEM-270
    # @purpose Admit deterministic metadata only from a durable completed application goal.
    # @reason Model text, raw outputs and goal titles cannot become verified memory.
    def capture(self, scope: GoalCaptureScope) -> AdmittedMemory | None:
        current = self._current(scope)
        if current is None:
            return None
        proposal_scope = ProposalScope(scope.project_id, scope.request_id,
                                       SourceKind.TASK_RESULT, scope.goal_id)
        proposal = MemoryProposal(
            proposal_scope, Kind.TASK,
            f'NOVA10 goal {scope.goal_id} reached COMPLETED with a durable completion receipt.',
        )

        def allowed(candidate_scope):
            return candidate_scope == proposal_scope and self._policy.authorize(scope) is True

        def storage(candidate):
            return candidate == proposal and self._policy.authorize_storage(scope, candidate) is True

        def verified(candidate):
            return candidate == proposal and self._current(scope) == current

        admission = MemoryProposalAdmission(
            self._repo, authorize_scope=allowed, authorize_storage=storage,
            user_approved=lambda _: False, verify_event=verified, enabled=True,
        )
        return admission.accept(proposal_scope, proposal, evidence=Evidence.VERIFIED_EVENT)
