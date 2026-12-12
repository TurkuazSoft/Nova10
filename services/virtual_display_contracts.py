# 📄 Dosya Yolu: /nova9/services/virtual_display_contracts.py
# 📌 Amac: Virtual display config, session ve lifecycle status kontratlarini typed tanimlamak
# 📌 Service - Python
# Version: 1.30.0
# Aciklama: VIRTUAL_DISPLAY driver konfigurasyonu ve runtime session metadata modelini merkezi tutar.

# Bagimli Oldugu Katman: Service

from dataclasses import dataclass
from enum import Enum


class VirtualDisplayState(str, Enum):
    STOPPED = "STOPPED"
    STARTING = "STARTING"
    RUNNING = "RUNNING"


@dataclass(frozen=True)
class VirtualDisplayConfig:
    executable: str
    weston_executable: str
    xpra_executable: str
    wayland_socket_name: str
    runtime_directory: str
    display_number: int
    screen_index: int
    width: int
    height: int
    depth: int
    startup_timeout_seconds: float
    poll_interval_seconds: float


@dataclass(frozen=True)
class VirtualDisplaySession:
    display: str | None
    screen_spec: str
    environment: tuple[
        tuple[str, str],
        ...,
    ] = ()
    provider_type: str = "unknown"


@dataclass(frozen=True)
class VirtualDisplayStatus:
    state: VirtualDisplayState
    display: str | None
    provider_type: str = "unknown"
