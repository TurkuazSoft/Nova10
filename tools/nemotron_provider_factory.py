# Dosya Yolu: REPO_ROOT/tools/nemotron_provider_factory.py
# Amac: Nemotron provider ve mevcut SECRET_STORE baglantisini host tarafinda kurar
# Modul - Python Tool
# Version: 0.3.0
# Aciklama: Varsayilan kapali; endpoint onayi ve sabit secret referansi gerekir
# Bagimli Oldugu Katman: Tool | Service

from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlsplit

import yaml

from services.secret_store_contracts import SecretStoreReadStatus
from tools.nemotron_goal_provider import NemotronGoalProvider
from tools.nemotron_http_transport import NemotronHttpTransport
from tools.secret_store_adapter import SecretStoreAdapter
from tools.yaml_config_loader import YamlConfigLoader

CONFIG_FILE = "nemotron.yml"
ROOT_SECTION = "nemotron"
SECRET_NAME = "nemotron/api_key"
ERROR_CONFIG = "NEMOTRON_FACTORY_CONFIG_INVALID"
ERROR_APPROVAL = "NEMOTRON_FACTORY_ENDPOINT_NOT_APPROVED"
ERROR_SECRET = "NEMOTRON_FACTORY_SECRET_UNAVAILABLE"
_FIELDS = frozenset({"enabled", "model", "endpoint"})


# @dev-id NOVA10-NEMOTRON-FACTORY-020
# @purpose Resolve the exact approved destination without credentials or network.
# @contract Disabled remains inert; review cannot build a live provider.
def read_nemotron_target(
    config_directory: str,
    loader: YamlConfigLoader,
    *,
    approved_endpoint: str | None = None,
) -> tuple[str, str] | None:
    try:
        config = loader.load(str(Path(config_directory) / CONFIG_FILE))
        section = config.get(ROOT_SECTION)
        if (set(config) != {ROOT_SECTION} or not isinstance(section, dict)
                or set(section) != _FIELDS or type(section["enabled"]) is not bool):
            raise ValueError(ERROR_CONFIG)
        if not section["enabled"]:
            return None
        endpoint, model = section["endpoint"], section["model"]
        # Validate both before retrieving any credential.
        transport = NemotronHttpTransport(endpoint)
        NemotronGoalProvider(model, transport, endpoint=endpoint)
    except (ValueError, OSError, TypeError, yaml.YAMLError):
        raise ValueError(ERROR_CONFIG) from None
    if endpoint != approved_endpoint:
        raise PermissionError(ERROR_APPROVAL)
    return endpoint, model


# @dev-id NOVA10-NEMOTRON-FACTORY-010
# @purpose Compose an explicitly approved endpoint with the existing secret store.
# @contract Disabled returns None before any secret lookup; no request is sent here.
def build_nemotron_provider(
    config_directory: str,
    loader: YamlConfigLoader,
    resolve_secret_store: Callable[[], SecretStoreAdapter],
    *,
    approved_endpoint: str | None = None,
) -> NemotronGoalProvider | None:
    target = read_nemotron_target(config_directory, loader, approved_endpoint=approved_endpoint)
    if target is None:
        return None
    endpoint, model = target
    if urlsplit(endpoint).scheme == "http":
        return NemotronGoalProvider(model, NemotronHttpTransport(endpoint), endpoint=endpoint)
    try:
        result = resolve_secret_store().read(SECRET_NAME)
        if result.status is not SecretStoreReadStatus.FOUND or not result.value:
            raise ValueError(ERROR_SECRET)
        transport = NemotronHttpTransport(endpoint, token=result.value)
    except (ValueError, OSError, RuntimeError, TypeError, AttributeError):
        raise RuntimeError(ERROR_SECRET) from None
    return NemotronGoalProvider(model, transport, endpoint=endpoint)
