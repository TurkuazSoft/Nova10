# 📄 Dosya Yolu: /nova9/services/semantic_milestone_service.py
# 📌 Amac: Immutable semantic milestone definition ve dependency DAG is kurallarini yonetmek
# 📌 Service - Python
# Version: 1.21.0
# Aciklama: Milestone'u current immutable execution plan, authority envelope ve action sequence araligina baglar; execution veya goal lifecycle state mutate etmez.

# Bagimli Oldugu Katman: Service

import json
from typing import Sequence

from repositories.goal_plan_repository import (
    GoalPlanRepository,
)
from repositories.semantic_milestone_repository import (
    SemanticMilestoneRepository,
)
from services.goal_contracts import (
    TERMINAL_GOAL_STATES,
)
from services.goal_registry_service import (
    GoalRegistryService,
)
from services.semantic_milestone_contracts import (
    SemanticMilestoneConfig,
    SemanticMilestoneRecord,
)
from tools.checksum_tool import ChecksumTool
from tools.id_generator import IdGenerator
from tools.system_clock import SystemClock


class SemanticMilestoneService:
    ERROR_MILESTONE_NOT_FOUND = (
        "SEMANTIC_MILESTONE_NOT_FOUND"
    )
    ERROR_GOAL_TERMINAL = (
        "SEMANTIC_MILESTONE_GOAL_TERMINAL"
    )
    ERROR_PLAN_NOT_FOUND = (
        "SEMANTIC_MILESTONE_PLAN_NOT_FOUND"
    )
    ERROR_PLAN_AUTHORITY_MISMATCH = (
        "SEMANTIC_MILESTONE_PLAN_AUTHORITY_MISMATCH"
    )
    ERROR_TITLE_INVALID = (
        "SEMANTIC_MILESTONE_TITLE_INVALID"
    )
    ERROR_SEQUENCE_INVALID = (
        "SEMANTIC_MILESTONE_SEQUENCE_INVALID"
    )
    ERROR_CONTRACT_INVALID = (
        "SEMANTIC_MILESTONE_CONTRACT_INVALID"
    )
    ERROR_CONTRACT_TOO_LARGE = (
        "SEMANTIC_MILESTONE_CONTRACT_TOO_LARGE"
    )
    ERROR_DEPENDENCY_INVALID = (
        "SEMANTIC_MILESTONE_DEPENDENCY_INVALID"
    )
    ERROR_DEPENDENCY_LIMIT = (
        "SEMANTIC_MILESTONE_DEPENDENCY_LIMIT"
    )
    ERROR_MILESTONE_LIMIT = (
        "SEMANTIC_MILESTONE_GOAL_LIMIT"
    )
    ERROR_PERSISTENCE = (
        "SEMANTIC_MILESTONE_PERSISTENCE_FAILED"
    )

    def __init__(
        self,
        repository: SemanticMilestoneRepository,
        goal_service: GoalRegistryService,
        plan_repository: GoalPlanRepository,
        config: SemanticMilestoneConfig,
        id_generator: IdGenerator,
        checksum_tool: ChecksumTool,
        clock: SystemClock,
    ) -> None:
        self._repository = repository
        self._goal_service = goal_service
        self._plan_repository = plan_repository
        self._config = config
        self._id_generator = id_generator
        self._checksum_tool = checksum_tool
        self._clock = clock

    def create(
        self,
        goal_id: str,
        title: str,
        start_sequence: int,
        end_sequence: int,
        success_contract: dict,
        required_evidence: Sequence[str],
        dependency_ids: Sequence[str] = (),
        required: bool = True,
    ) -> SemanticMilestoneRecord:
        goal = self._goal_service.get_goal(goal_id)
        if goal.state in TERMINAL_GOAL_STATES:
            raise ValueError(
                self.ERROR_GOAL_TERMINAL
            )

        plan_result = (
            self._plan_repository
            .get_active_for_goal(goal_id)
        )
        if plan_result is None:
            raise ValueError(
                self.ERROR_PLAN_NOT_FOUND
            )
        plan = plan_result.plan
        if (
            goal.authority_envelope_id is None
            or plan.authority_envelope_id
            != goal.authority_envelope_id
        ):
            raise ValueError(
                self.ERROR_PLAN_AUTHORITY_MISMATCH
            )

        normalized_title = self._title(title)
        self._sequence_range(
            start_sequence,
            end_sequence,
            len(plan_result.steps),
        )
        success_json = self._json_contract(
            success_contract,
            dict,
            self._config.success_contract_max_bytes,
            require_nonempty=True,
        )
        evidence_json = self._evidence_requirements(
            required_evidence
        )
        if not isinstance(required, bool):
            raise ValueError(
                self.ERROR_CONTRACT_INVALID
            )

        dependencies = self._dependencies(
            dependency_ids
        )
        if (
            len(dependencies)
            > self._config
            .max_dependencies_per_milestone
        ):
            raise ValueError(
                self.ERROR_DEPENDENCY_LIMIT
            )
        self._validate_dependencies(
            goal_id,
            plan.plan_id,
            plan.checksum,
            dependencies,
        )

        definition_checksum = (
            self._definition_checksum(
                goal_id=goal_id,
                authority_envelope_id=(
                    plan.authority_envelope_id
                ),
                plan_id=plan.plan_id,
                plan_checksum=plan.checksum,
                title=normalized_title,
                start_sequence=start_sequence,
                end_sequence=end_sequence,
                success_contract_json=success_json,
                required_evidence_json=evidence_json,
                required=required,
                dependency_ids=dependencies,
            )
        )
        existing = (
            self._repository
            .get_by_goal_checksum(
                goal_id,
                definition_checksum,
            )
        )
        if existing is not None:
            return existing

        if (
            len(
                self._repository
                .list_for_goal(goal_id)
            )
            >= self._config
            .max_milestones_per_goal
        ):
            raise ValueError(
                self.ERROR_MILESTONE_LIMIT
            )

        milestone = SemanticMilestoneRecord(
            milestone_id=self._id_generator.new_id(),
            goal_id=goal_id,
            authority_envelope_id=(
                plan.authority_envelope_id
            ),
            plan_id=plan.plan_id,
            plan_checksum=plan.checksum,
            title=normalized_title,
            start_sequence=start_sequence,
            end_sequence=end_sequence,
            success_contract_json=success_json,
            required_evidence_json=evidence_json,
            required=required,
            definition_checksum=definition_checksum,
            created_at=self._clock.now(),
        )
        if self._repository.insert_with_dependencies(
            milestone,
            dependencies,
        ):
            return milestone

        replay = (
            self._repository
            .get_by_goal_checksum(
                goal_id,
                definition_checksum,
            )
        )
        if replay is not None:
            return replay
        raise RuntimeError(
            self.ERROR_PERSISTENCE
        )

    def get_milestone(
        self,
        milestone_id: str,
    ) -> SemanticMilestoneRecord:
        milestone = self._repository.get(
            milestone_id
        )
        if milestone is None:
            raise ValueError(
                self.ERROR_MILESTONE_NOT_FOUND
            )
        return milestone

    def list_for_goal(
        self,
        goal_id: str,
    ) -> Sequence[SemanticMilestoneRecord]:
        self._goal_service.get_goal(goal_id)
        return self._repository.list_for_goal(
            goal_id
        )

    @staticmethod
    def _title(value: str) -> str:
        if not isinstance(value, str):
            raise ValueError(
                SemanticMilestoneService
                .ERROR_TITLE_INVALID
            )
        normalized = value.strip()
        if not normalized:
            raise ValueError(
                SemanticMilestoneService
                .ERROR_TITLE_INVALID
            )
        return normalized

    @classmethod
    def _sequence_range(
        cls,
        start_sequence: int,
        end_sequence: int,
        plan_step_count: int,
    ) -> None:
        if (
            not isinstance(start_sequence, int)
            or isinstance(start_sequence, bool)
            or not isinstance(end_sequence, int)
            or isinstance(end_sequence, bool)
            or start_sequence <= 0
            or end_sequence < start_sequence
            or end_sequence > plan_step_count
        ):
            raise ValueError(
                cls.ERROR_SEQUENCE_INVALID
            )

    def _evidence_requirements(
        self,
        values: Sequence[str],
    ) -> str:
        if (
            isinstance(values, (str, bytes))
            or not isinstance(values, Sequence)
        ):
            raise ValueError(
                self.ERROR_CONTRACT_INVALID
            )
        normalized = tuple(
            value.strip()
            for value in values
            if isinstance(value, str)
        )
        if (
            len(normalized) != len(values)
            or any(not value for value in normalized)
            or len(set(normalized)) != len(normalized)
        ):
            raise ValueError(
                self.ERROR_CONTRACT_INVALID
            )
        return self._json_contract(
            list(normalized),
            list,
            self._config
            .evidence_requirement_max_bytes,
            require_nonempty=False,
        )

    @classmethod
    def _dependencies(
        cls,
        values: Sequence[str],
    ) -> tuple[str, ...]:
        if (
            isinstance(values, (str, bytes))
            or not isinstance(values, Sequence)
        ):
            raise ValueError(
                cls.ERROR_DEPENDENCY_INVALID
            )
        normalized = tuple(
            value.strip()
            for value in values
            if isinstance(value, str)
        )
        if (
            len(normalized) != len(values)
            or any(not value for value in normalized)
            or len(set(normalized)) != len(normalized)
        ):
            raise ValueError(
                cls.ERROR_DEPENDENCY_INVALID
            )
        return tuple(sorted(normalized))

    def _validate_dependencies(
        self,
        goal_id: str,
        plan_id: str,
        plan_checksum: str,
        dependency_ids: Sequence[str],
    ) -> None:
        for dependency_id in dependency_ids:
            dependency = self._repository.get(
                dependency_id
            )
            if (
                dependency is None
                or dependency.goal_id != goal_id
                or dependency.plan_id != plan_id
                or dependency.plan_checksum
                != plan_checksum
            ):
                raise ValueError(
                    self.ERROR_DEPENDENCY_INVALID
                )

    def _json_contract(
        self,
        value,
        expected_type,
        max_bytes: int,
        require_nonempty: bool,
    ) -> str:
        if (
            not isinstance(value, expected_type)
            or (
                require_nonempty
                and not value
            )
        ):
            raise ValueError(
                self.ERROR_CONTRACT_INVALID
            )
        encoded = json.dumps(
            value,
            ensure_ascii=True,
            separators=(",", ":"),
            sort_keys=True,
        )
        if (
            len(encoded.encode("utf-8"))
            > max_bytes
        ):
            raise ValueError(
                self.ERROR_CONTRACT_TOO_LARGE
            )
        return encoded

    def _definition_checksum(
        self,
        **values,
    ) -> str:
        material = json.dumps(
            values,
            ensure_ascii=True,
            separators=(",", ":"),
            sort_keys=True,
        )
        return self._checksum_tool.sha256_text(
            material
        )
