# Dosya Yolu: REPO_ROOT/tools/bundled_worker_commands.py
# Amac: Paketle gelen worker entrypoint'lerini mevcut Python ile eslemek
# Modul - Python
# Version: 0.1.0
# Aciklama: Komut cozumleme; process baslatmaz veya yetki vermez
# Bagimli Oldugu Katman: Tool

import sys
from pathlib import Path
from typing import Mapping

from tools.application_paths import require_bundled_config_directory


WORKER_ENTRYPOINTS = {
    "goal_worker": ("NOVA10_GOAL_WORKER", "goal_worker.py"),
    "plugin_worker": ("NOVA10_PLUGIN_WORKER", "plugin_worker.py"),
}


def bundled_worker_commands(
    config_directory: str, launcher_profiles: Mapping[str, str]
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

    commands = {}
    for profile, (_, file_name) in WORKER_ENTRYPOINTS.items():
        script = root / file_name
        if not script.is_file() or script.resolve() != script:
            raise ValueError("NOVA10_WORKER_ENTRYPOINT_UNAVAILABLE")
        commands[profile] = (str(python), "-E", "-s", "-B", str(script))
    return commands
