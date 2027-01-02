# 📄 Dosya Yolu: /nova9/tools/host_resource_inventory_adapter.py
# 📌 Amac: Gercek host CPU, RAM ve NVIDIA GPU inventory bilgisini Runtime Supervisor'a saglamak
# 📌 Tool - Python
# Version: 1.8.0
# Aciklama: psutil ve sabit nvidia-smi query ile stable GPU UUID, total/free VRAM, backend ve architecture bilgisini toplar.

# Bagimli Oldugu Katman: Tool

import csv
import shutil
import subprocess
from io import StringIO

import psutil

from services.runtime_contracts import (
    GpuDevice,
    ResourceSnapshot,
)
from tools.resource_inventory_adapter import ResourceInventoryAdapter
from tools.system_clock import SystemClock


class HostResourceInventoryAdapter(ResourceInventoryAdapter):
    NVIDIA_SMI = "nvidia-smi"

    def __init__(self, clock: SystemClock) -> None:
        self._clock = clock

    def capture(self) -> ResourceSnapshot:
        memory = psutil.virtual_memory()
        return ResourceSnapshot(
            logical_cpu_count=psutil.cpu_count(logical=True) or 1,
            total_memory_mb=self._bytes_to_mb(memory.total),
            available_memory_mb=self._bytes_to_mb(
                memory.available
            ),
            gpus=self._capture_nvidia_gpus(),
            captured_at=self._clock.now(),
        )

    def _capture_nvidia_gpus(self) -> tuple[GpuDevice, ...]:
        executable = shutil.which(self.NVIDIA_SMI)
        if executable is None:
            return ()

        query = (
            "--query-gpu=uuid,name,memory.total,"
            "memory.free,compute_cap"
        )
        process = subprocess.run(
            [
                executable,
                query,
                "--format=csv,noheader,nounits",
            ],
            check=False,
            capture_output=True,
            text=True,
            timeout=10,
            shell=False,
        )
        if process.returncode != 0:
            return self._capture_nvidia_without_compute_cap(
                executable
            )

        return self._parse_nvidia_csv(
            process.stdout,
            has_compute_cap=True,
        )

    def _capture_nvidia_without_compute_cap(
        self,
        executable: str,
    ) -> tuple[GpuDevice, ...]:
        process = subprocess.run(
            [
                executable,
                (
                    "--query-gpu=uuid,name,memory.total,"
                    "memory.free"
                ),
                "--format=csv,noheader,nounits",
            ],
            check=False,
            capture_output=True,
            text=True,
            timeout=10,
            shell=False,
        )
        if process.returncode != 0:
            return ()
        return self._parse_nvidia_csv(
            process.stdout,
            has_compute_cap=False,
        )

    def _parse_nvidia_csv(
        self,
        raw: str,
        has_compute_cap: bool,
    ) -> tuple[GpuDevice, ...]:
        devices: list[GpuDevice] = []
        reader = csv.reader(StringIO(raw))

        for row in reader:
            expected = 5 if has_compute_cap else 4
            if len(row) != expected:
                continue

            uuid = row[0].strip()
            name = row[1].strip()
            total = self._integer(row[2])
            free = self._integer(row[3])
            compute_cap = (
                row[4].strip()
                if has_compute_cap
                else None
            )
            if (
                not uuid
                or not name
                or total is None
                or free is None
            ):
                continue

            devices.append(
                GpuDevice(
                    device_id="nvidia:" + uuid,
                    name=name,
                    vram_total_mb=total,
                    backend="CUDA",
                    architecture=self._architecture(
                        name,
                        compute_cap,
                    ),
                    healthy=True,
                    vram_available_mb=max(
                        0,
                        min(total, free),
                    ),
                )
            )

        devices.sort(key=lambda item: item.device_id)
        return tuple(devices)

    @staticmethod
    def _architecture(
        name: str,
        compute_cap: str | None,
    ) -> str | None:
        normalized = name.casefold()
        if "rtx 50" in normalized:
            return "Blackwell"
        if "rtx 40" in normalized:
            return "Ada"
        if "rtx 30" in normalized:
            return "Ampere"

        if compute_cap:
            major_minor = compute_cap.split(".", 1)
            if major_minor[0] == "12":
                return "Blackwell"
            if compute_cap == "8.9":
                return "Ada"
            if compute_cap in {"8.0", "8.6"}:
                return "Ampere"
        return None

    @staticmethod
    def _bytes_to_mb(value: int) -> int:
        return int(value // (1024 * 1024))

    @staticmethod
    def _integer(value: str) -> int | None:
        try:
            return int(value.strip())
        except ValueError:
            return None
