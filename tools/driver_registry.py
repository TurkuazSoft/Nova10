# 📄 Dosya Yolu: /nova9/tools/driver_registry.py
# 📌 Amac: Nova9 trusted low-level driver implementasyonlarini typed kind ve kimlige gore bind etmek
# 📌 Tool - Python
# Version: 1.32.0
# Aciklama: Her driver kind icin tek aktif binding, deterministic descriptor listesi ve fail-closed resolve davranisi saglar.

# Bagimli Oldugu Katman: Tool

from services.driver_contracts import (
    DriverDescriptor,
    DriverKind,
)
from tools.face_identity_adapter import FaceIdentityAdapter
from tools.process_adapter import ProcessAdapter
from tools.resource_inventory_adapter import (
    ResourceInventoryAdapter,
)
from tools.secret_store_adapter import (
    SecretStoreAdapter,
)
from tools.sandbox_runtime_adapter import (
    SandboxRuntimeAdapter,
)
from tools.virtual_display_adapter import (
    VirtualDisplayAdapter,
)


class DriverRegistry:
    ERROR_DRIVER_ID_INVALID = "DRIVER_ID_INVALID"
    ERROR_DRIVER_PROVIDER_INVALID = (
        "DRIVER_PROVIDER_INVALID"
    )
    ERROR_DRIVER_IMPLEMENTATION_INVALID = (
        "DRIVER_IMPLEMENTATION_INVALID"
    )
    ERROR_DRIVER_ID_ALREADY_BOUND = (
        "DRIVER_ID_ALREADY_BOUND"
    )
    ERROR_DRIVER_KIND_ALREADY_BOUND = (
        "DRIVER_KIND_ALREADY_BOUND"
    )
    ERROR_DRIVER_NOT_FOUND = "DRIVER_NOT_FOUND"
    ERROR_DRIVER_KIND_NOT_FOUND = (
        "DRIVER_KIND_NOT_FOUND"
    )
    ERROR_DRIVER_INSTANCE_INVALID = (
        "DRIVER_INSTANCE_INVALID"
    )
    ERROR_DRIVER_INTERFACE_MISMATCH = (
        "DRIVER_INTERFACE_MISMATCH"
    )

    def __init__(self) -> None:
        self._descriptors: dict[
            str,
            DriverDescriptor,
        ] = {}
        self._instances: dict[str, object] = {}
        self._by_kind: dict[DriverKind, str] = {}

    def register(
        self,
        descriptor: DriverDescriptor,
        instance: object,
    ) -> None:
        self._validate_descriptor(descriptor)
        if instance is None:
            raise ValueError(
                self.ERROR_DRIVER_INSTANCE_INVALID
            )
        self._validate_instance(
            descriptor.kind,
            instance,
        )
        if (
            descriptor.driver_id
            in self._descriptors
        ):
            raise ValueError(
                self.ERROR_DRIVER_ID_ALREADY_BOUND
            )
        if descriptor.kind in self._by_kind:
            raise ValueError(
                self.ERROR_DRIVER_KIND_ALREADY_BOUND
            )

        self._descriptors[
            descriptor.driver_id
        ] = descriptor
        self._instances[
            descriptor.driver_id
        ] = instance
        self._by_kind[
            descriptor.kind
        ] = descriptor.driver_id

    def resolve(
        self,
        kind: DriverKind,
    ) -> object:
        driver_id = self._by_kind.get(kind)
        if driver_id is None:
            raise KeyError(
                self.ERROR_DRIVER_KIND_NOT_FOUND
            )
        return self._instances[driver_id]

    def resolve_process(
        self,
    ) -> ProcessAdapter:
        instance = self.resolve(
            DriverKind.PROCESS
        )
        if not isinstance(
            instance,
            ProcessAdapter,
        ):
            raise TypeError(
                self.ERROR_DRIVER_INTERFACE_MISMATCH
            )
        return instance

    def resolve_resource_inventory(
        self,
    ) -> ResourceInventoryAdapter:
        instance = self.resolve(
            DriverKind.RESOURCE_INVENTORY
        )
        if not isinstance(
            instance,
            ResourceInventoryAdapter,
        ):
            raise TypeError(
                self.ERROR_DRIVER_INTERFACE_MISMATCH
            )
        return instance

    def resolve_face_identity(
        self,
    ) -> FaceIdentityAdapter:
        instance = self.resolve(
            DriverKind.FACE_IDENTITY
        )
        if not isinstance(
            instance,
            FaceIdentityAdapter,
        ):
            raise TypeError(
                self.ERROR_DRIVER_INTERFACE_MISMATCH
            )
        return instance

    def resolve_virtual_display(
        self,
    ) -> VirtualDisplayAdapter:
        instance = self.resolve(
            DriverKind.VIRTUAL_DISPLAY
        )
        if not isinstance(
            instance,
            VirtualDisplayAdapter,
        ):
            raise TypeError(
                self.ERROR_DRIVER_INTERFACE_MISMATCH
            )
        return instance

    def resolve_secret_store(
        self,
    ) -> SecretStoreAdapter:
        instance = self.resolve(
            DriverKind.SECRET_STORE
        )
        if not isinstance(
            instance,
            SecretStoreAdapter,
        ):
            raise TypeError(
                self.ERROR_DRIVER_INTERFACE_MISMATCH
            )
        return instance

    def resolve_sandbox_runtime(
        self,
    ) -> SandboxRuntimeAdapter:
        instance = self.resolve(
            DriverKind.SANDBOX_RUNTIME
        )
        if not isinstance(
            instance,
            SandboxRuntimeAdapter,
        ):
            raise TypeError(
                self.ERROR_DRIVER_INTERFACE_MISMATCH
            )
        return instance

    def get(
        self,
        driver_id: str,
    ) -> object:
        instance = self._instances.get(driver_id)
        if instance is None:
            raise KeyError(
                self.ERROR_DRIVER_NOT_FOUND
            )
        return instance

    def descriptor(
        self,
        driver_id: str,
    ) -> DriverDescriptor:
        descriptor = self._descriptors.get(
            driver_id
        )
        if descriptor is None:
            raise KeyError(
                self.ERROR_DRIVER_NOT_FOUND
            )
        return descriptor

    def list_descriptors(
        self,
    ) -> tuple[DriverDescriptor, ...]:
        return tuple(
            self._descriptors[driver_id]
            for driver_id in sorted(
                self._descriptors
            )
        )

    @classmethod
    def _validate_instance(
        cls,
        kind: DriverKind,
        instance: object,
    ) -> None:
        expected = {
            DriverKind.PROCESS: ProcessAdapter,
            DriverKind.RESOURCE_INVENTORY: (
                ResourceInventoryAdapter
            ),
            DriverKind.FACE_IDENTITY: (
                FaceIdentityAdapter
            ),
            DriverKind.VIRTUAL_DISPLAY: (
                VirtualDisplayAdapter
            ),
            DriverKind.SECRET_STORE: (
                SecretStoreAdapter
            ),
            DriverKind.SANDBOX_RUNTIME: (
                SandboxRuntimeAdapter
            ),
        }.get(kind)
        if (
            expected is None
            or not isinstance(
                instance,
                expected,
            )
        ):
            raise TypeError(
                cls.ERROR_DRIVER_INTERFACE_MISMATCH
            )

    @classmethod
    def _validate_descriptor(
        cls,
        descriptor: DriverDescriptor,
    ) -> None:
        if (
            not isinstance(
                descriptor.driver_id,
                str,
            )
            or not descriptor.driver_id.strip()
        ):
            raise ValueError(
                cls.ERROR_DRIVER_ID_INVALID
            )
        if not isinstance(
            descriptor.kind,
            DriverKind,
        ):
            raise ValueError(
                cls.ERROR_DRIVER_KIND_NOT_FOUND
            )
        if (
            not isinstance(
                descriptor.provider,
                str,
            )
            or not descriptor.provider.strip()
        ):
            raise ValueError(
                cls.ERROR_DRIVER_PROVIDER_INVALID
            )
        if (
            not isinstance(
                descriptor.implementation,
                str,
            )
            or not descriptor.implementation.strip()
        ):
            raise ValueError(
                cls.ERROR_DRIVER_IMPLEMENTATION_INVALID
            )
