# 📄 Dosya Yolu: /nova9/services/action_query_service.py
# 📌 Amac: Durable Action Ledger kayitlarini bounded ve read-only olarak operator sorgularina sunmak
# 📌 Service - Python
# Version: 1.20.0
# Aciklama: Recent action listesi, action detail ve goal bazli ordered action sorgularini repository katmanindan ayirir.

# Bagimli Oldugu Katman: Service

from typing import Sequence

from repositories.action_ledger_repository import (
    ActionLedgerRepository,
)
from services.action_contracts import ActionRecord


class ActionQueryService:
    ERROR_ACTION_NOT_FOUND = "ACTION_NOT_FOUND"
    ERROR_LIST_LIMIT = "ACTION_LIST_LIMIT_INVALID"

    def __init__(
        self,
        repository: ActionLedgerRepository,
        list_limit: int,
    ) -> None:
        if (
            not isinstance(list_limit, int)
            or isinstance(list_limit, bool)
            or list_limit <= 0
        ):
            raise ValueError(
                self.ERROR_LIST_LIMIT
            )
        self._repository = repository
        self._list_limit = list_limit

    def list_actions(
        self,
    ) -> Sequence[ActionRecord]:
        return self._repository.list_recent(
            self._list_limit
        )

    def get_action(
        self,
        action_id: str,
    ) -> ActionRecord:
        action = self._repository.get_action(
            action_id
        )
        if action is None:
            raise ValueError(
                self.ERROR_ACTION_NOT_FOUND
            )
        return action

    def list_goal_actions(
        self,
        goal_id: str,
    ) -> Sequence[ActionRecord]:
        return self._repository.list_by_goal(
            goal_id
        )
