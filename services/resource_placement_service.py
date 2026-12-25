# 📄 Dosya Yolu: /nova9/services/resource_placement_service.py
# 📌 Amac: Workload resource requestlerini heterogeneous CPU/GPU inventory uzerinde deterministic olarak yerlestirmek
# 📌 Service - Python
# Version: 1.7.2
# Aciklama: Model-aware VRAM headroom, multi-GPU scoring, leased device filtering, admission ve CPU fallback karari uretir.

# Bagimli Oldugu Katman: Service

from itertools import combinations
from typing import AbstractSet

from services.runtime_contracts import GpuDevice, ResourceSnapshot
from services.scheduler_contracts import (
    PlacementCandidate,
    PlacementDecision,
    PlacementKind,
    PlacementOutcome,
    SchedulingRequestRecord,
)


class ResourcePlacementService:
    REASON_CPU_CAPACITY = "SCHEDULER_CPU_CAPACITY_OK"
    REASON_MEMORY_CAPACITY = "SCHEDULER_MEMORY_CAPACITY_OK"
    REASON_GPU_SINGLE = "SCHEDULER_GPU_SINGLE_SELECTED"
    REASON_GPU_MULTI = "SCHEDULER_GPU_MULTI_SELECTED"
    REASON_CPU_ONLY = "SCHEDULER_CPU_ONLY_SELECTED"
    REASON_CPU_FALLBACK = "SCHEDULER_CPU_FALLBACK_SELECTED"
    REASON_BACKEND_MATCH = "SCHEDULER_PREFERRED_BACKEND_MATCH"
    REASON_ARCH_MATCH = "SCHEDULER_PREFERRED_ARCHITECTURE_MATCH"
    REASON_VRAM_FIT = "SCHEDULER_VRAM_FIT"
    REASON_DEVICE_BUSY = "SCHEDULER_DEVICE_BUSY"
    REASON_MEMORY_BUSY = "SCHEDULER_MEMORY_BUSY"
    REASON_DEVICE_UNHEALTHY = "SCHEDULER_DEVICE_UNHEALTHY"
    REASON_VRAM_PRESSURE = "SCHEDULER_GPU_VRAM_PRESSURE"

    ERROR_CPU_CAPACITY = "SCHEDULER_CPU_CAPACITY_INSUFFICIENT"
    ERROR_MEMORY_CAPACITY = "SCHEDULER_MEMORY_CAPACITY_INSUFFICIENT"
    ERROR_GPU_CAPACITY = "SCHEDULER_GPU_CAPACITY_INSUFFICIENT"
    ERROR_GPU_COUNT = "SCHEDULER_GPU_COUNT_INSUFFICIENT"

    def __init__(
        self,
        host_memory_reserve_mb: int,
        cpu_fallback_enabled: bool,
        gpu_vram_headroom_mb: int,
        max_gpu_count: int,
        prefer_single_gpu: bool,
        preferred_backend_bonus: int,
        preferred_architecture_bonus: int,
        fewer_gpu_bonus: int,
        exact_fit_bonus: int,
        vram_waste_penalty_divisor: int,
        max_candidate_combinations: int,
        require_same_backend_for_multi_gpu: bool,
    ) -> None:
        self._host_memory_reserve_mb = host_memory_reserve_mb
        self._cpu_fallback_enabled = cpu_fallback_enabled
        self._gpu_vram_headroom_mb = gpu_vram_headroom_mb
        self._max_gpu_count = max_gpu_count
        self._prefer_single_gpu = prefer_single_gpu
        self._preferred_backend_bonus = preferred_backend_bonus
        self._preferred_architecture_bonus = preferred_architecture_bonus
        self._fewer_gpu_bonus = fewer_gpu_bonus
        self._exact_fit_bonus = exact_fit_bonus
        self._vram_waste_penalty_divisor = max(
            1,
            vram_waste_penalty_divisor,
        )
        self._max_candidate_combinations = max(
            1,
            max_candidate_combinations,
        )
        self._require_same_backend_for_multi_gpu = (
            require_same_backend_for_multi_gpu
        )

    def decide(
        self,
        request: SchedulingRequestRecord,
        snapshot: ResourceSnapshot,
        leased_device_ids: AbstractSet[str],
    ) -> PlacementDecision:
        base_reasons: list[str] = []

        if request.min_cpu_count > snapshot.logical_cpu_count:
            return self._rejected(self.ERROR_CPU_CAPACITY)

        base_reasons.append(self.REASON_CPU_CAPACITY)

        total_usable_memory = max(
            0,
            snapshot.total_memory_mb - self._host_memory_reserve_mb,
        )
        available_usable_memory = max(
            0,
            snapshot.available_memory_mb - self._host_memory_reserve_mb,
        )

        if request.min_memory_mb > total_usable_memory:
            return self._rejected(self.ERROR_MEMORY_CAPACITY)

        if request.min_memory_mb > available_usable_memory:
            return PlacementDecision(
                outcome=PlacementOutcome.WAIT,
                candidate=None,
                explanation_codes=(
                    self.REASON_CPU_CAPACITY,
                    self.REASON_MEMORY_BUSY,
                ),
                error_code=None,
            )

        base_reasons.append(self.REASON_MEMORY_CAPACITY)

        required_vram_mb = self._required_vram(request)
        if required_vram_mb <= 0:
            return PlacementDecision(
                outcome=PlacementOutcome.ADMITTED,
                candidate=PlacementCandidate(
                    device_ids=(),
                    placement_kind=PlacementKind.CPU_ONLY,
                    total_vram_mb=0,
                    score=0,
                    explanation_codes=tuple(
                        base_reasons + [self.REASON_CPU_ONLY]
                    ),
                ),
                explanation_codes=tuple(
                    base_reasons + [self.REASON_CPU_ONLY]
                ),
                error_code=None,
            )

        hardware_gpus = tuple(snapshot.gpus)
        healthy_gpus = tuple(
            gpu for gpu in hardware_gpus
            if gpu.healthy
        )
        available_gpus = tuple(
            gpu for gpu in healthy_gpus
            if gpu.device_id not in leased_device_ids
        )

        candidate = self._best_gpu_candidate(
            request,
            available_gpus,
            required_vram_mb,
            base_reasons,
        )
        if candidate is not None:
            return PlacementDecision(
                outcome=PlacementOutcome.ADMITTED,
                candidate=candidate,
                explanation_codes=candidate.explanation_codes,
                error_code=None,
            )

        cpu_fallback = self._cpu_fallback(
            request,
            available_usable_memory,
            required_vram_mb,
            base_reasons,
        )
        if cpu_fallback is not None:
            return cpu_fallback

        hardware_capacity = self._can_hardware_ever_fit(
            request,
            hardware_gpus,
            required_vram_mb,
        )
        if not hardware_capacity:
            if len(hardware_gpus) < max(1, request.min_gpu_count):
                return self._rejected(self.ERROR_GPU_COUNT)
            return self._rejected(self.ERROR_GPU_CAPACITY)

        wait_reasons = list(base_reasons)
        if any(not gpu.healthy for gpu in hardware_gpus):
            wait_reasons.append(self.REASON_DEVICE_UNHEALTHY)
        if leased_device_ids:
            wait_reasons.append(self.REASON_DEVICE_BUSY)
        if any(
            gpu.vram_available_mb is not None
            and gpu.vram_available_mb < gpu.vram_total_mb
            for gpu in healthy_gpus
        ):
            wait_reasons.append(self.REASON_VRAM_PRESSURE)
        if len(wait_reasons) == len(base_reasons):
            wait_reasons.append(self.REASON_DEVICE_BUSY)

        return PlacementDecision(
            outcome=PlacementOutcome.WAIT,
            candidate=None,
            explanation_codes=tuple(wait_reasons),
            error_code=None,
        )

    def _best_gpu_candidate(
        self,
        request: SchedulingRequestRecord,
        gpus: tuple[GpuDevice, ...],
        required_vram_mb: int,
        base_reasons: list[str],
    ) -> PlacementCandidate | None:
        if not gpus:
            return None

        minimum_count = max(1, request.min_gpu_count)
        configured_max = min(
            self._max_gpu_count,
            request.max_gpu_count,
            len(gpus),
        )
        if configured_max < minimum_count:
            return None

        if not request.allow_multi_gpu:
            configured_max = min(configured_max, 1)
            minimum_count = 1

        ordered = tuple(sorted(gpus, key=lambda item: item.device_id))
        candidates: list[PlacementCandidate] = []
        seen = 0

        for count in range(minimum_count, configured_max + 1):
            for group in combinations(ordered, count):
                seen += 1
                if seen > self._max_candidate_combinations:
                    break

                if (
                    count > 1
                    and self._require_same_backend_for_multi_gpu
                    and len({item.backend.casefold() for item in group}) > 1
                ):
                    continue

                total_vram = sum(
                    self._available_vram(item)
                    for item in group
                )
                if total_vram < required_vram_mb:
                    continue

                device_ids = tuple(item.device_id for item in group)
                reasons = list(base_reasons)
                reasons.append(self.REASON_VRAM_FIT)
                placement_kind = (
                    PlacementKind.GPU_SINGLE
                    if count == 1
                    else PlacementKind.GPU_MULTI
                )
                reasons.append(
                    self.REASON_GPU_SINGLE
                    if count == 1
                    else self.REASON_GPU_MULTI
                )

                backend_matches = self._all_match(
                    group,
                    request.preferred_backend,
                    "backend",
                )
                if backend_matches:
                    reasons.append(self.REASON_BACKEND_MATCH)

                arch_matches = self._all_match(
                    group,
                    request.preferred_architecture,
                    "architecture",
                )
                if arch_matches:
                    reasons.append(self.REASON_ARCH_MATCH)

                waste = total_vram - required_vram_mb
                score = 1_000_000
                score += (
                    self._preferred_backend_bonus
                    if backend_matches
                    else 0
                )
                score += (
                    self._preferred_architecture_bonus
                    if arch_matches
                    else 0
                )
                score += self._fewer_gpu_bonus * (
                    self._max_gpu_count - count + 1
                )
                if self._prefer_single_gpu and count == 1:
                    score += self._fewer_gpu_bonus
                if waste == 0:
                    score += self._exact_fit_bonus
                score -= waste // self._vram_waste_penalty_divisor

                candidates.append(
                    PlacementCandidate(
                        device_ids=device_ids,
                        placement_kind=placement_kind,
                        total_vram_mb=total_vram,
                        score=score,
                        explanation_codes=tuple(reasons),
                    )
                )
            if seen > self._max_candidate_combinations:
                break

        if not candidates:
            return None

        candidates.sort(
            key=lambda item: (
                -item.score,
                item.total_vram_mb,
                item.device_ids,
            )
        )
        return candidates[0]

    def _cpu_fallback(
        self,
        request: SchedulingRequestRecord,
        available_usable_memory: int,
        required_vram_mb: int,
        base_reasons: list[str],
    ) -> PlacementDecision | None:
        if (
            not self._cpu_fallback_enabled
            or not request.allow_cpu_fallback
        ):
            return None

        required_memory = request.min_memory_mb + required_vram_mb
        if required_memory > available_usable_memory:
            return None

        reasons = tuple(
            base_reasons + [self.REASON_CPU_FALLBACK]
        )
        return PlacementDecision(
            outcome=PlacementOutcome.ADMITTED,
            candidate=PlacementCandidate(
                device_ids=(),
                placement_kind=PlacementKind.CPU_FALLBACK,
                total_vram_mb=0,
                score=0,
                explanation_codes=reasons,
            ),
            explanation_codes=reasons,
            error_code=None,
        )

    def _can_hardware_ever_fit(
        self,
        request: SchedulingRequestRecord,
        gpus: tuple[GpuDevice, ...],
        required_vram_mb: int,
    ) -> bool:
        if not gpus:
            return False
        minimum_count = max(1, request.min_gpu_count)
        maximum_count = min(
            self._max_gpu_count,
            request.max_gpu_count,
            len(gpus),
        )
        if not request.allow_multi_gpu:
            maximum_count = min(maximum_count, 1)
            minimum_count = 1
        if maximum_count < minimum_count:
            return False

        if (
            maximum_count > 1
            and self._require_same_backend_for_multi_gpu
        ):
            backends: dict[str, list[int]] = {}
            for gpu in gpus:
                backends.setdefault(
                    gpu.backend.casefold(),
                    [],
                ).append(gpu.vram_total_mb)
            for values in backends.values():
                values.sort(reverse=True)
                if (
                    len(values) >= minimum_count
                    and sum(values[:maximum_count])
                    >= required_vram_mb
                ):
                    return True
            return False

        ordered_vram = sorted(
            (gpu.vram_total_mb for gpu in gpus),
            reverse=True,
        )
        return sum(ordered_vram[:maximum_count]) >= required_vram_mb

    def _required_vram(
        self,
        request: SchedulingRequestRecord,
    ) -> int:
        requested = request.model_vram_mb + request.runtime_vram_mb
        if requested <= 0:
            return 0
        return requested + self._gpu_vram_headroom_mb

    @staticmethod
    def _available_vram(gpu: GpuDevice) -> int:
        if gpu.vram_available_mb is None:
            return gpu.vram_total_mb
        return max(
            0,
            min(gpu.vram_total_mb, gpu.vram_available_mb),
        )

    @staticmethod
    def _all_match(
        gpus,
        preferred: str | None,
        attribute: str,
    ) -> bool:
        if preferred is None:
            return False
        normalized = preferred.casefold()
        return all(
            (
                getattr(gpu, attribute) is not None
                and str(getattr(gpu, attribute)).casefold() == normalized
            )
            for gpu in gpus
        )

    @staticmethod
    def _rejected(error_code: str) -> PlacementDecision:
        return PlacementDecision(
            outcome=PlacementOutcome.REJECTED,
            candidate=None,
            explanation_codes=(),
            error_code=error_code,
        )
