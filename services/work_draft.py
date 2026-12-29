# Dosya Yolu: REPO_ROOT/services/work_draft.py
# Amac: Yetkisiz Work taslaginin sinirli, salt veri kontrati
# Modul - Python Service | Version: 0.1.0
# Bagimli Oldugu Katman: Workspace | Local Ollama
"""A draft is conversation data, not a Goal, capability grant or action."""
import json

from services.local_model_catalog import BY_ID

QUALIFIED_MODEL = BY_ID["qwen3:1.7b"]
TEXT_LIMIT = 600
MAX_STEPS = 8
MAX_LIST = 6
SYSTEM_PROMPT = (
    "Produce a practical draft plan in the user's language. Return only JSON "
    "with objective, steps (each with action and proposed_capability strings), "
    "and prerequisites (strings). All steps are proposals, not executed or authorized. "
    "Never claim any action was performed, access granted, or file changed. "
    "Describe capabilities in plain words, never tool calls, commands or payloads. "
    "Use concise text (at most 300 characters per field), 1-8 steps, 0-6 prerequisites. "
    "For a revision request, produce the complete revised draft."
)

def _string_schema():
    return {"type": "string", "minLength": 1, "maxLength": 300}

def draft_schema():
    return {"type": "object", "additionalProperties": False,
            "required": ["objective", "steps", "prerequisites"],
            "properties": {
                "objective": _string_schema(),
                "steps": {"type": "array", "minItems": 1, "maxItems": MAX_STEPS,
                          "items": {"type": "object", "additionalProperties": False,
                                    "required": ["action", "proposed_capability"],
                                    "properties": {"action": _string_schema(), "proposed_capability": _string_schema()}}},
                "prerequisites": {"type": "array", "maxItems": MAX_LIST, "items": _string_schema()}}}

def canonical_draft(value):
    def unique(pairs):
        result = dict(pairs)
        if len(result) != len(pairs):
            raise ValueError("WORK_DRAFT_INVALID")
        return result
    def valid_text(s):
        return (type(s) is str and bool(s.strip()) and len(s.encode("utf-8")) <= TEXT_LIMIT
                and all(ord(c) >= 32 and ord(c) != 127 for c in s))
    try:
        obj = json.loads(value, object_pairs_hook=unique)
        if type(obj) is not dict or set(obj) != {"objective", "steps", "prerequisites"}:
            raise ValueError()
        if not valid_text(obj["objective"]) or type(obj["steps"]) is not list or not 1 <= len(obj["steps"]) <= MAX_STEPS:
            raise ValueError()
        for step in obj["steps"]:
            if type(step) is not dict or set(step) != {"action", "proposed_capability"} or not all(valid_text(v) for v in step.values()):
                raise ValueError()
        if type(obj["prerequisites"]) is not list or len(obj["prerequisites"]) > MAX_LIST or not all(valid_text(v) for v in obj["prerequisites"]):
            raise ValueError()
        return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    except (ValueError, TypeError, RecursionError, UnicodeError):
        raise ValueError("WORK_DRAFT_INVALID") from None
