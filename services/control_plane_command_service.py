# 📄 Dosya Yolu: /nova9/services/control_plane_command_service.py
# 📌 Amac: Local Control Plane authenticated POST komutlarini durable request-id idempotency ile yonetmek
# 📌 Service - Python
# Version: 1.22.0
# Aciklama: Worker, scheduler, admission, plan, execution-safe goal control ve semantic milestone create/verify mutationlarini durable request-id ile calistirir.

# Bagimli Oldugu Katman: Service

import json
import threading
from dataclasses import replace
from urllib.parse import unquote, urlsplit

from repositories.control_plane_command_repository import (
    ControlPlaneCommandRepository,
)
from services.control_plane_command_contracts import (
    ControlPlaneCommandOperation,
    ControlPlaneCommandReceipt,
    ControlPlaneCommandRecord,
    ControlPlaneCommandState,
)
from services.control_plane_contracts import (
    ControlPlaneError,
    ControlPlaneHttp,
    ControlPlaneRequest,
    ControlPlaneResult,
    ControlPlaneResultKind,
    ControlPlaneRoute,
    ControlPlaneStatus,
)
from services.control_plane_request_policy_service import (
    ControlPlaneRequestPolicyService,
)
from services.goal_admission_contracts import (
    GoalAdmissionField,
    GoalAdmissionRequest,
)
from services.goal_admission_service import GoalAdmissionService
from services.goal_contracts import GoalState
from services.goal_control_service import (
    GoalControlService,
)
from services.goal_plan_action_materializer_service import (
    GoalPlanActionMaterializerService,
)
from services.goal_plan_contracts import (
    GoalPlanField,
    GoalPlanRequest,
    GoalPlanStepRequest,
)
from services.goal_plan_service import GoalPlanService
from services.goal_registry_service import GoalRegistryService
from services.milestone_verification_service import (
    MilestoneVerificationService,
)
from services.semantic_milestone_command_contracts import (
    SemanticMilestoneCommandField,
)
from services.semantic_milestone_contracts import (
    MilestoneVerificationOutcome,
)
from services.semantic_milestone_service import (
    SemanticMilestoneService,
)
from services.resource_scheduler_service import (
    ResourceSchedulerService,
)
from services.runtime_contracts import WorkerState
from services.runtime_supervisor_service import (
    RuntimeSupervisorService,
)
from services.scheduler_contracts import SchedulingState
from tools.checksum_tool import ChecksumTool
from tools.id_generator import IdGenerator
from tools.system_clock import SystemClock


