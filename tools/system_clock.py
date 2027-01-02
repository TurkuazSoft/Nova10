# 📄 Dosya Yolu: /nova9/tools/system_clock.py
# 📌 Amac: UTC zaman kaynagini Service katmanindan ayirmak
# 📌 Tool - Python
# Version: 1.3.0
# Aciklama: Test edilebilir deterministic service tasarimi icin merkezi clock adaptoru saglar.

# Bagimli Oldugu Katman: Tool

from datetime import datetime, timezone


class SystemClock:
    def now(self) -> datetime:
        return datetime.now(timezone.utc)
