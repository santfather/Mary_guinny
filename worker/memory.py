"""STAGE 2: телеметрия памяти/swap и безопасная политика допуска (M-01/M-05).

Модуль чистый: не запускает рендер, не пишет в БД, не убивает процессы.
`MemoryMonitor` наблюдает последовательность `MemoryReading` и выдаёт
watch/high/critical; `ThermalGate` использует его для admission и mid-render
состояния. Давление 4 само по себе не является командой kill.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

GIB = 1024**3
MIB = 1024**2
LEVEL_NAMES = {0: "normal", 1: "watch", 2: "high", 3: "critical"}

_SWAP_RE = re.compile(r"(total|used|free)\s*=\s*([0-9.]+)\s*([MG])", re.IGNORECASE)


@dataclass(frozen=True)
class SwapReading:
    used_bytes: int | None = None
    free_bytes: int | None = None
    total_bytes: int | None = None
    source: str = "none"


@dataclass(frozen=True)
class MemoryReading:
    pressure: str = "unknown"
    pressure_level: int | None = None
    available_bytes: int | None = None
    swap: SwapReading | None = None


@dataclass(frozen=True)
class MemoryPolicy:
    """Пороги; defaults — гипотеза из аудита, конфигурируются CLI.

    Единицы: GiB/GiB/ratio. `memory.swap is None` означает «старый/тестовый
    источник без swap» и не блокирует; `SwapReading(source != "sysctl")` —
    реальный сбой probe и блокирует admission (fail-closed).
    """

    preview_min_available_gib: float = 6.5
    full_min_available_gib: float = 8.0
    min_swap_free_gib: float = 1.5
    watch_available_gib: float = 4.0
    high_available_gib: float = 2.5
    critical_available_gib: float = 0.7
    swap_watch_free_ratio: float = 0.25
    swap_high_free_ratio: float = 0.20
    swap_critical_free_ratio: float = 0.10
    swap_watch_growth_gib: float = 1.0
    swap_high_growth_gib: float = 4.0
    swap_critical_growth_gib: float = 8.0
    high_samples: int = 2
    critical_samples: int = 3
    recovery_samples: int = 2
    critical_cooldown_s: float = 1800.0
    # пауза после job, на котором был уровень high (2); раньше — жёстко 600 с
    high_cooldown_s: float = 600.0
    require_normal_pressure: bool = True

    def units(self) -> dict[str, str]:
        return {
            "available_gib": "GiB",
            "swap_free_gib": "GiB",
            "swap_growth_gib": "GiB",
            "sample_counts": "observations",
        }


@dataclass(frozen=True)
class MemoryAlert:
    level: int = 0
    reason: str | None = None
    blocked: bool = False
    samples: int = 0
    recovery_samples: int = 0


def parse_swapusage(text: str | None) -> SwapReading:
    """`sysctl -n vm.swapusage` → SwapReading; неизвестный формат — source=none."""

    if not text or not text.strip():
        return SwapReading(source="none")
    values: dict[str, int] = {}
    for key, number, unit in _SWAP_RE.findall(text):
        try:
            value = float(number)
        except ValueError:
            continue
        multiplier = MIB if unit.upper() == "M" else GIB
        values[key.lower()] = int(value * multiplier)
    if "total" not in values or "used" not in values:
        return SwapReading(source="invalid")
    total = values["total"]
    used = values["used"]
    free = values.get("free")
    if free is None:
        free = max(0, total - used)
    return SwapReading(
        used_bytes=used,
        free_bytes=free,
        total_bytes=total,
        source="sysctl",
    )


def _gib(value: int | None) -> float | None:
    return round(value / GIB, 3) if isinstance(value, int) else None


def _mib(value: int | None) -> int | None:
    return round(value / MIB) if isinstance(value, int) else None


def _swap_ratio(swap: SwapReading | None) -> float | None:
    if swap is None or swap.free_bytes is None or not swap.total_bytes:
        return None
    return swap.free_bytes / swap.total_bytes


class MemoryMonitor:
    """Состояние памяти за job + recovery после critical/high."""

    def __init__(self, policy: MemoryPolicy | None = None) -> None:
        self.policy = policy or MemoryPolicy()
        self.begin_job()

    def begin_job(self) -> None:
        self.level = 0
        self.reason: str | None = None
        self.max_level = 0
        self.min_available_bytes: int | None = None
        self.swap_start_bytes: int | None = None
        self.swap_peak_bytes: int | None = None
        self.swap_free_min_bytes: int | None = None
        self._high_count = 0
        self._critical_count = 0
        self._recovery_count = 0
        self._missing_count = 0
        self._observations = 0

    @property
    def blocked(self) -> bool:
        return self.level >= 2

    def _set(self, level: int, reason: str | None) -> None:
        self.level = level
        self.reason = reason
        self.max_level = max(self.max_level, level)

    def _admission_reading_ok(
        self, memory: MemoryReading, *, preview: bool
    ) -> tuple[bool, str | None]:
        if memory.available_bytes is None or memory.pressure_level is None:
            return False, "memory_unknown"
        if memory.pressure == "critical" or memory.pressure_level >= 4:
            return False, "memory_pressure_critical"
        if self.policy.require_normal_pressure and memory.pressure != "normal":
            return False, f"memory_pressure_{memory.pressure}"
        minimum = (
            self.policy.preview_min_available_gib
            if preview
            else self.policy.full_min_available_gib
        )
        if memory.available_bytes < minimum * GIB:
            return False, "memory_low"
        swap = memory.swap
        if swap is not None:
            if swap.source != "sysctl" or swap.free_bytes is None:
                return False, "swap_unknown"
            # total=0: swap-файлов ещё нет, macOS создаст их по требованию — это не
            # «swap кончился». Остальные проверки (RAM, давление) уже пройдены выше.
            if swap.total_bytes and swap.free_bytes < self.policy.min_swap_free_gib * GIB:
                return False, "swap_free_low"
        return True, None

    def admission(
        self, memory: MemoryReading, *, preview: bool = False
    ) -> tuple[bool, str | None]:
        """Допуск к следующему claim с recovery после high/critical."""

        ok, reason = self._admission_reading_ok(memory, preview=preview)
        if not ok:
            if self.blocked:
                self._recovery_count = 0
            return False, reason

        if self.level >= 2:
            self._recovery_count += 1
            if self._recovery_count >= self.policy.recovery_samples:
                self._set(0, "memory_recovered")
                self._recovery_count = 0
                return True, None
            return False, self.reason or f"memory_{LEVEL_NAMES.get(self.level, 'high')}"

        if self.level == 1:
            # Watch снимается первым нормальным допуском.
            self._set(0, "memory_recovered")
            self._recovery_count = 0
        return True, None

    def observe(self, memory: MemoryReading) -> MemoryAlert:
        """Mid-render sample; возвращает уровень, но ничего не убивает."""

        self._observations += 1
        if memory.available_bytes is None or memory.pressure_level is None:
            self._missing_count += 1
            if self._missing_count >= self.policy.critical_samples:
                self._set(2, "memory_unknown")
            return self._alert()
        self._missing_count = 0

        available = memory.available_bytes
        if self.min_available_bytes is None or available < self.min_available_bytes:
            self.min_available_bytes = available

        swap = memory.swap
        growth: int | None = None
        if swap is not None and swap.used_bytes is not None:
            if self.swap_start_bytes is None:
                self.swap_start_bytes = swap.used_bytes
            self.swap_peak_bytes = max(
                self.swap_peak_bytes or 0, swap.used_bytes
            )
            if swap.free_bytes is not None:
                self.swap_free_min_bytes = min(
                    self.swap_free_min_bytes
                    if self.swap_free_min_bytes is not None
                    else swap.free_bytes,
                    swap.free_bytes,
                )
            growth = max(0, swap.used_bytes - (self.swap_start_bytes or swap.used_bytes))

        ratio = _swap_ratio(swap)
        raw = 0
        reason: str | None = None
        if available < self.policy.critical_available_gib * GIB:
            raw, reason = 3, "memory_critical_available"
        elif ratio is not None and ratio < self.policy.swap_critical_free_ratio:
            raw, reason = 3, "memory_critical_swap_free"
        elif (
            growth is not None
            and growth > self.policy.swap_critical_growth_gib * GIB
        ):
            raw, reason = 3, "memory_critical_swap_growth"
        elif memory.pressure_level >= 4:
            raw, reason = 2, "memory_high_pressure"
        elif available < self.policy.high_available_gib * GIB:
            raw, reason = 2, "memory_high_available"
        elif ratio is not None and ratio < self.policy.swap_high_free_ratio:
            raw, reason = 2, "memory_high_swap_free"
        elif (
            growth is not None
            and growth > self.policy.swap_high_growth_gib * GIB
        ):
            raw, reason = 2, "memory_high_swap_growth"
        elif memory.pressure_level >= 2:
            raw, reason = 1, "memory_watch_pressure"
        elif available < self.policy.watch_available_gib * GIB:
            raw, reason = 1, "memory_watch_available"
        elif ratio is not None and ratio < self.policy.swap_watch_free_ratio:
            raw, reason = 1, "memory_watch_swap_free"
        elif (
            growth is not None
            and growth > self.policy.swap_watch_growth_gib * GIB
        ):
            raw, reason = 1, "memory_watch_swap_growth"

        if raw >= 3:
            self._critical_count += 1
            self._high_count = 0
            if self._critical_count >= self.policy.critical_samples:
                self._set(3, reason)
            elif self.level < 2:
                self._set(2, reason)
        elif raw == 2:
            self._high_count += 1
            self._critical_count = 0
            if self._high_count >= self.policy.high_samples:
                self._set(2, reason)
            elif self.level < 2:
                self._set(1, reason)
        elif raw == 1:
            self._high_count = 0
            self._critical_count = 0
            if self.level < 2:
                self._set(1, reason)
        else:
            self._high_count = 0
            self._critical_count = 0
            if self.level >= 2:
                self._recovery_count += 1
                if self._recovery_count >= self.policy.recovery_samples:
                    self._set(0, "memory_recovered")
                    self._recovery_count = 0
            else:
                self._set(0, None)
        return self._alert()

    def _alert(self) -> MemoryAlert:
        return MemoryAlert(
            level=self.level,
            reason=self.reason,
            blocked=self.blocked,
            samples=self._observations,
            recovery_samples=self._recovery_count,
        )

    def telemetry(self) -> dict[str, object]:
        growth = None
        if self.swap_start_bytes is not None and self.swap_peak_bytes is not None:
            growth = max(0, self.swap_peak_bytes - self.swap_start_bytes)
        return {
            "memory_level_max": self.max_level,
            "memory_level_current": self.level,
            "memory_reason": self.reason,
            "min_available_mb": _mib(self.min_available_bytes),
            "min_available_gib": _gib(self.min_available_bytes),
            "swap_used_mb_start": _mib(self.swap_start_bytes),
            "swap_used_mb_peak": _mib(self.swap_peak_bytes),
            "swap_free_mb_min": _mib(self.swap_free_min_bytes),
            "swap_growth_mb": _mib(growth),
            "swap_growth_gib": _gib(growth),
            "recovery_samples": self._recovery_count,
        }
