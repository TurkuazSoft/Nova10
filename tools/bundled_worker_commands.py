# Dosya Yolu: REPO_ROOT/tools/bundled_worker_commands.py
# Amac: Paketle gelen worker entrypoint'lerini mevcut Python ile eslemek
# Modul - Python
# Version: 0.1.1
# Aciklama: Normal veya native-owned observation komut cozumleme; yetki vermez
# Bagimli Oldugu Katman: Tool

import sys
from pathlib import Path
from typing import Mapping

from tools.application_paths import require_bundled_config_directory


WORKER_ENTRYPOINTS = {
    "goal_worker": ("NOVA10_GOAL_WORKER", "goal_worker.py"),
    "plugin_worker": ("NOVA10_PLUGIN_WORKER", "plugin_worker.py"),
}
NATIVE_WORKER_HOST_ENV = "NOVA10_NATIVE_WORKER_HOST"
INTERNAL_WORKER_MODE = "--internal-observe-worker"


def bundled_worker_commands(
    config_directory: str, launcher_profiles: Mapping[str, str],
    *, native_worker_host: str | None = None,
) -> dict[str, tuple[str, ...]]:
    root = Path(require_bundled_config_directory(config_directory)).parent
    if dict(launcher_profiles) != {
        profile: ref for profile, (ref, _) in WORKER_ENTRYPOINTS.items()
    }:
        raise ValueError("NOVA10_WORKER_PROFILES_INVALID")

    # Preserve the selected interpreter path (including virtualenv symlinks).
    python = Path(sys.executable)
    if not python.is_absolute() or not python.is_file():
        raise ValueError("NOVA10_WORKER_INTERPRETER_UNAVAILABLE")

    host = None
    if native_worker_host is not None:
        host = Path(native_worker_host)
        if not host.is_absolute() or not host.is_file():
            raise ValueError("NOVA10_NATIVE_WORKER_HOST_INVALID")

    commands = {}
    for profile, (_, file_name) in WORKER_ENTRYPOINTS.items():
        script = root / file_name
        if not script.is_file() or script.resolve() != script:
            raise ValueError("NOVA10_WORKER_ENTRYPOINT_UNAVAILABLE")
        if host is None:
            commands[profile] = (str(python), "-E", "-s", "-B", str(script))
        else:
            # The fixed native launcher owns the actual worker child. No
            # command string, script argument or authority is supplied by RPC.
            commands[profile] = (
                str(host), INTERNAL_WORKER_MODE, profile,
                "--app-root", str(root), "--python", str(python),
            )
    return commands
