# 📄 Dosya Yolu: /nova9/services/goal_plan_service.py
# 📌 Amac: Goal execution plan proposal'larini authority ve plugin capability policy ile resolve edip durable kaydetmek
# 📌 Service - Python
# Version: 1.15.2
# Aciklama: Planner/operator inputundan plugin, operation, risk ve delivery mode secimini kaldirir; server-side provider resolution ve immutable plan persistence uygular.

# Bagimli Oldugu Katman: Service

import json
from fnmatch import fnmatchcase

from repositories.goal_authority_repository import (
    GoalAuthorityRepository,
)
from repositories.goal_plan_repository import (
    GoalPlanRepository,
)
from services.action_contracts import DeliveryMode
from services.contracts import RuntimeAction
from services.goal_authority_service import (
    GoalAuthorityService,
)
from services.goal_contracts import GoalState
from services.goal_plan_contracts import (
    GoalExecutionPlan,
    GoalPlanConfig,
    GoalPlanRequest,
    GoalPlanResult,
    GoalPlanState,
    GoalPlanStep,
    GoalPlanStepRequest,
)
from services.goal_registry_service import (
    GoalRegistryService,
)
from services.plugin_capability_service import (
    PluginCapabilityService,
)
from services.plugin_contracts import (
    PluginCapabilityProvider,
)
from tools.checksum_tool import ChecksumTool
from tools.id_generator import IdGenerator
from tools.system_clock import SystemClock