class ControlPlaneCommandService:
    ERROR_REQUEST_ID_REQUIRED = (
        ControlPlaneError.REQUEST_ID_REQUIRED
    )
    ERROR_REQUEST_ID_CONFLICT = (
        ControlPlaneError.REQUEST_ID_CONFLICT
    )
    ERROR_JSON_INVALID = ControlPlaneError.JSON_INVALID
    ERROR_CONTENT_TYPE_INVALID = (
        ControlPlaneError.CONTENT_TYPE_INVALID
    )
    ERROR_CONCURRENT_UPDATE = (
        ControlPlaneError.COMMAND_CONCURRENT_UPDATE
    )

    NOT_FOUND_CODES = frozenset(
        {
            RuntimeSupervisorService.ERROR_WORKER_NOT_FOUND,
            ResourceSchedulerService.ERROR_REQUEST_NOT_FOUND,
            GoalRegistryService.ERROR_GOAL_NOT_FOUND,
            SemanticMilestoneService.ERROR_MILESTONE_NOT_FOUND,
        }
    )

    CONFLICT_CODES = frozenset(
        {
            RuntimeSupervisorService.ERROR_INVALID_WORKER_STATE,
            RuntimeSupervisorService.ERROR_WORKER_QUARANTINED,
            RuntimeSupervisorService.ERROR_RESTART_BACKOFF,
            ResourceSchedulerService.ERROR_REQUEST_STATE,
            GoalRegistryService.ERROR_INVALID_TRANSITION,
            GoalRegistryService.ERROR_TERMINAL_GOAL,
            GoalAdmissionService.ERROR_CONFLICT,
            GoalPlanService.ERROR_PLAN_CONFLICT,
            GoalControlService.ERROR_TARGET_NOT_ALLOWED,
            GoalControlService.ERROR_RESUME_STATE,
            GoalControlService.ERROR_CANCELLATION_UNSAFE,
            SemanticMilestoneService.ERROR_GOAL_TERMINAL,
            SemanticMilestoneService.ERROR_PLAN_NOT_FOUND,
            SemanticMilestoneService.ERROR_PLAN_AUTHORITY_MISMATCH,
            MilestoneVerificationService.ERROR_PLAN_CHANGED,
            MilestoneVerificationService.ERROR_DEPENDENCY_NOT_PASSED,
            MilestoneVerificationService.ERROR_EXECUTION_INCOMPLETE,
            MilestoneVerificationService.ERROR_FINALIZED,
        }
    )

    def __init__(
        self,
        repository: ControlPlaneCommandRepository,
        policy_service: ControlPlaneRequestPolicyService,
        runtime_service: RuntimeSupervisorService,
        scheduler_service: ResourceSchedulerService,
        goal_service: GoalRegistryService,
        goal_admission_service: GoalAdmissionService,
        goal_plan_service: GoalPlanService,
        goal_plan_action_materializer: GoalPlanActionMaterializerService,
        checksum_tool: ChecksumTool,
        id_generator: IdGenerator,
        clock: SystemClock,
        goal_control_service: GoalControlService,
        semantic_milestone_service: SemanticMilestoneService,
        milestone_verification_service: MilestoneVerificationService,
    ) -> None:
        self._repository = repository
        self._policy_service = policy_service
        self._runtime_service = runtime_service
        self._scheduler_service = scheduler_service
        self._goal_service = goal_service
        self._goal_admission_service = (
            goal_admission_service
        )
        self._goal_plan_service = goal_plan_service
        self._goal_plan_action_materializer = (
            goal_plan_action_materializer
        )
        self._goal_control_service = (
            goal_control_service
        )
        self._semantic_milestone_service = (
            semantic_milestone_service
        )
        self._milestone_verification_service = (
            milestone_verification_service
        )
        self._checksum_tool = checksum_tool
        self._id_generator = id_generator
        self._clock = clock
        self._command_lock = threading.Lock()

    def handle(
        self,
        request: ControlPlaneRequest,
    ) -> ControlPlaneResult:
        policy_error = self._policy_service.validate(
            request
        )
        if policy_error is not None:
            return policy_error

        if request.method != ControlPlaneHttp.METHOD_POST:
            return self._error(
                request,
                ControlPlaneStatus.METHOD_NOT_ALLOWED,
                ControlPlaneError.METHOD_NOT_ALLOWED,
            )

        client_request_id = request.headers.get(
            ControlPlaneHttp.HEADER_REQUEST_ID
        )
        if (
            not isinstance(client_request_id, str)
            or not client_request_id
            or client_request_id != request.request_id
        ):
            return self._error(
                request,
                ControlPlaneStatus.BAD_REQUEST,
                self.ERROR_REQUEST_ID_REQUIRED,
            )

        parsed = urlsplit(request.path)
        if parsed.query or parsed.fragment:
            return self._error(
                request,
                ControlPlaneStatus.NOT_FOUND,
                ControlPlaneError.ROUTE_NOT_FOUND,
            )

        try:
            command = self._parse_command(
                request,
                parsed.path,
            )
        except ValueError as exc:
            code = (
                str(exc)
                or ControlPlaneError.ROUTE_NOT_FOUND
            )
            status = (
                ControlPlaneStatus.UNSUPPORTED_MEDIA_TYPE
                if code == self.ERROR_CONTENT_TYPE_INVALID
                else ControlPlaneStatus.BAD_REQUEST
            )
            return self._error(
                request,
                status,
                code,
            )

        if command is None:
            if self._is_read_only_path(parsed.path):
                return self._error(
                    request,
                    ControlPlaneStatus.METHOD_NOT_ALLOWED,
                    ControlPlaneError.METHOD_NOT_ALLOWED,
                )
            return self._error(
                request,
                ControlPlaneStatus.NOT_FOUND,
                ControlPlaneError.ROUTE_NOT_FOUND,
            )

        operation, resource_id, target_value = command
        fingerprint = self._fingerprint(request)

        with self._command_lock:
            return self._handle_serialized(
                request=request,
                operation=operation,
                resource_id=resource_id,
                target_value=target_value,
                fingerprint=fingerprint,
            )

    def _handle_serialized(
        self,
        request: ControlPlaneRequest,
        operation: ControlPlaneCommandOperation,
        resource_id: str,
        target_value: str | None,
        fingerprint: str,
    ) -> ControlPlaneResult:
        existing = self._repository.get(
            request.request_id
        )

        if existing is not None:
            if existing.fingerprint != fingerprint:
                return self._error(
                    request,
                    ControlPlaneStatus.CONFLICT,
                    self.ERROR_REQUEST_ID_CONFLICT,
                )
            if (
                existing.state
                is ControlPlaneCommandState.APPLIED
            ):
                return self._applied_result(
                    request,
                    existing,
                    replayed=True,
                )
            if (
                existing.state
                is ControlPlaneCommandState.FAILED
            ):
                return self._error(
                    request,
                    existing.error_status_code
                    or ControlPlaneStatus.BAD_REQUEST,
                    existing.error_code
                    or ControlPlaneError.INTERNAL_ERROR,
                )
            record = existing
            replayed = True
        else:
            now = self._clock.now()
            effective_resource_id = resource_id
            if (
                operation
                is ControlPlaneCommandOperation.GOAL_ADMIT
            ):
                effective_resource_id = (
                    self._id_generator.new_id()
                )

            record = ControlPlaneCommandRecord(
                request_id=request.request_id,
                fingerprint=fingerprint,
                operation=operation,
                resource_id=effective_resource_id,
                target_value=target_value,
                state=ControlPlaneCommandState.PENDING,
                result_state=None,
                error_code=None,
                error_status_code=None,
                created_at=now,
                updated_at=now,
                revision=1,
            )
            if not self._repository.begin(record):
                concurrent = self._repository.get(
                    request.request_id
                )
                if concurrent is None:
                    return self._error(
                        request,
                        ControlPlaneStatus.INTERNAL_ERROR,
                        self.ERROR_CONCURRENT_UPDATE,
                    )
                if concurrent.fingerprint != fingerprint:
                    return self._error(
                        request,
                        ControlPlaneStatus.CONFLICT,
                        self.ERROR_REQUEST_ID_CONFLICT,
                    )
                if (
                    concurrent.state
                    is ControlPlaneCommandState.APPLIED
                ):
                    return self._applied_result(
                        request,
                        concurrent,
                        replayed=True,
                    )
                if (
                    concurrent.state
                    is ControlPlaneCommandState.FAILED
                ):
                    return self._error(
                        request,
                        concurrent.error_status_code
                        or ControlPlaneStatus.BAD_REQUEST,
                        concurrent.error_code
                        or ControlPlaneError.INTERNAL_ERROR,
                    )
                record = concurrent
                replayed = True
            else:
                replayed = False

        try:
            result_state = self._execute(record)
        except ValueError as exc:
            error_code = (
                str(exc)
                or ControlPlaneError.INTERNAL_ERROR
            )
            status_code = self._failure_status(
                error_code
            )
            failed = replace(
                record,
                state=ControlPlaneCommandState.FAILED,
                error_code=error_code,
                error_status_code=status_code,
                updated_at=self._clock.now(),
                revision=record.revision + 1,
            )
            self._save(failed, record.revision)
            return self._error(
                request,
                status_code,
                error_code,
            )
        except Exception:
            return self._error(
                request,
                ControlPlaneStatus.INTERNAL_ERROR,
                ControlPlaneError.INTERNAL_ERROR,
            )

        applied = replace(
            record,
            state=ControlPlaneCommandState.APPLIED,
            result_state=result_state,
            error_code=None,
            error_status_code=None,
            updated_at=self._clock.now(),
            revision=record.revision + 1,
        )
        self._save(applied, record.revision)
        return self._applied_result(
            request,
            applied,
            replayed=replayed,
        )

    def _execute(
        self,
        record: ControlPlaneCommandRecord,
    ) -> str:
        if (
            record.operation
            is ControlPlaneCommandOperation.GOAL_PLAN_SUBMIT
        ):
            payload = json.loads(
                record.target_value or "{}"
            )
            steps = tuple(
                GoalPlanStepRequest(
                    capability=step[
                        GoalPlanField.CAPABILITY
                    ],
                    resource=step[
                        GoalPlanField.RESOURCE
                    ],
                    payload_json=json.dumps(
                        step[
                            GoalPlanField.PAYLOAD
                        ],
                        ensure_ascii=True,
                        separators=(",", ":"),
                        sort_keys=True,
                    ),
                )
                for step in payload[
                    GoalPlanField.STEPS
                ]
            )
            result = self._goal_plan_service.submit(
                GoalPlanRequest(
                    goal_id=record.resource_id,
                    steps=steps,
                )
            )
            self._goal_plan_action_materializer.materialize(
                record.resource_id
            )
            return result.plan.state.value

        if (
            record.operation
            is ControlPlaneCommandOperation.MILESTONE_CREATE
        ):
            payload = json.loads(
                record.target_value or "{}"
            )
            milestone = self._semantic_milestone_service.create(
                goal_id=record.resource_id,
                title=payload[
                    SemanticMilestoneCommandField.TITLE
                ],
                start_sequence=payload[
                    SemanticMilestoneCommandField.START_SEQUENCE
                ],
                end_sequence=payload[
                    SemanticMilestoneCommandField.END_SEQUENCE
                ],
                success_contract=payload[
                    SemanticMilestoneCommandField.SUCCESS_CONTRACT
                ],
                required_evidence=tuple(
                    payload[
                        SemanticMilestoneCommandField.REQUIRED_EVIDENCE
                    ]
                ),
                dependency_ids=tuple(
                    payload[
                        SemanticMilestoneCommandField.DEPENDENCY_IDS
                    ]
                ),
                required=payload[
                    SemanticMilestoneCommandField.REQUIRED
                ],
            )
            return milestone.milestone_id

        if (
            record.operation
            is ControlPlaneCommandOperation.MILESTONE_VERIFY
        ):
            payload = json.loads(
                record.target_value or "{}"
            )
            verification = (
                self._milestone_verification_service.verify(
                    milestone_id=record.resource_id,
                    verifier_id=payload[
                        SemanticMilestoneCommandField.VERIFIER_ID
                    ],
                    outcome=MilestoneVerificationOutcome(
                        payload[
                            SemanticMilestoneCommandField.OUTCOME
                        ]
                    ),
                    evidence_refs=tuple(
                        payload[
                            SemanticMilestoneCommandField.EVIDENCE_REFS
                        ]
                    ),
                    failure_code=payload[
                        SemanticMilestoneCommandField.FAILURE_CODE
                    ],
                )
            )
            return verification.outcome.value

        if (
            record.operation
            is ControlPlaneCommandOperation.GOAL_ADMIT
        ):
            payload = json.loads(
                record.target_value or "{}"
            )
            admission = self._goal_admission_service.admit(
                GoalAdmissionRequest(
                    principal_id=payload[
                        GoalAdmissionField.PRINCIPAL_ID
                    ],
                    title=payload[
                        GoalAdmissionField.TITLE
                    ],
                    capability_set=frozenset(
                        payload[
                            GoalAdmissionField.CAPABILITY_SET
                        ]
                    ),
                    resource_scope=frozenset(
                        payload[
                            GoalAdmissionField.RESOURCE_SCOPE
                        ]
                    ),
                    risk_ceiling=payload[
                        GoalAdmissionField.RISK_CEILING
                    ],
                ),
                reserved_goal_id=record.resource_id,
            )
            if (
                admission.goal.goal_id
                != record.resource_id
            ):
                raise RuntimeError(
                    GoalAdmissionService.ERROR_CONFLICT
                )
            return GoalAdmissionService.RESULT_ADMITTED

        if (
            record.operation
            is ControlPlaneCommandOperation.WORKER_START
        ):
            worker = self._runtime_service.get_worker(
                record.resource_id
            )
            if worker.state is not WorkerState.RUNNING:
                worker = self._runtime_service.ensure_running(
                    record.resource_id
                )
            return worker.state.value

        if (
            record.operation
            is ControlPlaneCommandOperation.WORKER_STOP
        ):
            worker = self._runtime_service.get_worker(
                record.resource_id
            )
            if worker.state is not WorkerState.STOPPED:
                worker = self._runtime_service.graceful_stop(
                    record.resource_id
                )
            return worker.state.value

        if (
            record.operation
            is ControlPlaneCommandOperation.SCHEDULER_CANCEL
        ):
            scheduling = self._scheduler_service.get_request(
                record.resource_id
            )
            if (
                scheduling.state
                is not SchedulingState.CANCELLED
            ):
                scheduling = self._scheduler_service.cancel(
                    record.resource_id
                )
            return scheduling.state.value

        if (
            record.operation
            is ControlPlaneCommandOperation.GOAL_TRANSITION
        ):
            target_state = GoalState(
                record.target_value or ""
            )
            goal = self._goal_control_service.transition(
                record.resource_id,
                target_state,
            )
            return goal.state.value

        raise ValueError(
            ControlPlaneError.ROUTE_NOT_FOUND
        )

    def _parse_command(
        self,
        request: ControlPlaneRequest,
        path: str,
    ):
        if path == ControlPlaneRoute.GOALS:
            return (
                ControlPlaneCommandOperation.GOAL_ADMIT,
                "",
                self._goal_admission_target(
                    request
                ),
            )

        goal_milestones = self._suffix_identifier(
            path,
            ControlPlaneRoute.GOAL_PREFIX,
            ControlPlaneRoute.GOAL_MILESTONES_SUFFIX,
        )
        if goal_milestones is not None:
            return (
                ControlPlaneCommandOperation.MILESTONE_CREATE,
                goal_milestones,
                self._milestone_create_target(
                    request
                ),
            )

        milestone_verifications = self._suffix_identifier(
            path,
            ControlPlaneRoute.MILESTONE_PREFIX,
            ControlPlaneRoute.MILESTONE_VERIFICATIONS_SUFFIX,
        )
        if milestone_verifications is not None:
            return (
                ControlPlaneCommandOperation.MILESTONE_VERIFY,
                milestone_verifications,
                self._milestone_verify_target(
                    request
                ),
            )

        goal_plan = self._suffix_identifier(
            path,
            ControlPlaneRoute.GOAL_PREFIX,
            ControlPlaneRoute.GOAL_PLAN_SUFFIX,
        )
        if goal_plan is not None:
            return (
                ControlPlaneCommandOperation.GOAL_PLAN_SUBMIT,
                goal_plan,
                self._goal_plan_target(
                    request
                ),
            )

        worker = self._suffix_identifier(
            path,
            ControlPlaneRoute.WORKER_PREFIX,
            ControlPlaneRoute.WORKER_START_SUFFIX,
        )
        if worker is not None:
            self._require_empty_body(request)
            return (
                ControlPlaneCommandOperation.WORKER_START,
                worker,
                None,
            )

        worker = self._suffix_identifier(
            path,
            ControlPlaneRoute.WORKER_PREFIX,
            ControlPlaneRoute.WORKER_STOP_SUFFIX,
        )
        if worker is not None:
            self._require_empty_body(request)
            return (
                ControlPlaneCommandOperation.WORKER_STOP,
                worker,
                None,
            )

        scheduling = self._suffix_identifier(
            path,
            ControlPlaneRoute.SCHEDULER_REQUEST_PREFIX,
            ControlPlaneRoute.SCHEDULER_CANCEL_SUFFIX,
        )
        if scheduling is not None:
            self._require_empty_body(request)
            return (
                ControlPlaneCommandOperation.SCHEDULER_CANCEL,
                scheduling,
                None,
            )

        goal = self._suffix_identifier(
            path,
            ControlPlaneRoute.GOAL_PREFIX,
            ControlPlaneRoute.GOAL_TRANSITION_SUFFIX,
        )
        if goal is not None:
            target_state = self._goal_target(request)
            return (
                ControlPlaneCommandOperation.GOAL_TRANSITION,
                goal,
                target_state.value,
            )

        return None

    def _milestone_create_target(
        self,
        request: ControlPlaneRequest,
    ) -> str:
        payload = self._json_object(request)
        required_keys = {
            SemanticMilestoneCommandField.TITLE,
            SemanticMilestoneCommandField.START_SEQUENCE,
            SemanticMilestoneCommandField.END_SEQUENCE,
            SemanticMilestoneCommandField.SUCCESS_CONTRACT,
            SemanticMilestoneCommandField.REQUIRED_EVIDENCE,
        }
        allowed_keys = required_keys | {
            SemanticMilestoneCommandField.DEPENDENCY_IDS,
            SemanticMilestoneCommandField.REQUIRED,
        }
        if (
            not required_keys.issubset(payload)
            or not set(payload).issubset(allowed_keys)
        ):
            raise ValueError(
                self.ERROR_JSON_INVALID
            )

        title = payload[
            SemanticMilestoneCommandField.TITLE
        ]
        start_sequence = payload[
            SemanticMilestoneCommandField.START_SEQUENCE
        ]
        end_sequence = payload[
            SemanticMilestoneCommandField.END_SEQUENCE
        ]
        success_contract = payload[
            SemanticMilestoneCommandField.SUCCESS_CONTRACT
        ]
        required_evidence = payload[
            SemanticMilestoneCommandField.REQUIRED_EVIDENCE
        ]
        dependency_ids = payload.get(
            SemanticMilestoneCommandField.DEPENDENCY_IDS,
            [],
        )
        required = payload.get(
            SemanticMilestoneCommandField.REQUIRED,
            True,
        )

        if (
            not isinstance(title, str)
            or not title.strip()
            or not isinstance(start_sequence, int)
            or isinstance(start_sequence, bool)
            or start_sequence <= 0
            or not isinstance(end_sequence, int)
            or isinstance(end_sequence, bool)
            or end_sequence < start_sequence
            or not isinstance(success_contract, dict)
            or not success_contract
            or not self._string_list_allow_empty(
                required_evidence
            )
            or not self._string_list_allow_empty(
                dependency_ids
            )
            or len(set(required_evidence))
            != len(required_evidence)
            or len(set(dependency_ids))
            != len(dependency_ids)
            or not isinstance(required, bool)
        ):
            raise ValueError(
                self.ERROR_JSON_INVALID
            )

        canonical = {
            SemanticMilestoneCommandField.TITLE: (
                title.strip()
            ),
            SemanticMilestoneCommandField.START_SEQUENCE: (
                start_sequence
            ),
            SemanticMilestoneCommandField.END_SEQUENCE: (
                end_sequence
            ),
            SemanticMilestoneCommandField.SUCCESS_CONTRACT: (
                success_contract
            ),
            SemanticMilestoneCommandField.REQUIRED_EVIDENCE: (
                required_evidence
            ),
            SemanticMilestoneCommandField.DEPENDENCY_IDS: (
                sorted(dependency_ids)
            ),
            SemanticMilestoneCommandField.REQUIRED: required,
        }
        return json.dumps(
            canonical,
            ensure_ascii=True,
            separators=(",", ":"),
            sort_keys=True,
        )

    def _milestone_verify_target(
        self,
        request: ControlPlaneRequest,
    ) -> str:
        payload = self._json_object(request)
        required_keys = {
            SemanticMilestoneCommandField.VERIFIER_ID,
            SemanticMilestoneCommandField.OUTCOME,
            SemanticMilestoneCommandField.EVIDENCE_REFS,
        }
        allowed_keys = required_keys | {
            SemanticMilestoneCommandField.FAILURE_CODE,
        }
        if (
            not required_keys.issubset(payload)
            or not set(payload).issubset(allowed_keys)
        ):
            raise ValueError(
                self.ERROR_JSON_INVALID
            )

        verifier_id = payload[
            SemanticMilestoneCommandField.VERIFIER_ID
        ]
        outcome = payload[
            SemanticMilestoneCommandField.OUTCOME
        ]
        evidence_refs = payload[
            SemanticMilestoneCommandField.EVIDENCE_REFS
        ]
        failure_code = payload.get(
            SemanticMilestoneCommandField.FAILURE_CODE
        )
        if (
            not isinstance(verifier_id, str)
            or not verifier_id.strip()
            or not isinstance(outcome, str)
            or not self._string_list_allow_empty(
                evidence_refs
            )
            or len(set(evidence_refs))
            != len(evidence_refs)
            or (
                failure_code is not None
                and (
                    not isinstance(
                        failure_code,
                        str,
                    )
                    or not failure_code.strip()
                )
            )
        ):
            raise ValueError(
                self.ERROR_JSON_INVALID
            )
        try:
            normalized_outcome = (
                MilestoneVerificationOutcome(
                    outcome
                )
            )
        except ValueError as exc:
            raise ValueError(
                self.ERROR_JSON_INVALID
            ) from exc

        canonical = {
            SemanticMilestoneCommandField.VERIFIER_ID: (
                verifier_id.strip()
            ),
            SemanticMilestoneCommandField.OUTCOME: (
                normalized_outcome.value
            ),
            SemanticMilestoneCommandField.EVIDENCE_REFS: (
                evidence_refs
            ),
            SemanticMilestoneCommandField.FAILURE_CODE: (
                failure_code.strip()
                if isinstance(
                    failure_code,
                    str,
                )
                else None
            ),
        }
        return json.dumps(
            canonical,
            ensure_ascii=True,
            separators=(",", ":"),
            sort_keys=True,
        )

    def _json_object(
        self,
        request: ControlPlaneRequest,
    ) -> dict:
        content_type = request.headers.get(
            ControlPlaneHttp.HEADER_CONTENT_TYPE,
            "",
        )
        if not content_type.casefold().startswith(
            ControlPlaneHttp.MEDIA_TYPE_JSON
        ):
            raise ValueError(
                self.ERROR_CONTENT_TYPE_INVALID
            )
        try:
            payload = json.loads(
                request.body.decode("utf-8")
            )
        except (
            UnicodeDecodeError,
            json.JSONDecodeError,
        ) as exc:
            raise ValueError(
                self.ERROR_JSON_INVALID
            ) from exc
        if not isinstance(payload, dict):
            raise ValueError(
                self.ERROR_JSON_INVALID
            )
        return payload

    def _goal_plan_target(
        self,
        request: ControlPlaneRequest,
    ) -> str:
        content_type = request.headers.get(
            ControlPlaneHttp.HEADER_CONTENT_TYPE,
            "",
        )
        if not content_type.casefold().startswith(
            ControlPlaneHttp.MEDIA_TYPE_JSON
        ):
            raise ValueError(
                self.ERROR_CONTENT_TYPE_INVALID
            )
        try:
            payload = json.loads(
                request.body.decode("utf-8")
            )
        except (
            UnicodeDecodeError,
            json.JSONDecodeError,
        ) as exc:
            raise ValueError(
                self.ERROR_JSON_INVALID
            ) from exc

        if (
            not isinstance(payload, dict)
            or set(payload) != {
                GoalPlanField.STEPS
            }
            or not isinstance(
                payload.get(GoalPlanField.STEPS),
                list,
            )
            or not payload[GoalPlanField.STEPS]
        ):
            raise ValueError(
                self.ERROR_JSON_INVALID
            )

        canonical_steps = []
        expected_step_keys = {
            GoalPlanField.CAPABILITY,
            GoalPlanField.RESOURCE,
            GoalPlanField.PAYLOAD,
        }
        for step in payload[
            GoalPlanField.STEPS
        ]:
            if (
                not isinstance(step, dict)
                or set(step) != expected_step_keys
                or not isinstance(
                    step.get(
                        GoalPlanField.CAPABILITY
                    ),
                    str,
                )
                or not step[
                    GoalPlanField.CAPABILITY
                ].strip()
                or not isinstance(
                    step.get(
                        GoalPlanField.RESOURCE
                    ),
                    str,
                )
                or not step[
                    GoalPlanField.RESOURCE
                ].strip()
                or not isinstance(
                    step.get(
                        GoalPlanField.PAYLOAD
                    ),
                    dict,
                )
            ):
                raise ValueError(
                    self.ERROR_JSON_INVALID
                )
            canonical_steps.append(
                {
                    GoalPlanField.CAPABILITY: (
                        step[
                            GoalPlanField.CAPABILITY
                        ].strip()
                    ),
                    GoalPlanField.RESOURCE: (
                        step[
                            GoalPlanField.RESOURCE
                        ].strip()
                    ),
                    GoalPlanField.PAYLOAD: (
                        step[
                            GoalPlanField.PAYLOAD
                        ]
                    ),
                }
            )

        return json.dumps(
            {
                GoalPlanField.STEPS: (
                    canonical_steps
                )
            },
            ensure_ascii=True,
            separators=(",", ":"),
            sort_keys=True,
        )

    def _goal_admission_target(
        self,
        request: ControlPlaneRequest,
    ) -> str:
        content_type = request.headers.get(
            ControlPlaneHttp.HEADER_CONTENT_TYPE,
            "",
        )
        if not content_type.casefold().startswith(
            ControlPlaneHttp.MEDIA_TYPE_JSON
        ):
            raise ValueError(
                self.ERROR_CONTENT_TYPE_INVALID
            )

        try:
            payload = json.loads(
                request.body.decode("utf-8")
            )
        except (
            UnicodeDecodeError,
            json.JSONDecodeError,
        ) as exc:
            raise ValueError(
                self.ERROR_JSON_INVALID
            ) from exc

        expected_keys = {
            GoalAdmissionField.PRINCIPAL_ID,
            GoalAdmissionField.TITLE,
            GoalAdmissionField.CAPABILITY_SET,
            GoalAdmissionField.RESOURCE_SCOPE,
            GoalAdmissionField.RISK_CEILING,
        }
        if (
            not isinstance(payload, dict)
            or set(payload) != expected_keys
            or not isinstance(
                payload.get(
                    GoalAdmissionField.PRINCIPAL_ID
                ),
                str,
            )
            or not isinstance(
                payload.get(GoalAdmissionField.TITLE),
                str,
            )
            or not self._string_list(
                payload.get(
                    GoalAdmissionField.CAPABILITY_SET
                )
            )
            or not self._string_list(
                payload.get(
                    GoalAdmissionField.RESOURCE_SCOPE
                )
            )
            or not isinstance(
                payload.get(
                    GoalAdmissionField.RISK_CEILING
                ),
                int,
            )
            or isinstance(
                payload.get(
                    GoalAdmissionField.RISK_CEILING
                ),
                bool,
            )
        ):
            raise ValueError(
                self.ERROR_JSON_INVALID
            )

        canonical = {
            GoalAdmissionField.PRINCIPAL_ID: payload[
                GoalAdmissionField.PRINCIPAL_ID
            ],
            GoalAdmissionField.TITLE: payload[
                GoalAdmissionField.TITLE
            ],
            GoalAdmissionField.CAPABILITY_SET: sorted(
                set(
                    payload[
                        GoalAdmissionField.CAPABILITY_SET
                    ]
                )
            ),
            GoalAdmissionField.RESOURCE_SCOPE: sorted(
                set(
                    payload[
                        GoalAdmissionField.RESOURCE_SCOPE
                    ]
                )
            ),
            GoalAdmissionField.RISK_CEILING: payload[
                GoalAdmissionField.RISK_CEILING
            ],
        }
        return json.dumps(
            canonical,
            ensure_ascii=True,
            separators=(",", ":"),
            sort_keys=True,
        )

    @staticmethod
    def _string_list(value) -> bool:
        return (
            isinstance(value, list)
            and bool(value)
            and all(
                isinstance(item, str)
                and bool(item.strip())
                for item in value
            )
        )

    @staticmethod
    def _string_list_allow_empty(value) -> bool:
        return (
            isinstance(value, list)
            and all(
                isinstance(item, str)
                and bool(item.strip())
                for item in value
            )
        )

    def _goal_target(
        self,
        request: ControlPlaneRequest,
    ) -> GoalState:
        content_type = request.headers.get(
            ControlPlaneHttp.HEADER_CONTENT_TYPE,
            "",
        )
        if not content_type.casefold().startswith(
            ControlPlaneHttp.MEDIA_TYPE_JSON
        ):
            raise ValueError(
                self.ERROR_CONTENT_TYPE_INVALID
            )
        try:
            payload = json.loads(
                request.body.decode("utf-8")
            )
        except (
            UnicodeDecodeError,
            json.JSONDecodeError,
        ) as exc:
            raise ValueError(
                self.ERROR_JSON_INVALID
            ) from exc

        if (
            not isinstance(payload, dict)
            or set(payload) != {"target_state"}
            or not isinstance(
                payload.get("target_state"),
                str,
            )
        ):
            raise ValueError(
                self.ERROR_JSON_INVALID
            )
        try:
            return GoalState(
                payload["target_state"]
            )
        except ValueError as exc:
            raise ValueError(
                self.ERROR_JSON_INVALID
            ) from exc

    @staticmethod
    def _require_empty_body(
        request: ControlPlaneRequest,
    ) -> None:
        if request.body:
            raise ValueError(
                ControlPlaneError.BODY_NOT_ALLOWED
            )

    @classmethod
    def _suffix_identifier(
        cls,
        path: str,
        prefix: str,
        suffix: str,
    ) -> str | None:
        if (
            not path.startswith(prefix)
            or not path.endswith(suffix)
        ):
            return None
        raw = path[
            len(prefix):
            -len(suffix)
        ]
        return cls._identifier(raw)

    @staticmethod
    def _identifier(raw: str) -> str:
        value = unquote(raw)
        if (
            not value
            or "/" in value
            or "\\" in value
            or value in {".", ".."}
        ):
            raise ValueError(
                ControlPlaneError.IDENTIFIER_INVALID
            )
        return value

    def _fingerprint(
        self,
        request: ControlPlaneRequest,
    ) -> str:
        material = (
            request.method
            + "\x1f"
            + request.path
            + "\x1f"
            + request.body.hex()
        )
        return self._checksum_tool.sha256_text(
            material
        )

    @staticmethod
    def _is_read_only_path(path: str) -> bool:
        if path in {
            ControlPlaneRoute.RUNTIME_STATUS,
            ControlPlaneRoute.RUNTIME_HEALTH,
            ControlPlaneRoute.RUNTIME_RESOURCES,
            ControlPlaneRoute.WORKERS,
            ControlPlaneRoute.SCHEDULER_REQUESTS,
            ControlPlaneRoute.GOALS,
            ControlPlaneRoute.ASSIGNMENTS,
            ControlPlaneRoute.PLUGINS,
        }:
            return True
        return any(
            path.startswith(prefix)
            for prefix in (
                ControlPlaneRoute.WORKER_PREFIX,
                ControlPlaneRoute.SCHEDULER_REQUEST_PREFIX,
                ControlPlaneRoute.GOAL_PREFIX,
                ControlPlaneRoute.MILESTONE_PREFIX,
                ControlPlaneRoute.ASSIGNMENT_PREFIX,
                ControlPlaneRoute.PLUGIN_PREFIX,
            )
        )

    def _failure_status(
        self,
        error_code: str,
    ) -> int:
        if error_code in self.NOT_FOUND_CODES:
            return ControlPlaneStatus.NOT_FOUND
        if error_code in self.CONFLICT_CODES:
            return ControlPlaneStatus.CONFLICT
        return ControlPlaneStatus.BAD_REQUEST

    def _save(
        self,
        record: ControlPlaneCommandRecord,
        expected_revision: int,
    ) -> None:
        if not self._repository.update(
            record,
            expected_revision,
        ):
            raise RuntimeError(
                self.ERROR_CONCURRENT_UPDATE
            )

    @staticmethod
    def _applied_result(
        request: ControlPlaneRequest,
        record: ControlPlaneCommandRecord,
        replayed: bool,
    ) -> ControlPlaneResult:
        return ControlPlaneResult(
            status_code=ControlPlaneStatus.OK,
            kind=ControlPlaneResultKind.COMMAND,
            payload=ControlPlaneCommandReceipt(
                request_id=record.request_id,
                operation=record.operation,
                resource_id=record.resource_id,
                target_value=(
                    None
                    if record.operation
                    in {
                        ControlPlaneCommandOperation.GOAL_ADMIT,
                        ControlPlaneCommandOperation.GOAL_PLAN_SUBMIT,
                        ControlPlaneCommandOperation.MILESTONE_CREATE,
                        ControlPlaneCommandOperation.MILESTONE_VERIFY,
                    }
                    else record.target_value
                ),
                result_state=record.result_state or "",
                replayed=replayed,
            ),
            request_id=request.request_id,
            error_code=None,
        )

    @staticmethod
    def _error(
        request: ControlPlaneRequest,
        status_code: int,
        error_code: str,
    ) -> ControlPlaneResult:
        return ControlPlaneResult(
            status_code=status_code,
            kind=ControlPlaneResultKind.ERROR,
            payload=None,
            request_id=request.request_id,
            error_code=error_code,
        )
