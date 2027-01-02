# Dosya Yolu: REPO_ROOT/tools/operator_cli_composition_root.py
# Amac: Operator CLI Controller, Service, Tool ve View dependency graph'ini kurmak
# Tool - Python
# Version: 1.12.2
# Aciklama: Typed CLI config, read-only token discovery ve loopback Control Plane client composition uygular.

# Bagimli Oldugu Katman: Tool

from dataclasses import dataclass
from tools.application_paths import resolve_runtime_path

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
        view = OperatorCliView()
        client = self.build_client(config_directory)
        service = OperatorCliService(client=client)
        return OperatorCliComposition(
            controller=OperatorCliController(service=service, view=view),
            view=view,
        )

    def build_client(
        self,
        config_directory: str,
        *,
        bound_address: tuple[str, int] | None = None,
    ) -> ControlPlaneClient:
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

        host, port = config.host, config.port
        if bound_address is not None:
            bound_host, bound_port = bound_address
            if bound_port != port or (
                host != "localhost" and bound_host != host
            ):
                raise ValueError("NOVA10_CONTROL_PLANE_ENDPOINT_MISMATCH")
            host = bound_host

        return ControlPlaneClient(
            host=host,
            port=port,
            bearer_token=token,
            request_timeout_seconds=(
                config.request_timeout_seconds
            ),
            max_response_bytes=(
                config.max_response_bytes
            ),
        )

    @staticmethod
    def _runtime_path(
        config_directory: str,
        configured_path: str,
    ) -> str:
        return resolve_runtime_path(config_directory, configured_path)
