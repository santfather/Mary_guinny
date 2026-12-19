"""WP-THERMAL-02: thermal-safe допуск воркера без GPU и реальных прогонов.

Все системные пробы подменены: thermal/power/memory приходят из заглушки,
время — из управляемых часов, поэтому тесты детерминированы.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
WORKER_DIR = REPO_ROOT / "worker"
for path in (REPO_ROOT, WORKER_DIR):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import thermal  # noqa: E402
from thermal import (  # noqa: E402
    EventLog,
    KeepAwake,
    MemoryMonitor,
    MemoryPolicy,
    MemoryReading,
    PowerReading,
    Probes,
    SwapReading,
    ThermalGate,
    ThermalReading,
    parse_power,
    parse_low_power_mode,
    parse_pressure_level,
    parse_swapusage,
    parse_thermal,
    parse_vm_stat,
    parse_iso,
)

GIB = 1024**3
AC = PowerReading("ac", 100.0)
BATTERY = PowerReading("battery", 80.0)
BATTERY_LOW = PowerReading("battery", 42.0)
NORMAL = MemoryReading("normal", 1, 8 * GIB)
WARNING = MemoryReading("warning", 2, 8 * GIB)
CRITICAL = MemoryReading("critical", 4, 8 * GIB)
LOW_MEMORY = MemoryReading("normal", 1, 3 * GIB)


class Clock:
    def __init__(self, start: datetime | None = None) -> None:
        self.value = start or datetime(2026, 11, 4, 12, 0, tzinfo=timezone.utc)

    def now(self) -> datetime:
        return self.value

    def advance(self, seconds: float) -> None:
        self.value += timedelta(seconds=seconds)


class StubProbes(Probes):
    def __init__(
        self,
        *,
        thermal_state: str = "nominal",
        power: PowerReading = AC,
        memory: MemoryReading = NORMAL,
        total: int = 16 * GIB,
        low_power_mode: bool | None = False,
    ) -> None:
        super().__init__(helper=None)
        self.thermal_state = thermal_state
        self.power_reading = power
        self.memory_reading = memory
        self.total = total
        self.low_power_reading = low_power_mode

    def thermal(self) -> ThermalReading:
        return ThermalReading(self.thermal_state, "process_info")

    def power(self) -> PowerReading:
        return self.power_reading

    def memory(self) -> MemoryReading:
        return self.memory_reading

    def total_memory_bytes(self) -> int | None:
        return self.total

    def low_power_mode(self) -> bool | None:
        # WP-THERMAL-03: тестовый источник, реальный `pmset` в тестах не вызывается.
        return self.low_power_reading


def make_gate(
    tmp_path: Path,
    *,
    profile: str = "eco",
    probes: StubProbes | None = None,
    clock: Clock | None = None,
    **kwargs,
) -> ThermalGate:
    return ThermalGate(
        profile=profile,
        state_path=tmp_path / "thermal-state.json",
        log_path=tmp_path / "thermal-events.jsonl",
        probes=probes or StubProbes(),
        now=(clock or Clock()).now,
        poll_seconds=kwargs.pop("poll_seconds", 60.0),
        **kwargs,
    )


# --- матрица допуска ---------------------------------------------------


def test_off_profile_allows_without_checks(tmp_path: Path) -> None:
    gate = make_gate(
        tmp_path,
        profile="off",
        probes=StubProbes(thermal_state="critical", power=BATTERY, memory=CRITICAL),
    )
    decision = gate.before_next()
    assert decision.allowed
    assert decision.reason == "guard_disabled"


@pytest.mark.parametrize("state", ["serious", "critical"])
def test_hot_thermal_state_pauses(tmp_path: Path, state: str) -> None:
    gate = make_gate(tmp_path, probes=StubProbes(thermal_state=state))
    decision = gate.before_next()
    assert not decision.allowed
    assert decision.reason == f"thermal_{state}"
    assert decision.wait_seconds == 60.0


def test_fair_and_nominal_allow_new_job(tmp_path: Path) -> None:
    for state in ("fair", "nominal"):
        gate = make_gate(tmp_path, probes=StubProbes(thermal_state=state))
        assert gate.before_next().allowed


def test_eco_requires_ac_power(tmp_path: Path) -> None:
    gate = make_gate(tmp_path, probes=StubProbes(power=BATTERY))
    decision = gate.before_next()
    assert not decision.allowed
    assert decision.reason == "power_not_ac"


def test_eco_battery_needs_permission_and_charge(tmp_path: Path) -> None:
    low = make_gate(
        tmp_path, probes=StubProbes(power=BATTERY_LOW), allow_battery=True
    )
    assert low.before_next().reason == "battery_low"

    enough = make_gate(
        tmp_path, probes=StubProbes(power=BATTERY), allow_battery=True
    )
    assert enough.before_next().allowed


def test_eco_unconfirmed_power_source_is_blocked(tmp_path: Path) -> None:
    gate = make_gate(tmp_path, probes=StubProbes(power=PowerReading("unknown")))
    assert gate.before_next().reason == "power_unknown"


def test_balanced_does_not_require_ac(tmp_path: Path) -> None:
    gate = make_gate(tmp_path, profile="balanced", probes=StubProbes(power=BATTERY))
    assert gate.before_next().allowed


@pytest.mark.parametrize(
    ("memory", "reason"),
    [
        (WARNING, "memory_pressure_warning"),
        (CRITICAL, "memory_pressure_critical"),
        (LOW_MEMORY, "memory_low"),
    ],
)
def test_eco_memory_checks(
    tmp_path: Path, memory: MemoryReading, reason: str
) -> None:
    gate = make_gate(tmp_path, probes=StubProbes(memory=memory))
    decision = gate.before_next()
    assert not decision.allowed
    assert decision.reason == reason


def test_memory_pause_is_not_a_stop(tmp_path: Path) -> None:
    """Q-30: нехватка памяти — пауза, процесс и рендер не завершаются."""

    probes = StubProbes(memory=LOW_MEMORY)
    gate = make_gate(tmp_path, probes=probes)
    decision = gate.before_next()
    assert not decision.allowed
    assert gate.snapshot()["pause"]["active"] is True

    probes.memory_reading = NORMAL
    assert gate.before_next().allowed


# --- cooldown и партия -------------------------------------------------


def test_unknown_thermal_uses_conservative_cooldown(tmp_path: Path) -> None:
    clock = Clock()
    gate = make_gate(
        tmp_path,
        profile="balanced",
        probes=StubProbes(thermal_state="unknown"),
        clock=clock,
    )
    gate.after_job(job_id="j1")
    state = gate.snapshot()
    next_allowed = datetime.fromisoformat(state["cooldown"]["next_allowed_at"])
    assert (next_allowed - clock.now()).total_seconds() == 900.0
    assert state["batch"]["size"] == 3  # профиль не меняется, сокращается партия


def test_unknown_thermal_batch_shrinks_to_two(tmp_path: Path) -> None:
    clock = Clock()
    gate = make_gate(
        tmp_path,
        profile="balanced",
        probes=StubProbes(thermal_state="unknown"),
        clock=clock,
    )
    gate.after_job(job_id="j1")
    clock.advance(1000)
    gate.after_job(job_id="j2")
    state = gate.snapshot()
    assert state["batch"]["consecutive_jobs"] == 0
    next_allowed = datetime.fromisoformat(state["cooldown"]["next_allowed_at"])
    assert (next_allowed - clock.now()).total_seconds() == 1200.0


def test_fair_doubles_cooldown(tmp_path: Path) -> None:
    clock = Clock()
    gate = make_gate(
        tmp_path,
        profile="balanced",
        probes=StubProbes(thermal_state="fair"),
        clock=clock,
    )
    gate.after_job(job_id="j1")
    next_allowed = datetime.fromisoformat(
        gate.snapshot()["cooldown"]["next_allowed_at"]
    )
    assert (next_allowed - clock.now()).total_seconds() == 960.0


def test_batch_cooldown_and_reset(tmp_path: Path) -> None:
    clock = Clock()
    gate = make_gate(tmp_path, probes=StubProbes(), clock=clock)
    gate.after_job(job_id="j0")
    clock.advance(1000)
    gate.after_job(job_id="j1")
    clock.advance(1000)
    gate.after_job(job_id="j2")
    state = gate.snapshot()
    assert state["batch"]["consecutive_jobs"] == 0
    next_allowed = datetime.fromisoformat(state["cooldown"]["next_allowed_at"])
    assert (next_allowed - clock.now()).total_seconds() == 1200.0


def test_cooldown_blocks_until_next_allowed(tmp_path: Path) -> None:
    clock = Clock()
    gate = make_gate(tmp_path, probes=StubProbes(), clock=clock)
    gate.after_job(job_id="j1")

    blocked = gate.before_next()
    assert not blocked.allowed
    assert blocked.reason == "cooldown"
    assert blocked.wait_seconds == 60.0  # не больше poll_seconds

    clock.advance(480)
    assert gate.before_next().allowed


def test_cooldown_survives_restart(tmp_path: Path) -> None:
    clock = Clock()
    first = make_gate(tmp_path, probes=StubProbes(), clock=clock)
    first.after_job(job_id="j1")

    clock.advance(60)
    second = make_gate(tmp_path, probes=StubProbes(), clock=clock)
    decision = second.before_next()
    assert decision.reason == "cooldown"
    remaining = datetime.fromisoformat(
        second.snapshot()["cooldown"]["next_allowed_at"]
    )
    assert (remaining - clock.now()).total_seconds() == 420.0


# --- восстановление после перегрева ------------------------------------


def test_thermal_recovery_needs_two_nominal_samples(tmp_path: Path) -> None:
    clock = Clock()
    probes = StubProbes(thermal_state="serious")
    gate = make_gate(tmp_path, probes=probes, clock=clock)

    assert gate.before_next().reason == "thermal_serious"

    probes.thermal_state = "nominal"
    clock.advance(60)
    assert gate.before_next().reason == "thermal_recovery"

    clock.advance(60)
    assert gate.before_next().reason == "cooldown"

    clock.advance(600)
    assert gate.before_next().allowed


def test_thermal_pause_survives_worker_restart(tmp_path: Path) -> None:
    """Q-30/Q-32: пауза и гистерезис переживают рестарт воркера."""

    clock = Clock()
    probes = StubProbes(thermal_state="serious")
    first = make_gate(tmp_path, probes=probes, clock=clock)
    assert first.before_next().reason == "thermal_serious"
    assert first.snapshot()["pause"]["active"] is True

    probes.thermal_state = "nominal"
    clock.advance(60)
    second = make_gate(tmp_path, probes=probes, clock=clock)
    assert second.snapshot()["pause"]["active"] is True
    assert second.before_next().reason == "thermal_recovery"

    clock.advance(60)
    assert second.before_next().reason == "cooldown"
    clock.advance(600)
    assert second.before_next().allowed


def test_power_pause_clears_when_power_returns(tmp_path: Path) -> None:
    probes = StubProbes(power=BATTERY)
    gate = make_gate(tmp_path, probes=probes)
    assert gate.before_next().reason == "power_not_ac"

    probes.power_reading = AC
    assert gate.before_next().allowed
    assert gate.snapshot()["pause"]["active"] is False


@pytest.mark.parametrize("state", ["serious", "critical"])
def test_after_job_hot_state_blocks_snapshot_immediately(
    tmp_path: Path, state: str
) -> None:
    """WP-THERMAL-03: между завершением горячего job и опросом нет «допуска»."""

    probes = StubProbes()
    gate = make_gate(tmp_path, probes=probes)
    probes.thermal_state = state

    gate.after_job(job_id="j1")

    snapshot = gate.snapshot()
    assert snapshot["admission"]["allowed"] is False
    assert snapshot["admission"]["reason"] == f"thermal_{state}"
    assert snapshot["pause"]["active"] is True
    assert gate.before_next().allowed is False


def test_after_job_nominal_keeps_admission_until_cooldown(tmp_path: Path) -> None:
    clock = Clock()
    gate = make_gate(tmp_path, probes=StubProbes(), clock=clock)

    gate.after_job(job_id="j1")

    snapshot = gate.snapshot()
    assert snapshot["admission"]["allowed"] is True
    assert snapshot["admission"]["reason"] is None

    clock.advance(480)
    assert gate.before_next().allowed


def test_should_stop_waiting_after_max_wait(tmp_path: Path) -> None:
    clock = Clock()
    gate = make_gate(
        tmp_path,
        probes=StubProbes(thermal_state="serious"),
        clock=clock,
        max_wait_seconds=120,
    )
    assert not gate.should_stop_waiting()
    gate.before_next()
    clock.advance(121)
    assert gate.should_stop_waiting()


# --- источники и парсеры -----------------------------------------------


def test_parse_thermal_values() -> None:
    assert parse_thermal('{"state": "nominal"}').state == "nominal"
    assert parse_thermal('{"state": "SERIOUS", "source": "process_info"}') == (
        ThermalReading("serious", "process_info")
    )
    assert parse_thermal("").state == "unknown"
    assert parse_thermal("").source == "none"
    assert parse_thermal("not json").state == "unknown"
    assert parse_thermal('{"state": "hot"}').state == "unknown"


def test_missing_helper_is_unknown(tmp_path: Path) -> None:
    probes = Probes(helper=tmp_path / "no-helper", runner=lambda _: "unused")
    assert probes.thermal() == ThermalReading("unknown", "missing")


def test_helper_failure_is_unknown(tmp_path: Path) -> None:
    helper = tmp_path / "helper"
    helper.write_text("#!/bin/sh\n", encoding="utf-8")
    helper.chmod(0o755)
    probes = Probes(helper=helper, runner=lambda _: None)
    assert probes.thermal() == ThermalReading("unknown", "failed")


def test_parse_power_output() -> None:
    ac = parse_power("Now drawing from 'AC Power'\n -InternalBattery-0\t98%; charged")
    assert ac == PowerReading("ac", 98.0)
    battery = parse_power("Now drawing from 'Battery Power'\n -InternalBattery-0\t42%; discharging")
    assert battery == PowerReading("battery", 42.0)
    assert parse_power("") == PowerReading("unknown", None)


def test_parse_memory_outputs() -> None:
    assert parse_pressure_level("1\n") == 1
    assert parse_pressure_level("not-a-number") is None
    vm_stat = (
        "Mach Virtual Memory Statistics: (page size of 16384 bytes)\n"
        "Pages free:                               1000.\n"
        "Pages active:                             5000.\n"
        "Pages inactive:                           2000.\n"
        "Pages speculative:                         500.\n"
    )
    assert parse_vm_stat(vm_stat) == (1000 + 2000 + 500) * 16384
    assert parse_vm_stat(None) is None


def test_parse_low_power_mode_only_when_present() -> None:
    """WP-THERMAL-03 (T-06): неизвестное значение — None, а не `False`."""

    text = (
        "System-wide power settings:\n"
        "Currently in use:\n"
        " lowpowermode         1\n"
        " powernap             0\n"
    )
    assert parse_low_power_mode(text) is True
    assert parse_low_power_mode(" lowpowermode         0\n") is False
    assert parse_low_power_mode(" lowpowermode         maybe\n") is None
    assert parse_low_power_mode("powernap 0\n") is None
    assert parse_low_power_mode(None) is None


# --- журнал и caffeinate -----------------------------------------------


def test_event_log_rotates(tmp_path: Path) -> None:
    log = EventLog(tmp_path / "events.jsonl", max_bytes=200, backups=2)
    for index in range(20):
        log.write({"event": "decision", "index": index})
    assert (tmp_path / "events.jsonl").exists()
    assert (tmp_path / "events.jsonl.1").exists()
    # Ротация не даёт файлу расти безгранично.
    assert (tmp_path / "events.jsonl").stat().st_size <= 200 * 2


def test_event_log_records_fixed_fields(tmp_path: Path) -> None:
    gate = make_gate(tmp_path, probes=StubProbes(thermal_state="serious"))
    gate.before_next()
    record = json.loads(
        (tmp_path / "thermal-events.jsonl").read_text("utf-8").splitlines()[-1]
    )
    assert set(record) == {
        "ts",
        "event",
        "profile",
        "worker",
        "thermal",
        "power",
        "memory",
        "reason",
        "job_id",
    }
    assert record["reason"] == "thermal_serious"


def test_keep_awake_uses_caffeinate_and_stops() -> None:
    calls: list[list[str]] = []
    terminated: list[bool] = []

    class Process:
        def terminate(self) -> None:
            terminated.append(True)

        def wait(self, timeout: float) -> None:
            pass

    def popen(command: list[str], **kwargs) -> Process:
        calls.append(command)
        return Process()

    awake = KeepAwake(popen=popen, pid=4242)
    awake.start()
    awake.start()  # повторный запуск не создаёт второй процесс
    awake.stop()
    awake.stop()

    assert calls == [["caffeinate", "-i", "-w", "4242"]]
    assert terminated == [True]


def test_keep_awake_disabled_does_nothing() -> None:
    calls: list[list[str]] = []
    KeepAwake(enabled=False, popen=lambda command, **_: calls.append(command)).start()
    assert calls == []


# --- телеметрия --------------------------------------------------------


def test_job_telemetry_and_sample(tmp_path: Path) -> None:
    probes = StubProbes(memory=MemoryReading("normal", 1, 8 * GIB), total=16 * GIB)
    gate = make_gate(tmp_path, probes=probes)
    telemetry = gate.job_telemetry()
    assert telemetry["profile"] == "eco"
    assert telemetry["thermal_state"] == "nominal"
    assert telemetry["peak_mem_mb"] == 8 * 1024
    assert telemetry["min_available_mb"] == 8 * 1024

    probes.memory_reading = MemoryReading("warning", 2, 4 * GIB)
    gate.sample(telemetry)
    assert telemetry["min_available_mb"] == 4 * 1024
    assert telemetry["peak_mem_mb"] == 12 * 1024
    assert telemetry["max_pressure_level"] == 2


def test_low_power_mode_reaches_telemetry_and_state(tmp_path: Path) -> None:
    """WP-THERMAL-03 (T-06): Low Power Mode виден в провенансе и снимке."""

    probes = StubProbes(low_power_mode=True)
    gate = make_gate(tmp_path, probes=probes)

    assert gate.job_telemetry()["low_power_mode"] is True

    gate.before_next()
    state = json.loads((tmp_path / "thermal-state.json").read_text("utf-8"))
    assert state["low_power_mode"] is True

    probes.low_power_reading = None
    gate.before_next()
    state = json.loads((tmp_path / "thermal-state.json").read_text("utf-8"))
    assert state["low_power_mode"] is None


def test_snapshot_has_freshness_fields(tmp_path: Path) -> None:
    clock = Clock()
    gate = make_gate(tmp_path, probes=StubProbes(), clock=clock)
    gate.before_next()
    state = gate.snapshot()
    assert state["updated_at"] == "2026-11-04T12:00:00+00:00"
    assert state["profile"] == "eco"
    assert state["thermal"] == {"state": "nominal", "source": "process_info"}
    assert state["admission"]["allowed"] is True


# --- STAGE 2: memory/swap policy (M-01/M-05/M-07/M-08) --------------------


def test_parse_swapusage_units() -> None:
    swap = parse_swapusage("total = 4096.00M  used = 2617.00M  free = 1479.00M (encrypted)")
    assert swap.source == "sysctl"
    assert swap.total_bytes == 4096 * 1024**2
    assert swap.used_bytes == 2617 * 1024**2
    assert swap.free_bytes == 1479 * 1024**2
    assert parse_swapusage("").source == "none"
    assert parse_swapusage("garbage").source == "invalid"


def test_memory_admission_preview_vs_full() -> None:
    policy = MemoryPolicy()
    monitor = MemoryMonitor(policy)
    memory = MemoryReading(
        "normal",
        1,
        7 * GIB,
        SwapReading(used_bytes=2 * GIB, free_bytes=2 * GIB, total_bytes=4 * GIB, source="sysctl"),
    )
    assert monitor.admission(memory, preview=False)[0] is False
    assert monitor.admission(memory, preview=False)[1] == "memory_low"
    assert monitor.admission(memory, preview=True) == (True, None)

    low_swap = MemoryReading(
        "normal",
        1,
        9 * GIB,
        SwapReading(used_bytes=3 * GIB, free_bytes=1 * GIB, total_bytes=4 * GIB, source="sysctl"),
    )
    assert monitor.admission(low_swap)[1] == "swap_free_low"

    # Swap-файлов ещё нет (total=0, как после перезагрузки): не блокировать.
    no_swap_files = MemoryReading(
        "normal", 1, 9 * GIB, SwapReading(used_bytes=0, free_bytes=0, total_bytes=0, source="sysctl")
    )
    assert monitor.admission(no_swap_files) == (True, None)
    assert monitor.admission(
        MemoryReading("normal", 1, 2 * GIB, SwapReading(0, 0, 0, "sysctl"))
    )[1] == "memory_low"

    unknown_swap = MemoryReading(
        "normal", 1, 9 * GIB, SwapReading(source="none")
    )
    assert monitor.admission(unknown_swap)[1] == "swap_unknown"
    assert monitor.admission(MemoryReading("unknown", None, None))[1] == "memory_unknown"


def test_memory_monitor_recorded_03r_sequence() -> None:
    """Recorded 03R: peak 16655 MB, min 1777 MB, pressure 4, swap ~9.7 GiB."""

    monitor = MemoryMonitor(MemoryPolicy())
    start = MemoryReading(
        "normal",
        1,
        8 * GIB,
        SwapReading(2 * GIB, 2 * GIB, 4 * GIB, "sysctl"),
    )
    assert monitor.observe(start).level == 0

    critical = MemoryReading(
        "critical",
        4,
        1777 * 1024**2,
        SwapReading(int(9.7 * GIB), int(0.3 * GIB), 10 * GIB, "sysctl"),
    )
    assert monitor.observe(critical).level >= 2
    assert monitor.observe(critical).level >= 2
    alert = monitor.observe(critical)
    assert alert.level == 3
    assert alert.blocked is True
    assert alert.reason is not None
    assert monitor.telemetry()["swap_growth_gib"] is not None
    assert monitor.telemetry()["memory_level_max"] == 3

    # Новые claims заблокированы; текущий prompt не «убит» — это ответственность
    # worker-цикла, а monitor только сообщает уровень.
    assert monitor.admission(critical)[0] is False
    normal = MemoryReading(
        "normal", 1, 8 * GIB, SwapReading(2 * GIB, 2 * GIB, 4 * GIB, "sysctl")
    )
    assert monitor.admission(normal)[0] is False
    assert monitor.admission(normal) == (True, None)


def test_memory_monitor_short_spike_and_sustained_critical() -> None:
    policy = MemoryPolicy(high_samples=2, critical_samples=3, recovery_samples=2)
    monitor = MemoryMonitor(policy)
    normal = MemoryReading("normal", 1, 8 * GIB)
    pressure_spike = MemoryReading("critical", 4, 1 * GIB)
    monitor.observe(normal)
    assert monitor.observe(pressure_spike).level == 1  # short spike — watch, не kill
    assert monitor.observe(normal).level == 0

    critical = MemoryReading(
        "critical",
        4,
        int(0.5 * GIB),
        SwapReading(6 * GIB, 0.5 * GIB, 8 * GIB, "sysctl"),
    )
    for _ in range(3):
        monitor.observe(critical)
    assert monitor.level == 3
    assert monitor.blocked is True


def test_memory_monitor_missing_samples_and_recovery() -> None:
    monitor = MemoryMonitor(MemoryPolicy(critical_samples=2, recovery_samples=2))
    monitor.observe(MemoryReading("normal", 1, 8 * GIB))
    for _ in range(2):
        monitor.observe(MemoryReading("unknown", None, None))
    assert monitor.level >= 2
    assert monitor.reason == "memory_unknown"
    normal = MemoryReading("normal", 1, 8 * GIB)
    assert monitor.admission(normal)[0] is False
    assert monitor.admission(normal)[0] is True


def test_job_telemetry_includes_swap_and_finalize(tmp_path: Path) -> None:
    swap = SwapReading(2 * GIB, 2 * GIB, 4 * GIB, "sysctl")
    probes = StubProbes(
        memory=MemoryReading("normal", 1, 8 * GIB, swap), total=16 * GIB
    )
    gate = make_gate(tmp_path, probes=probes)
    gate.start_job("job-1")
    telemetry = gate.job_telemetry()
    assert telemetry["swap_used_mb_start"] == 2 * 1024
    assert telemetry["swap_free_mb_start"] == 2 * 1024
    assert telemetry["memory_level_max"] == 0

    probes.memory_reading = MemoryReading(
        "critical",
        4,
        1 * GIB,
        SwapReading(6 * GIB, 0.5 * GIB, 8 * GIB, "sysctl"),
    )
    for _ in range(3):
        gate.sample(telemetry)
    assert telemetry["memory_level_max"] == 3
    assert telemetry["swap_used_mb_peak"] == 6 * 1024
    assert telemetry["swap_growth_mb"] == 4 * 1024
    gate.finalize_telemetry(telemetry)
    assert telemetry["swap_used_mb_end"] == 6 * 1024
    assert telemetry["cooldown_s"] == 1800.0


def test_after_job_memory_critical_sets_cooldown(tmp_path: Path) -> None:
    probes = StubProbes(
        memory=MemoryReading(
            "critical",
            4,
            1 * GIB,
            SwapReading(6 * GIB, 0.5 * GIB, 8 * GIB, "sysctl"),
        ),
        total=16 * GIB,
    )
    clock = Clock()
    gate = make_gate(tmp_path, probes=probes, clock=clock)
    gate.start_job("job-1")
    telemetry = gate.job_telemetry()
    for _ in range(3):
        gate.sample(telemetry)
    gate.after_job(job_id="job-1", ok=True)
    state = gate.snapshot()
    remaining = parse_iso(state["cooldown"]["next_allowed_at"])
    assert remaining is not None
    assert (remaining - clock.now()).total_seconds() >= 1800.0


# --- adaptive (WP-LTX-THROUGHPUT-01, DECISIONS §4.32) --------------------


def _cooldown_s(gate: ThermalGate, clock: Clock) -> float:
    next_allowed = datetime.fromisoformat(gate.snapshot()["cooldown"]["next_allowed_at"])
    return (next_allowed - clock.now()).total_seconds()


def test_adaptive_is_default_profile(tmp_path: Path) -> None:
    gate = ThermalGate(
        state_path=tmp_path / "thermal-state.json",
        log_path=tmp_path / "thermal-events.jsonl",
        probes=StubProbes(),
    )
    assert gate.profile.name == "adaptive"
    assert gate.profile.min_free_gib == 8.0
    assert gate.profile.require_normal_pressure


def test_adaptive_nominal_short_cooldown_without_batch_pause(tmp_path: Path) -> None:
    clock = Clock()
    gate = make_gate(tmp_path, profile="adaptive", probes=StubProbes(), clock=clock)
    for i in range(4):
        gate.after_job(job_id=f"j{i}")
        assert _cooldown_s(gate, clock) == 60.0
        clock.advance(400)
    assert gate.snapshot()["batch"]["consecutive_jobs"] == 1


def test_adaptive_fair_uses_warm_cooldown_and_batch_pause(tmp_path: Path) -> None:
    clock = Clock()
    probes = StubProbes()
    gate = make_gate(tmp_path, profile="adaptive", probes=probes, clock=clock)
    gate.after_job(job_id="j0")
    clock.advance(400)
    probes.thermal_state = "fair"
    gate.after_job(job_id="j1")
    assert _cooldown_s(gate, clock) == 480.0
    clock.advance(600)
    gate.after_job(job_id="j2")
    assert _cooldown_s(gate, clock) == 1200.0
    assert gate.snapshot()["batch"]["consecutive_jobs"] == 0


def test_adaptive_unknown_thermal_stays_conservative(tmp_path: Path) -> None:
    clock = Clock()
    gate = make_gate(
        tmp_path, profile="adaptive", probes=StubProbes(thermal_state="unknown"), clock=clock
    )
    gate.after_job(job_id="j1")
    assert _cooldown_s(gate, clock) == 900.0


def test_adaptive_keeps_memory_admission(tmp_path: Path) -> None:
    gate = make_gate(tmp_path, profile="adaptive", probes=StubProbes(memory=LOW_MEMORY))
    decision = gate.before_next()
    assert not decision.allowed
    assert decision.reason and decision.reason.startswith("memory")


def test_adaptive_serious_blocks(tmp_path: Path) -> None:
    gate = make_gate(tmp_path, profile="adaptive", probes=StubProbes(thermal_state="serious"))
    decision = gate.before_next()
    assert not decision.allowed
    assert decision.reason == "thermal_serious"


def test_after_job_memory_high_cooldown_is_configurable(tmp_path: Path) -> None:
    """Уровень high (2) после job: пауза из политики, по умолчанию 600 с."""

    def run(policy: MemoryPolicy | None) -> float:
        probes = StubProbes(
            memory=MemoryReading(
                "normal",
                1,
                10 * GIB,
                SwapReading(3.5 * GIB, 0.5 * GIB, 4 * GIB, "sysctl"),
            ),
            total=16 * GIB,
        )
        clock = Clock()
        kwargs = {"memory_policy": policy} if policy is not None else {}
        gate = make_gate(tmp_path, profile="adaptive", probes=probes, clock=clock, **kwargs)
        gate.start_job("job-1")
        telemetry = gate.job_telemetry()
        for _ in range(3):
            gate.sample(telemetry)
        assert telemetry["memory_level_max"] == 2
        gate.after_job(job_id="job-1", ok=True)
        return _cooldown_s(gate, clock)

    assert run(None) == 600.0
    assert run(MemoryPolicy(high_cooldown_s=120.0)) == 120.0
