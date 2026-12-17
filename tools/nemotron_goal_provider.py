# Dosya Yolu: REPO_ROOT/tools/nemotron_goal_provider.py
# Amac: Nemotron chat completion yanitini AURA goal proposal kontratina baglar
# Modul - Python Tool
# Version: 0.1.0
# Aciklama: Host kontrollu transport; varsayilan ag baglantisi veya dispatch yok
# Bagimli Oldugu Katman: Tool | Service

import json
from typing import Protocol

from services.goal_plan_contracts import GoalPlanRequest
from tools.aura_goal_proposal import (
    AURA_CAPABILITY, AURA_RESOURCE, decode_aura_goal_proposal,
)
from tools.worker_ipc_wire import strict_json_loads

MAX_RESPONSE_BYTES = 65536
MAX_COMPLETION_TOKENS = 2048
TIMEOUT_SECONDS = 30
PROMPT_VERSION = "aura-readonly-v1"
ERROR_CONFIG = "NEMOTRON_PROVIDER_CONFIG_INVALID"
ERROR_TRANSPORT = "NEMOTRON_PROVIDER_TRANSPORT_FAILED"
ERROR_RESPONSE = "NEMOTRON_PROVIDER_RESPONSE_INVALID"


class CompletionTransport(Protocol):
    def __call__(self, request: dict, *, timeout_seconds: int,
                 max_response_bytes: int) -> str: ...


class NemotronGoalProvider:
    def __init__(self, model: str, complete: CompletionTransport) -> None:
        if (not isinstance(model, str) or not model.strip()
                or model != model.strip() or len(model) > 256
                or not callable(complete)):
            raise ValueError(ERROR_CONFIG)
        self._model = model
        self._complete = complete

    # @dev-id NOVA10-NEMOTRON-010
    # @purpose Obtain a bounded read-only proposal from an explicit provider.
    # @reason The model must not receive host authority or choose execution rights.
    # @contract One call; transport enforces supplied timeout and byte budget.
    def propose(self, goal_id: str) -> GoalPlanRequest:
        if not isinstance(goal_id, str) or not goal_id.strip():
            raise ValueError(ERROR_CONFIG)
        schema = json.dumps({"steps": [{"capability": AURA_CAPABILITY,
                                        "resource": AURA_RESOURCE, "payload": {}}]})
        request = {
            "model": self._model,
            "messages": [
                {"role": "system", "content": PROMPT_VERSION +
                 ": Return exactly one JSON object, no markdown or tool calls."},
                {"role": "user", "content": "Propose this read-only plan: " + schema},
            ],
            "stream": False,
            "max_tokens": MAX_COMPLETION_TOKENS,
        }
        try:
            response = self._complete(request, timeout_seconds=TIMEOUT_SECONDS,
                                      max_response_bytes=MAX_RESPONSE_BYTES)
        except (OSError, RuntimeError, ValueError):
            raise RuntimeError(ERROR_TRANSPORT) from None
        return decode_aura_goal_proposal(goal_id, self._content(response))

    # @dev-id NOVA10-NEMOTRON-020
    # @purpose Accept only complete assistant text, not reasoning or tool calls.
    # @reason Ambiguous or partial model replies cannot enter the goal planner.
    def _content(self, raw: str) -> str:
        try:
            if (not isinstance(raw, str) or len(raw) > MAX_RESPONSE_BYTES
                    or len(raw.encode("utf-8")) > MAX_RESPONSE_BYTES):
                raise ValueError(ERROR_RESPONSE)
            response = strict_json_loads(raw)
            if (not isinstance(response, dict) or "error" in response
                    or response.get("model") != self._model):
                raise ValueError(ERROR_RESPONSE)
            choices = response.get("choices")
            if not isinstance(choices, list) or len(choices) != 1:
                raise ValueError(ERROR_RESPONSE)
            choice = choices[0]
            if not isinstance(choice, dict) or choice.get("finish_reason") != "stop":
                raise ValueError(ERROR_RESPONSE)
            message = choice.get("message")
            if (not isinstance(message, dict) or message.get("role") != "assistant"
                    or message.get("tool_calls") not in (None, [])
                    or message.get("function_call") is not None
                    or message.get("refusal") is not None
                    or not isinstance(message.get("content"), str)):
                raise ValueError(ERROR_RESPONSE)
            return message["content"]
        except (ValueError, UnicodeError, RecursionError):
            raise ValueError(ERROR_RESPONSE) from None
