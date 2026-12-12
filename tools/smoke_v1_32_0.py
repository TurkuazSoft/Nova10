# 📄 Dosya Yolu: /nova9/tools/smoke_v1_32_0.py
# 📌 Amac: SANDBOX_RUNTIME provider config, registry ve command enforcement davranisini behavioral smoke ile dogrulamak
# 📌 Tool - Python
# Version: 1.32.0
# Aciklama: bubblewrap, nsjail ve container providerlarinin dependency gate, opaque profile ve network fail-closed commandlarini deterministik test eder.

# Bagimli Oldugu Katman: Tool

import json
import tempfile
from pathlib import Path

import tools.command_sandbox_runtime_adapter as command_runtime
from services.driver_contracts import DriverDescriptor, DriverKind
from services.driver_provider_config_service import DriverProviderConfigService
from services.sandbox_runtime_config_service import SandboxRuntimeConfigService
from tools.bubblewrap_sandbox_runtime_adapter import (
    BubblewrapSandboxRuntimeAdapter,
)
from tools.container_sandbox_runtime_adapter import (
    ContainerSandboxRuntimeAdapter,
)
from tools.driver_registry import DriverRegistry
from tools.local_process_adapter import LocalProcessAdapter
from tools.nsjail_sandbox_runtime_adapter import (
    NsJailSandboxRuntimeAdapter,
)
from tools.sandbox_execution_context_resolver import (
    SandboxExecutionContextResolver,
)
from tools.yaml_config_loader import YamlConfigLoader
from services.worker_ipc_contracts import WorkerIpcField


CONFIG_DIRECTORY = "config"
PLUGIN_ID = "nova9.plugin.sandbox-smoke"
PLUGIN_VERSION = "1.0.0"
PROFILE_ID = "default-worker"


def main() -> int:
    loader = YamlConfigLoader()
    config = SandboxRuntimeConfigService(
        loader
    ).load(CONFIG_DIRECTORY)

    assert config.bubblewrap_executable == "bwrap"
    assert config.nsjail_executable == "nsjail"
    assert config.container_executable == "docker"
    assert config.allow_network_permission == "network.outbound"
    assert (
        config.filesystem_write_permission
        == "filesystem.write"
    )

    providers = DriverProviderConfigService(
        loader
    ).load(CONFIG_DIRECTORY)
    sandbox_providers = [
        item
        for item in providers
        if item.kind is DriverKind.SANDBOX_RUNTIME
    ]
    assert len(sandbox_providers) == 3
    assert not any(item.enabled for item in sandbox_providers)
    assert {
        item.provider_type
        for item in sandbox_providers
    } == {
        "bubblewrap",
        "nsjail",
        "container",
    }

    original_which = command_runtime.which
    command_runtime.which = (
        lambda executable: "/usr/bin/" + executable
    )
    try:
        bubblewrap = BubblewrapSandboxRuntimeAdapter(
            config
        )
        sandbox_ref = bubblewrap.prepare(
            PLUGIN_ID,
            PLUGIN_VERSION,
            PROFILE_ID,
            (),
        )
        wrapped = bubblewrap.wrap_command(
            sandbox_ref,
            ("python", "plugin_worker.py"),
        )
        assert wrapped.arguments[0] == "bwrap"
        assert "--unshare-all" in wrapped.arguments
        assert "--share-net" not in wrapped.arguments
        assert wrapped.arguments[-2:] == (
            "python",
            "plugin_worker.py",
        )

        bubblewrap_network = (
            BubblewrapSandboxRuntimeAdapter(
                config
            )
        )
        network_ref = bubblewrap_network.prepare(
            PLUGIN_ID,
            PLUGIN_VERSION,
            PROFILE_ID,
            (config.allow_network_permission,),
        )
        network_command = (
            bubblewrap_network.wrap_command(
                network_ref,
                ("python", "plugin_worker.py"),
            )
        )
        assert "--share-net" in network_command.arguments

        nsjail = NsJailSandboxRuntimeAdapter(config)
        nsjail_ref = nsjail.prepare(
            PLUGIN_ID,
            PLUGIN_VERSION,
            PROFILE_ID,
            (),
        )
        nsjail_command = nsjail.wrap_command(
            nsjail_ref,
            ("python", "plugin_worker.py"),
        )
        assert nsjail_command.arguments[0] == "nsjail"
        assert "--disable_clone_newnet" not in (
            nsjail_command.arguments
        )
        assert "--bindmount_ro" in (
            nsjail_command.arguments
        )
        assert "--tmpfsmount" in (
            nsjail_command.arguments
        )

        try:
            bubblewrap.prepare(
                PLUGIN_ID,
                PLUGIN_VERSION,
                PROFILE_ID,
                (
                    config.filesystem_write_permission,
                ),
            )
        except PermissionError:
            pass
        else:
            raise AssertionError(
                "FILESYSTEM_WRITE_MUST_FAIL_CLOSED"
            )

        container = ContainerSandboxRuntimeAdapter(
            config
        )
        container_ref = container.prepare(
            PLUGIN_ID,
            PLUGIN_VERSION,
            PROFILE_ID,
            (),
        )
        container_command = container.wrap_command(
            container_ref,
            ("python", "plugin_worker.py"),
        )
        assert container_command.arguments[:2] == (
            "docker",
            "run",
        )
        assert "--read-only" in container_command.arguments
        assert "--cap-drop=ALL" in container_command.arguments
        network_index = (
            container_command.arguments.index(
                "--network"
            )
        )
        assert (
            container_command.arguments[
                network_index + 1
            ]
            == "none"
        )

        with tempfile.TemporaryDirectory() as temp_directory:
            context_path = (
                Path(temp_directory)
                / "plugin.context.json"
            )
            context_path.write_text(
                json.dumps(
                    {
                        WorkerIpcField.SANDBOX_REF: (
                            network_ref
                        )
                    }
                ),
                encoding="utf-8",
            )
            local_process = LocalProcessAdapter(
                launcher_profiles={},
                sandbox_runtime=(
                    bubblewrap_network
                ),
                sandbox_context_resolver=(
                    SandboxExecutionContextResolver()
                ),
            )
            enforced_arguments = (
                local_process._launch_arguments(
                    '["python","plugin_worker.py"]',
                    str(context_path),
                )
            )
            assert enforced_arguments[0] == "bwrap"
            assert "--share-net" in enforced_arguments
            assert enforced_arguments[-2:] == [
                "python",
                "plugin_worker.py",
            ]

        registry = DriverRegistry()
        registry.register(
            DriverDescriptor(
                driver_id="test.sandbox.bubblewrap",
                kind=DriverKind.SANDBOX_RUNTIME,
                provider="test",
                implementation=(
                    "BubblewrapSandboxRuntimeAdapter"
                ),
            ),
            bubblewrap,
        )
        assert (
            registry.resolve_sandbox_runtime()
            is bubblewrap
        )

        bubblewrap.release(sandbox_ref)
        try:
            bubblewrap.wrap_command(
                sandbox_ref,
                ("python",),
            )
        except ValueError:
            pass
        else:
            raise AssertionError(
                "SANDBOX_RELEASE_MUST_INVALIDATE_REF"
            )
    finally:
        command_runtime.which = original_which

    print("SMOKE_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