class GoalPlanService:
    ERROR_REQUEST_INVALID = "GOAL_PLAN_REQUEST_INVALID"
    ERROR_GOAL_STATE = "GOAL_PLAN_GOAL_STATE_INVALID"
    ERROR_AUTHORITY_MISSING = "GOAL_PLAN_AUTHORITY_MISSING"
    ERROR_AUTHORITY_BLOCKED = "GOAL_PLAN_AUTHORITY_BLOCKED"
    ERROR_PLAN_NOT_FOUND = "GOAL_PLAN_NOT_FOUND"
    ERROR_PROVIDER_NOT_FOUND = "GOAL_PLAN_PROVIDER_NOT_FOUND"
    ERROR_PROVIDER_AMBIGUOUS = "GOAL_PLAN_PROVIDER_AMBIGUOUS"
    ERROR_STEP_LIMIT = "GOAL_PLAN_STEP_LIMIT_EXCEEDED"
    ERROR_STEP_PAYLOAD_LIMIT = (
        "GOAL_PLAN_STEP_PAYLOAD_LIMIT_EXCEEDED"
    )
    ERROR_TOTAL_PAYLOAD_LIMIT = (
        "GOAL_PLAN_TOTAL_PAYLOAD_LIMIT_EXCEEDED"
    )
    ERROR_PLAN_CONFLICT = "GOAL_PLAN_CONFLICT"

    def __init__(
        self,
        repository: GoalPlanRepository,
        goal_service: GoalRegistryService,
        authority_repository: GoalAuthorityRepository,
        authority_service: GoalAuthorityService,
        capability_service: PluginCapabilityService,
        config: GoalPlanConfig,
        id_generator: IdGenerator,
        checksum_tool: ChecksumTool,
        clock: SystemClock,
    ) -> None:
        self._repository = repository
        self._goal_service = goal_service
        self._authority_repository = authority_repository
        self._authority_service = authority_service
        self._capability_service = capability_service
        self._config = config
        self._id_generator = id_generator
        self._checksum_tool = checksum_tool
        self._clock = clock

    def submit(
        self,
        request: GoalPlanRequest,
    ) -> GoalPlanResult:
        self._validate_request(request)

        existing = self._repository.get_active_for_goal(
            request.goal_id
        )
        if existing is not None:
            if self._matches_request(
                existing,
                request,
            ):
                return existing
            raise ValueError(
                self.ERROR_PLAN_CONFLICT
            )

        envelope = self._require_ready_authority(request.goal_id)

        plan_id = self._id_generator.new_id()
        steps = tuple(
            self._resolve_step(
                plan_id=plan_id,
                sequence=index,
                request=step,
                envelope=envelope,
            )
            for index, step in enumerate(
                request.steps,
                start=1,
            )
        )
        plan = GoalExecutionPlan(
            plan_id=plan_id,
            goal_id=request.goal_id,
            authority_envelope_id=(
                envelope.envelope_id
            ),
            state=GoalPlanState.ACTIVE,
            checksum=self._checksum(
                request.goal_id,
                envelope.envelope_id,
                steps,
            ),
            created_at=self._clock.now(),
        )
        result = GoalPlanResult(
            plan=plan,
            steps=steps,
        )
        self._repository.save_new_revision(
            result
        )
        return result

    # @dev-id NOVA10-NEMOTRON-PREFLIGHT-010
    # @purpose Check a proposal using the same readiness, provider and policy as submit.
    # @reason Model inference cannot grant permission or persist a plan.
    # @contract No persistence or ID allocation; normal submission still required.
    def validate_proposal(self, request: GoalPlanRequest) -> None:
        self._validate_request(request)
        existing = self._repository.get_active_for_goal(request.goal_id)
        if existing is not None and not self._matches_request(existing, request):
            raise ValueError(self.ERROR_PLAN_CONFLICT)
        envelope = self._require_ready_authority(request.goal_id)
        for index, step in enumerate(request.steps, start=1):
            self._resolve_step("", index, step, envelope)

    def _require_ready_authority(self, goal_id: str):
        goal = self._goal_service.get_goal(
            goal_id
        )
        if goal.state is not GoalState.READY:
            raise ValueError(
                self.ERROR_GOAL_STATE
            )

        envelope = (
            self._authority_repository
            .get_active_for_goal(
                goal_id
            )
        )
        if (
            envelope is None
            or goal.authority_envelope_id
            != envelope.envelope_id
        ):
            raise ValueError(
                self.ERROR_AUTHORITY_MISSING
            )
        return envelope

    def get_active(
        self,
        goal_id: str,
    ) -> GoalPlanResult:
        result = self._repository.get_active_for_goal(
            goal_id
        )
        if result is None:
            raise ValueError(
                self.ERROR_PLAN_NOT_FOUND
            )
        return result

    def _validate_request(
        self,
        request: GoalPlanRequest,
    ) -> None:
        if (
            not isinstance(request.goal_id, str)
            or not request.goal_id
            or not isinstance(request.steps, tuple)
            or not request.steps
        ):
            raise ValueError(
                self.ERROR_REQUEST_INVALID
            )
        if len(request.steps) > self._config.max_steps:
            raise ValueError(
                self.ERROR_STEP_LIMIT
            )

        total = 0
        for step in request.steps:
            self._validate_step(step)
            size = len(
                step.payload_json.encode("utf-8")
            )
            if (
                size
                > self._config.max_step_payload_bytes
            ):
                raise ValueError(
                    self.ERROR_STEP_PAYLOAD_LIMIT
                )
            total += size

        if total > self._config.max_total_payload_bytes:
            raise ValueError(
                self.ERROR_TOTAL_PAYLOAD_LIMIT
            )

    def _validate_step(
        self,
        step: GoalPlanStepRequest,
    ) -> None:
        if (
            not isinstance(step.capability, str)
            or not step.capability
            or not isinstance(step.resource, str)
            or not step.resource
            or not isinstance(step.payload_json, str)
        ):
            raise ValueError(
                self.ERROR_REQUEST_INVALID
            )
        try:
            payload = json.loads(
                step.payload_json
            )
        except json.JSONDecodeError as exc:
            raise ValueError(
                self.ERROR_REQUEST_INVALID
            ) from exc
        if not isinstance(payload, dict):
            raise ValueError(
                self.ERROR_REQUEST_INVALID
            )

    def _resolve_step(
        self,
        plan_id: str,
        sequence: int,
        request: GoalPlanStepRequest,
        envelope,
    ) -> GoalPlanStep:
        provider = self._resolve_provider(
            request.capability,
            request.resource,
        )
        risk_level = provider.capability.risk_level
        decision = (
            self._authority_service
            .authorize_existing_goal_action(
                envelope,
                RuntimeAction(
                    capability=request.capability,
                    resource=request.resource,
                    risk_level=risk_level,
                ),
            )
        )
        if not decision.allowed:
            raise ValueError(
                self.ERROR_AUTHORITY_BLOCKED
            )

        operation = (
            provider.capability.operation
            or provider.capability.capability_id
        )
        delivery_mode = (
            provider.capability.delivery_mode
            or DeliveryMode.IDEMPOTENCY_KEY
        )
        return GoalPlanStep(
            plan_id=plan_id,
            sequence=sequence,
            capability=request.capability,
            resource=request.resource,
            risk_level=risk_level,
            plugin_id=provider.plugin_id,
            operation=operation,
            payload_json=self._canonical_payload(
                request.payload_json
            ),
            delivery_mode=delivery_mode,
        )

    def _resolve_provider(
        self,
        capability: str,
        resource: str,
    ) -> PluginCapabilityProvider:
        providers = tuple(
            provider
            for provider in (
                self._capability_service
                .providers_for(capability)
            )
            if fnmatchcase(
                resource,
                provider.capability.resource_pattern,
            )
        )
        if not providers:
            raise ValueError(
                self.ERROR_PROVIDER_NOT_FOUND
            )
        if (
            self._config.require_unique_provider
            and len(providers) != 1
        ):
            raise ValueError(
                self.ERROR_PROVIDER_AMBIGUOUS
            )
        return sorted(
            providers,
            key=lambda item: (
                item.plugin_id,
                item.version,
            ),
        )[0]

    @staticmethod
    def _canonical_payload(
        payload_json: str,
    ) -> str:
        payload = json.loads(payload_json)
        return json.dumps(
            payload,
            ensure_ascii=True,
            separators=(",", ":"),
            sort_keys=True,
        )

    def _checksum(
        self,
        goal_id: str,
        envelope_id: str,
        steps: tuple[GoalPlanStep, ...],
    ) -> str:
        material = json.dumps(
            {
                "authority_envelope_id": (
                    envelope_id
                ),
                "goal_id": goal_id,
                "steps": [
                    {
                        "capability": step.capability,
                        "delivery_mode": (
                            step.delivery_mode.value
                        ),
                        "operation": step.operation,
                        "payload_json": (
                            step.payload_json
                        ),
                        "plugin_id": step.plugin_id,
                        "resource": step.resource,
                        "risk_level": step.risk_level,
                        "sequence": step.sequence,
                    }
                    for step in steps
                ],
            },
            ensure_ascii=True,
            separators=(",", ":"),
            sort_keys=True,
        )
        return self._checksum_tool.sha256_text(
            material
        )

    @staticmethod
    def _matches_request(
        existing: GoalPlanResult,
        request: GoalPlanRequest,
    ) -> bool:
        if len(existing.steps) != len(request.steps):
            return False
        return all(
            stored.capability == proposed.capability
            and stored.resource == proposed.resource
            and stored.payload_json
            == GoalPlanService._canonical_payload(
                proposed.payload_json
            )
            for stored, proposed in zip(
                existing.steps,
                request.steps,
            )
        )
