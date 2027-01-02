# Dosya Yolu: REPO_ROOT/tools/aura_goal_proposal.py
# Amac: Model onerilerini mevcut AURA salt-okunur goal plan kontratina cevirir
# Modul - Python Tool
# Version: 0.1.0
# Aciklama: Yalniz proposal; ag, izin, persistence veya dispatch yapmaz
# Bagimli Oldugu Katman: Tool | Service

from services.goal_plan_contracts import GoalPlanField, GoalPlanRequest, GoalPlanStepRequest
from tools.worker_ipc_wire import strict_json_loads

AURA_CAPABILITY = "windows.list"
AURA_RESOURCE = "aura:desktop:local"
MAX_PROPOSAL_BYTES = 4096
ERROR_PROPOSAL = "AURA_GOAL_PROPOSAL_INVALID"
_STEP_FIELDS = frozenset({GoalPlanField.CAPABILITY, GoalPlanField.RESOURCE, GoalPlanField.PAYLOAD})


# @dev-id NOVA10-AURA-PROPOSAL-010
# @purpose Translate a model response into the existing host-owned goal plan request.
# @contract One fixed read-only step; trusted goal ID is never supplied by the model.
# GoalPlanService must still resolve providers and validate the existing authority.
def decode_aura_goal_proposal(goal_id: str, response: str) -> GoalPlanRequest:
    if not isinstance(goal_id, str) or not goal_id.strip():
        raise ValueError(ERROR_PROPOSAL)
    if not isinstance(response, str) or len(response) > MAX_PROPOSAL_BYTES:
        raise ValueError(ERROR_PROPOSAL)
    try:
        if len(response.encode("utf-8")) > MAX_PROPOSAL_BYTES:
            raise ValueError(ERROR_PROPOSAL)
        proposal = strict_json_loads(response)
    except (ValueError, UnicodeError, RecursionError):
        raise ValueError(ERROR_PROPOSAL) from None
    if not isinstance(proposal, dict) or set(proposal) != {GoalPlanField.STEPS}:
        raise ValueError(ERROR_PROPOSAL)
    steps = proposal[GoalPlanField.STEPS]
    if not isinstance(steps, list) or len(steps) != 1:
        raise ValueError(ERROR_PROPOSAL)
    step = steps[0]
    if (not isinstance(step, dict) or set(step) != _STEP_FIELDS
            or step[GoalPlanField.CAPABILITY] != AURA_CAPABILITY
            or step[GoalPlanField.RESOURCE] != AURA_RESOURCE
            or not isinstance(step[GoalPlanField.PAYLOAD], dict)
            or step[GoalPlanField.PAYLOAD]):
        raise ValueError(ERROR_PROPOSAL)
    return GoalPlanRequest(
        goal_id=goal_id,
        steps=(GoalPlanStepRequest(AURA_CAPABILITY, AURA_RESOURCE, "{}"),),
    )
