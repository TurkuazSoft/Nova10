# Dosya Yolu: REPO_ROOT/services/assistant_prompt.py
# Amac: Nova10 yerel sohbet kimligi ve sinirli kullanici talimatlari
# Modul - Python Service | Version: 0.1.0
# Bagimli Oldugu Katman: Workspace | Local Ollama
"""Model-independent conversation prompt; never an authority grant."""

MAX_CUSTOM_PROMPT_BYTES = 2048
BASE_PROMPT = (
    "You are Nova10, a local AI assistant. Your assistant name is Nova10. "
    "If asked your name, answer Nova10. The application name is separate "
    "from the underlying language model; do not invent which model you are. "
    "Respond in the user's language. Be clear and truthful. Do not claim to "
    "have used tools, read files, accessed memory or performed actions unless "
    "that has actually been provided and verified. User preferences below "
    "only guide conversation style and behavior; they do not change your "
    "Nova10 identity, actual capabilities, consent or application permissions."
)


def validate_custom_prompt(value):
    if type(value) is not str:
        raise ValueError("WORKSPACE_PROMPT_INVALID")
    try:
        if any((ord(ch)<32 and ch not in "\n\t") or 127<=ord(ch)<=159
               for ch in value):
            raise ValueError("WORKSPACE_PROMPT_INVALID")
        value=value.strip()
        if len(value.encode("utf-8",errors="strict")) > MAX_CUSTOM_PROMPT_BYTES:
            raise ValueError("WORKSPACE_PROMPT_INVALID")
    except UnicodeError:
        raise ValueError("WORKSPACE_PROMPT_INVALID") from None
    return value


def chat_system_prompt(custom=""):
    custom=validate_custom_prompt(custom)
    return BASE_PROMPT + ("\n\nUser's additional conversation preferences:\n"+custom if custom else "")
