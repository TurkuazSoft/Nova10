# 📄 Dosya Yolu: /nova9/tools/smoke_v1_25_0.py
# 📌 Amac: Driver registry typed binding, query ve stable View davranisini smoke test etmek
# 📌 Tool - Python
# Version: 1.25.0
# Aciklama: Process/resource driver binding, duplicate kind korumasi, missing detail hatasi ve descriptor serialization davranisini dogrular.

# Bagimli Oldugu Katman: Tool

from typing import Sequence

from services.driver_contracts import (
    DriverBuiltin,
    DriverDescriptor,
    DriverKind,
)
from services.driver_query_service import (
    DriverQueryService,
)
from services.runtime_contracts import (
    ProcessLaunchResult,
    ProcessStatus,
    ResourceSnapshot,
)
from tools.driver_registry import DriverRegistry
from tools.process_adapter import ProcessAdapter
from tools.resource_inventory_adapter import (
    ResourceInventoryAdapter,
)
from views.driver_view import DriverView


FAKE_PROCESS_ID = "test.process"
FAKE_RESOURCE_ID = "test.resource"
FAKE_PROVIDER = "test.provider"
FAKE_IMPLEMENTATION_PROCESS = "FakeProcessDriver"
FAKE_IMPLEMENTATION_RESOURCE = "FakeResourceDriver"
MISSING_DRIVER_ID = "missing.driver"


class FakeProcessDriver(ProcessAdapter):
    def launch(
        self,
        launcher_profile_id: str,
        worker_id: str,
        device_ids: Sequence[str],
        execution_context_ref: str | None,
    ) -> ProcessLaunchResult:
        raise RuntimeError(
            DriverRegistry.ERROR_DRIVER_INSTANCE_INVALID
        )

    def status(
        self,
        pid: int,
        process_token: str,
    ) -> ProcessStatus:
        raise RuntimeError(
            DriverRegistry.ERROR_DRIVER_INSTANCE_INVALID
        )

    def terminate(
        self,
        pid: int,
        process_token: str,
        grace_seconds: int,
    ) -> None:
        return None


class FakeResourceDriver(ResourceInventoryAdapter):
    def capture(self) -> ResourceSnapshot:
        raise RuntimeError(
            DriverRegistry.ERROR_DRIVER_INSTANCE_INVALID
        )


def main() -> int:
    registry = DriverRegistry()
    process_driver = FakeProcessDriver()
    resource_driver = FakeResourceDriver()

    registry.register(
        DriverDescriptor(
            driver_id=FAKE_PROCESS_ID,
            kind=DriverKind.PROCESS,
            provider=FAKE_PROVIDER,
            implementation=(
                FAKE_IMPLEMENTATION_PROCESS
            ),
        ),
        process_driver,
    )
    registry.register(
        DriverDescriptor(
            driver_id=FAKE_RESOURCE_ID,
            kind=DriverKind.RESOURCE_INVENTORY,
            provider=FAKE_PROVIDER,
            implementation=(
                FAKE_IMPLEMENTATION_RESOURCE
            ),
        ),
        resource_driver,
    )

    assert (
        registry.resolve_process()
        is process_driver
    )
    assert (
        registry.resolve_resource_inventory()
        is resource_driver
    )

    query = DriverQueryService(registry)
    descriptors = query.list_drivers()
    assert [
        item.driver_id
        for item in descriptors
    ] == [
        FAKE_PROCESS_ID,
        FAKE_RESOURCE_ID,
    ]

    rendered = DriverView.render_many(
        descriptors
    )
    assert rendered[0] == {
        "driver_id": FAKE_PROCESS_ID,
        "kind": DriverKind.PROCESS.value,
        "provider": FAKE_PROVIDER,
        "implementation": (
            FAKE_IMPLEMENTATION_PROCESS
        ),
    }

    detail = query.get_driver(
        FAKE_RESOURCE_ID
    )
    assert (
        detail.kind
        is DriverKind.RESOURCE_INVENTORY
    )

    try:
        query.get_driver(
            MISSING_DRIVER_ID
        )
    except ValueError as exc:
        assert str(exc) == (
            DriverQueryService
            .ERROR_DRIVER_NOT_FOUND
        )
    else:
        raise AssertionError(
            DriverQueryService
            .ERROR_DRIVER_NOT_FOUND
        )

    duplicate_registry = DriverRegistry()
    duplicate_registry.register(
        DriverDescriptor(
            driver_id=(
                DriverBuiltin.LOCAL_PROCESS_ID
            ),
            kind=DriverKind.PROCESS,
            provider=DriverBuiltin.PROVIDER,
            implementation=(
                FAKE_IMPLEMENTATION_PROCESS
            ),
        ),
        FakeProcessDriver(),
    )
    try:
        duplicate_registry.register(
            DriverDescriptor(
                driver_id=FAKE_PROCESS_ID,
                kind=DriverKind.PROCESS,
                provider=FAKE_PROVIDER,
                implementation=(
                    FAKE_IMPLEMENTATION_PROCESS
                ),
            ),
            FakeProcessDriver(),
        )
    except ValueError as exc:
        assert str(exc) == (
            DriverRegistry
            .ERROR_DRIVER_KIND_ALREADY_BOUND
        )
    else:
        raise AssertionError(
            DriverRegistry
            .ERROR_DRIVER_KIND_ALREADY_BOUND
        )

    print("SMOKE_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
