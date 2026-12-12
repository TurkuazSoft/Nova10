# Dosya Yolu: REPO_ROOT/tools/application_paths.py
# Amac: Nova10 varsayilan config ve runtime veri yollarini cozumlemek
# Modul - Python
# Version: 0.1.1
# Aciklama: Kurulum kokunden bagimsiz uygulama veri dizini
# Bagimli Oldugu Katman: Tool

import os
import sys
from pathlib import Path


APPLICATION_DIRECTORY = "Nova10"
CONFIG_DIRECTORY = "config"
DATA_PREFIX = "data"


def default_config_directory() -> str:
    return str(Path(__file__).resolve().parents[1] / CONFIG_DIRECTORY)


def default_data_root() -> Path:
    if sys.platform == "win32":
        value = os.environ.get("LOCALAPPDATA")
        if not value:
            raise ValueError("NOVA10_LOCALAPPDATA_MISSING")
        base = Path(value)
    elif sys.platform.startswith("linux"):
        value = os.environ.get("XDG_DATA_HOME")
        base = Path(value) if value else Path.home() / ".local" / "share"
    else:
        raise ValueError("NOVA10_PLATFORM_UNSUPPORTED")
    if not base.is_absolute():
        raise ValueError("NOVA10_DATA_ROOT_INVALID")
    root = base.resolve() / APPLICATION_DIRECTORY
    if root.resolve() != root:
        raise ValueError("NOVA10_DATA_ROOT_REDIRECTED")
    return root


def resolve_runtime_path(config_directory: str, configured_path: str) -> str:
    config_root = Path(config_directory).resolve()
    path = Path(configured_path)
    # Bundled defaults use the app-specific OS data root. Explicit external
    # configurations retain the imported relative-path contract.
    if config_root != Path(default_config_directory()).resolve():
        if path.is_absolute():
            return str(path)
        return str((config_root.parent / path).resolve())

    if (path.is_absolute() or path.drive or path.root or ".." in path.parts
            or len(path.parts) < 2 or path.parts[0] != DATA_PREFIX):
        raise ValueError("NOVA10_DEFAULT_DATA_PATH_INVALID")
    root = default_data_root()
    target = root.joinpath(*path.parts[1:]).resolve()
    if target == root or not target.is_relative_to(root):
        raise ValueError("NOVA10_DEFAULT_DATA_PATH_OUTSIDE_ROOT")
    return str(target)


def require_bundled_config_directory(config_directory: str) -> str:
    expected = Path(default_config_directory())
    if Path(config_directory).resolve() != expected:
        raise ValueError("NOVA10_WORKER_EXTERNAL_CONFIG_UNSUPPORTED")
    return str(expected)


def require_runtime_child_path(
    config_directory: str,
    configured_directory: str,
    supplied_path: str,
    expected_name: str | None = None,
) -> str:
    directory = Path(resolve_runtime_path(config_directory, configured_directory))
    path = Path(supplied_path)
    if (
        not path.is_absolute()
        or ".." in path.parts
        or path.parent != directory
        or path.resolve() != path
        or (expected_name is not None and path.name != expected_name)
    ):
        raise ValueError("NOVA10_WORKER_RUNTIME_PATH_INVALID")
    return str(path)
