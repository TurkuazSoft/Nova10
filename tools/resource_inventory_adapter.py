# 📄 Dosya Yolu: /nova9/tools/resource_inventory_adapter.py
# 📌 Amac: Host CPU, RAM ve GPU inventory bilgisini dis dunya adaptoru olarak saglamak
# 📌 Tool - Python
# Version: 1.5.0
# Aciklama: Heterogeneous GPU sistemlerinde stable device identity ve kapasite bilgisini Service katmanina verir.

# Bagimli Oldugu Katman: Tool

from abc import ABC, abstractmethod

from services.runtime_contracts import ResourceSnapshot


class ResourceInventoryAdapter(ABC):
    @abstractmethod
    def capture(self) -> ResourceSnapshot:
        raise NotImplementedError
