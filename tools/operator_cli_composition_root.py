# 📄 Dosya Yolu: /nova9/tools/operator_cli_composition_root.py
# 📌 Amac: Operator CLI Controller, Service, Tool ve View dependency graph'ini kurmak
# 📌 Tool - Python
# Version: 1.12.1
# Aciklama: Typed CLI config, read-only token discovery ve loopback Control Plane client composition uygular.

# Bagimli Oldugu Katman: Tool

from dataclasses import dataclass
from pathlib import Path

from controllers.operator_cli_controller import (
    OperatorCliController,
)
from services.operator_cli_config_service import (
    OperatorCliConfigService,
)
from services.operator_cli_service import (
    OperatorCliService,
)
from tools.control_plane_client import ControlPlaneClient
from tools.control_plane_credential_store import (
    ControlPlaneCredentialStore,
)
from tools.yaml_config_loader import YamlConfigLoader
from views.operator_cli_view import OperatorCliView


@dataclass(frozen=True)
class OperatorCliComposition:
    controller: OperatorCliController
    view: OperatorCliView


class OperatorCliCompositionRoot:
    def build(
        self,
        config_directory: str,
    ) -> OperatorCliComposition:
        config = OperatorCliConfigService(
            YamlConfigLoader()
        ).load(config_directory)

        credential_directory = self._runtime_path(
            config_directory,
            config.credential_directory,
        )
        token = ControlPlaneCredentialStore(
            credential_directory,
            create_directory=False,
        ).read_existing()

        view = OperatorCliView()
        client = ControlPlaneClient(
            host=config.host,
            port=config.port,
            bearer_token=token,
            request_timeout_seconds=(
                config.request_timeout_seconds
            ),
            max_response_bytes=(
                config.max_response_bytes
            ),
        )
        service = OperatorCliService(
            client=client
        )
        return OperatorCliComposition(
            controller=OperatorCliController(
                service=service,
                view=view,
            ),
            view=view,
        )

    @staticmethod
    def _runtime_path(
        config_directory: str,
        configured_path: str,
    ) -> str:
        path = Path(configured_path)
        if path.is_absolute():
            return str(path)
        project_root = (
            Path(config_directory).resolve().parent
        )
        return str(
            (project_root / path).resolve()
        )
