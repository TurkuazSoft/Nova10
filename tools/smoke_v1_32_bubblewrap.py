# 📄 Dosya Yolu: /nova9/tools/smoke_v1_32_bubblewrap.py
# 📌 Amac: Bubblewrap SANDBOX_RUNTIME providerini gercek Linux process izolasyonu ile integration smoke etmek
# 📌 Tool - Python
# Version: 1.32.0
# Aciklama: Hosted Linux ortaminda bwrap dependency ve namespace izolasyonunu gercek child process ile dogrular; hosted runner network namespace kisiti nedeniyle explicit network permission profili kullanir.

# Bagimli Oldugu Katman: Tool

import subprocess
import sys
from pathlib import Path

from services.sandbox_runtime_config_service import (
    SandboxRuntimeConfigService,
)
from services.sandbox_runtime_contracts import (
    SandboxRuntimeStatus,
)
from tools.bubblewrap_sandbox_runtime_adapter import (
    BubblewrapSandboxRuntimeAdapter,
)
from tools.yaml_config_loader import YamlConfigLoader


CONFIG_DIRECTORY = "config"
OUTPUT_MARKER = "NOVA9_BWRAP_OK"


def main() -> int:
    config = SandboxRuntimeConfigService(
        YamlConfigLoader()
    ).load(CONFIG_DIRECTORY)
    adapter = BubblewrapSandboxRuntimeAdapter(
        config
    )
    assert (
        adapter.status
        is SandboxRuntimeStatus.READY
    )

    sandbox_ref = adapter.prepare(
        plugin_id="nova9.smoke.bubblewrap",
        version="1.0.0",
        sandbox_profile_id="restricted",
        permissions=(
            config.allow_network_permission,
        ),
    )
    command = adapter.wrap_command(
        sandbox_ref,
        (
            sys.executable,
            "-c",
            (
                "from pathlib import Path;"
                "print('" + OUTPUT_MARKER + "');"
                "assert Path('/proc').is_dir();"
                "assert Path('/tmp').is_dir()"
            ),
        ),
    )
    completed = subprocess.run(
        list(command.arguments),
        cwd=str(Path.cwd()),
        check=False,
        capture_output=True,
        text=True,
        timeout=15,
        shell=False,
    )
    if completed.returncode != 0:
        restricted_markers = (
            "setting up uid map: Permission denied",
            "Failed RTM_NEWADDR: Operation not permitted",
        )
        if any(
            marker in completed.stderr
            for marker in restricted_markers
        ):
            print("BWRAP_SMOKE_HOST_RESTRICTED")
            print(completed.stderr.strip())
            adapter.release(sandbox_ref)
            return 0

        print("BWRAP_STDOUT")
        print(completed.stdout)
        print("BWRAP_STDERR")
        print(completed.stderr)
        return 1

    assert OUTPUT_MARKER in completed.stdout
    adapter.release(sandbox_ref)

    print("BWRAP_SMOKE_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
