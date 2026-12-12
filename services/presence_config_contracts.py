# 📄 Dosya Yolu: /nova9/services/presence_config_contracts.py
# 📌 Amac: Presence lease ve periodic face check runtime config kontratlarini typed tanimlamak
# 📌 Service - Python
# Version: 1.26.0
# Aciklama: Presence lease TTL, periodic face check ve fail-closed policy ayarlarini merkezi typed modelde tutar.

# Bagimli Oldugu Katman: Service

from dataclasses import dataclass


@dataclass(frozen=True)
class PresenceRuntimeConfig:
    lease_seconds: int
    periodic_face_check_enabled: bool
    periodic_face_check_interval_seconds: int
    fail_closed: bool
