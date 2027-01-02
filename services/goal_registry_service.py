# 📄 Dosya Yolu: /nova9/services/goal_registry_service.py
# 📌 Amac: Durable goal lifecycle, heartbeat ve checkpoint is kurallarini yonetmek
# 📌 Service - Python
# Version: 1.13.0
# Aciklama: State transition, bounded goal observability, terminal failure reason, optimistic revision ve checkpoint butunluk kurallarini uygular.

# Bagimli Oldugu Katman: Service

import json
from dataclasses import replace
from typing import Mapping, Sequence

from repositories.goal_registry_repository import GoalRegistryRepository
from services.goal_contracts import (
    GoalCheckpoint,
    GoalEvent,
    GoalRecord,
    GoalState,
    TERMINAL_GOAL_STATES,
)
from tools.checksum_tool import ChecksumTool
from tools.id_generator import IdGenerator
from tools.system_clock import SystemClock


class GoalRegistryService:
    ERROR_GOAL_NOT_FOUND = "GOAL_NOT_FOUND"
    ERROR_INVALID_TRANSITION = "INVALID_GOAL_TRANSITION"
    ERROR_CONCURRENT_UPDATE = "GOAL_CONCURRENT_UPDATE"
    ERROR_TERMINAL_GOAL = "GOAL_TERMINAL"
    ERROR_CHECKPOINT_TOO_LARGE = "CHECKPOINT_TOO_LARGE"
    ERROR_FAILURE_CODE_REQUIRED = "GOAL_FAILURE_CODE_REQUIRED"
    ERROR_LIST_LIMIT = "GOAL_LIST_LIMIT_INVALID"

    EVENT_GOAL_CREATED = "GOAL_CREATED"
    EVENT_STATE_CHANGED = "GOAL_STATE_CHANGED"
    EVENT_CHECKPOINT_SAVED = "GOAL_CHECKPOINT_SAVED"
    EVENT_HEARTBEAT = "GOAL_HEARTBEAT"

    ALLOWED_TRANSITIONS: Mapping[GoalState, frozenset[GoalState]] = {
        GoalState.CREATED: frozenset({GoalState.READY, GoalState.CANCELLED}),
        GoalState.READY: frozenset({GoalState.RUNNING, GoalState.PAUSED, GoalState.CANCELLED}),
        GoalState.RUNNING: frozenset({
            GoalState.WAITING,
            GoalState.PAUSED,
            GoalState.RECOVERING,
            GoalState.BLOCKED_AUTHORITY,
            GoalState.COMPLETED,
            GoalState.FAILED,
            GoalState.CANCELLED,
        }),
        GoalState.WAITING: frozenset({GoalState.READY, GoalState.RUNNING, GoalState.PAUSED, GoalState.CANCELLED}),
        GoalState.PAUSED: frozenset({GoalState.READY, GoalState.CANCELLED}),
        GoalState.RECOVERING: frozenset({
            GoalState.RUNNING,
            GoalState.WAITING,
            GoalState.BLOCKED_AUTHORITY,
            GoalState.FAILED,
            GoalState.CANCELLED,
        }),
        GoalState.BLOCKED_AUTHORITY: frozenset({GoalState.READY, GoalState.CANCELLED}),
        GoalState.COMPLETED: frozenset(),
        GoalState.FAILED: frozenset(),
        GoalState.CANCELLED: frozenset(),
    }

    def __init__(
        self,
        repository: GoalRegistryRepository,
        id_generator: IdGenerator,
        clock: SystemClock,
        checksum_tool: ChecksumTool,
        checkpoint_max_payload_bytes: int,
    ) -> None:
        self._repository = repository
        self._id_generator = id_generator
        self._clock = clock
        self._checksum_tool = checksum_tool
        self._checkpoint_max_payload_bytes = checkpoint_max_payload_bytes

    def register_authorized_goal(
        self,
        principal_id: str,
        title: str,
        authority_envelope_id: str,
    ) -> GoalRecord:
        now = self._clock.now()
        goal = GoalRecord(
            goal_id=self._id_generator.new_id(),
            principal_id=principal_id,
            title=title,
            state=GoalState.READY,
            authority_envelope_id=authority_envelope_id,
            created_at=now,
            updated_at=now,
            heartbeat_at=None,
            revision=1,
            recovery_count=0,
            last_error_code=None,
        )
        self._repository.insert_goal(goal)
        self._append_event(goal.goal_id, self.EVENT_GOAL_CREATED, {"state": goal.state.value})
        return goal

    def get_goal(self, goal_id: str) -> GoalRecord:
        goal = self._repository.get_goal(goal_id)
        if goal is None:
            raise ValueError(self.ERROR_GOAL_NOT_FOUND)
        return goal

    def list_goals(
        self,
        limit: int,
    ) -> Sequence[GoalRecord]:
        if (
            not isinstance(limit, int)
            or isinstance(limit, bool)
            or limit <= 0
        ):
            raise ValueError(
                self.ERROR_LIST_LIMIT
            )
        return self._repository.list_recent(
            limit
        )

    def transition(self, goal_id: str, target_state: GoalState) -> GoalRecord:
        goal = self.get_goal(goal_id)
        if goal.state in TERMINAL_GOAL_STATES:
            raise ValueError(self.ERROR_TERMINAL_GOAL)
        if target_state not in self.ALLOWED_TRANSITIONS[goal.state]:
            raise ValueError(self.ERROR_INVALID_TRANSITION)

        now = self._clock.now()
        heartbeat = now if target_state is GoalState.RUNNING else goal.heartbeat_at
        updated = replace(
            goal,
            state=target_state,
            updated_at=now,
            heartbeat_at=heartbeat,
            revision=goal.revision + 1,
        )
        if not self._repository.update_goal(updated, expected_revision=goal.revision):
            raise RuntimeError(self.ERROR_CONCURRENT_UPDATE)
        self._append_event(
            goal.goal_id,
            self.EVENT_STATE_CHANGED,
            {"from": goal.state.value, "to": target_state.value},
        )
        return updated

    def fail(
        self,
        goal_id: str,
        error_code: str,
    ) -> GoalRecord:
        if not isinstance(error_code, str) or not error_code:
            raise ValueError(
                self.ERROR_FAILURE_CODE_REQUIRED
            )

        goal = self.get_goal(goal_id)
        if goal.state in TERMINAL_GOAL_STATES:
            if (
                goal.state is GoalState.FAILED
                and goal.last_error_code == error_code
            ):
                return goal
            raise ValueError(self.ERROR_TERMINAL_GOAL)
        if (
            GoalState.FAILED
            not in self.ALLOWED_TRANSITIONS[goal.state]
        ):
            raise ValueError(
                self.ERROR_INVALID_TRANSITION
            )

        now = self._clock.now()
        updated = replace(
            goal,
            state=GoalState.FAILED,
            last_error_code=error_code,
            updated_at=now,
            revision=goal.revision + 1,
        )
        if not self._repository.update_goal(
            updated,
            expected_revision=goal.revision,
        ):
            raise RuntimeError(
                self.ERROR_CONCURRENT_UPDATE
            )
        self._append_event(
            goal.goal_id,
            self.EVENT_STATE_CHANGED,
            {
                "from": goal.state.value,
                "to": GoalState.FAILED.value,
                "error_code": error_code,
            },
        )
        return updated

    def heartbeat(self, goal_id: str) -> GoalRecord:
        goal = self.get_goal(goal_id)
        if goal.state is not GoalState.RUNNING:
            raise ValueError(self.ERROR_INVALID_TRANSITION)
        now = self._clock.now()
        updated = replace(
            goal,
            heartbeat_at=now,
            updated_at=now,
            revision=goal.revision + 1,
        )
        if not self._repository.update_goal(updated, expected_revision=goal.revision):
            raise RuntimeError(self.ERROR_CONCURRENT_UPDATE)
        self._append_event(goal.goal_id, self.EVENT_HEARTBEAT, {})
        return updated

    def save_checkpoint(self, goal_id: str, sequence: int, payload: dict) -> GoalCheckpoint:
        goal = self.get_goal(goal_id)
        if goal.state in TERMINAL_GOAL_STATES:
            raise ValueError(self.ERROR_TERMINAL_GOAL)

        payload_json = json.dumps(payload, ensure_ascii=True, separators=(",", ":"), sort_keys=True)
        if len(payload_json.encode("utf-8")) > self._checkpoint_max_payload_bytes:
            raise ValueError(self.ERROR_CHECKPOINT_TOO_LARGE)

        checkpoint = GoalCheckpoint(
            checkpoint_id=self._id_generator.new_id(),
            goal_id=goal_id,
            sequence=sequence,
            payload_json=payload_json,
            checksum=self._checksum_tool.sha256_text(payload_json),
            created_at=self._clock.now(),
        )
        self._repository.append_checkpoint(checkpoint)
        self._append_event(goal.goal_id, self.EVENT_CHECKPOINT_SAVED, {"sequence": sequence})
        return checkpoint

    def _append_event(self, goal_id: str, event_type: str, payload: dict) -> None:
        event = GoalEvent(
            event_id=self._id_generator.new_id(),
            goal_id=goal_id,
            sequence=self._repository.next_event_sequence(goal_id),
            event_type=event_type,
            payload_json=json.dumps(payload, ensure_ascii=True, separators=(",", ":"), sort_keys=True),
            created_at=self._clock.now(),
        )
        self._repository.append_event(event)
