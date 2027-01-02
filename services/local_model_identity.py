# Dosya Yolu: REPO_ROOT/services/local_model_identity.py
# Amac: Ortak yerel model etiketi dogrulamasi; ag veya yetki yok
# Modul - Python Service | Version: 0.1.0
# Bagimli Oldugu Katman: Workspace
import re

# Ollama short tags, namespaced models and already-installed HF GGUF tags.
# Identifiers are data only; HTTP always targets the fixed loopback server.
MODEL_NAME_MAX = 256
MODEL_PATTERN = re.compile(
    r"(?:(?P<registry>hf\.co|registry\.ollama\.ai)/)?"
    r"(?:(?P<namespace>[A-Za-z0-9][A-Za-z0-9_-]{0,63})/)?"
    r"(?P<model>[A-Za-z0-9][A-Za-z0-9_.-]{0,127})"
    r"(?::(?P<tag>[A-Za-z0-9][A-Za-z0-9_.-]{0,63}))?",
    re.IGNORECASE,
)


def model_identity(value):
    """Validate and normalize aliases solely for identity comparisons."""
    if type(value) is not str or len(value) > MODEL_NAME_MAX or "cloud" in value.lower():
        return None
    match = MODEL_PATTERN.fullmatch(value)
    if match is None:
        return None
    registry, namespace, model, tag = match.group("registry", "namespace", "model", "tag")
    if registry is not None and namespace is None:
        return None
    return ((registry or "registry.ollama.ai").lower(), (namespace or "library").lower(),
            model.lower(), (tag or "latest").lower())

def specialized_model(value):
    identity=model_identity(value)
    return identity is not None and identity[2] in ("nova10-bilge-9b-base","nova10-bilge-27b-translate")

def validate_profile_model(value):
    if type(value) is not str or (value and (model_identity(value) is None or specialized_model(value))):
        raise ValueError("WORKSPACE_PROFILE_MODEL_INVALID")
    return value
