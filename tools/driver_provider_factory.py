# 📄 Dosya Yolu: /nova9/tools/driver_provider_factory.py
# 📌 Amac: Allowlisted driver provider_type degerlerinden concrete driver instance uretim sinirini tanimlamak
# 📌 Tool - Python
# Version: 1.27.0
# Aciklama: Arbitrary dynamic import yerine kod icinde kayitli provider builder'lari kullanarak concrete driver olusturur.

# Bagimli Oldugu Katman: Tool

from abc import ABC, abstractmethod
from collections.abc import Callable
from typing import Mapping

from services.driver_contracts import DriverKind


DriverBuilder = Callable[
    [Mapping[str, str]],
    object,
]


class DriverProviderFactory(ABC):
    @abstractmethod
    def build(
        self,
        kind: DriverKind,
        provider_type: str,
        config: Mapping[str, str],
    ) -> object:
        raise NotImplementedError


class RegisteredDriverProviderFactory(
    DriverProviderFactory
):
    ERROR_PROVIDER_UNSUPPORTED = (
        "DRIVER_PROVIDER_TYPE_UNSUPPORTED"
    )

    def __init__(
        self,
        builders: Mapping[
            tuple[DriverKind, str],
            DriverBuilder,
        ],
    ) -> None:
        self._builders = dict(builders)

    def build(
        self,
        kind: DriverKind,
        provider_type: str,
        config: Mapping[str, str],
    ) -> object:
        builder = self._builders.get(
            (
                kind,
                provider_type,
            )
        )
        if builder is None:
            raise ValueError(
                self.ERROR_PROVIDER_UNSUPPORTED
            )
        return builder(config)
