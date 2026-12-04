"""Hardware probe: parsers on captured Olares One output, explicit unavailability, no guessing."""

from __future__ import annotations

import json
import math
import sys
from collections.abc import Sequence
from pathlib import Path

import pytest

from bangparticle import probe
from bangparticle.hardware import OLARES_ONE_NOMINAL

# Captured on Olares One, 2026-12-04 (driver 595.84), via the exact queries probe issues.
STATIC = (
    "NVIDIA GeForce RTX 5090 Laptop GPU, GPU-f455fc33-16d2-bcf5-53f6-f28db8ab4110, "
    "00000000:02:00.0, 595.84, 98.03.95.00.12, 24463, 23444, 540, 95.00, 175.00, 3090, 14001, "
    "Default, Disabled\n"
)
SAMPLE = "41, 8.22, 180, 405, 0, 23444, P8, 0x0000000000000000\n"
APPS = "36034, 308\n13973, 288\n64679, 330\n"
BANNER = (
    "+-----------------------------------------------------------------------------------------+\n"
    "| NVIDIA-SMI 595.84                 Driver Version: 595.84         CUDA Version: 13.2     |\n"
)
MEMINFO = "MemTotal:       98226312 kB\nMemFree:  1 kB\nMemAvailable:   56676732 kB\n"
CPUINFO = "processor\t: 0\nmodel name\t: Intel(R) Core(TM) Ultra 9 275HX\n"
FILES = {
    "/proc/meminfo": MEMINFO,
    "/proc/cpuinfo": CPUINFO,
    "/sys/devices/system/cpu/cpu0/cpufreq/cpuinfo_max_freq": "5400000\n",
}


def fake_run(command: Sequence[str]) -> str:
    if list(command) == ["nvidia-smi"]:
        return BANNER
    query = command[1]
    if query.startswith("--query-compute-apps="):
        return APPS
    if query == "--query-gpu=" + ",".join(probe.STATIC_FIELDS):
        return STATIC
    if query == "--query-gpu=" + ",".join(probe.SAMPLE_FIELDS):
        return SAMPLE
    raise AssertionError(f"unexpected command {command}")


def no_gpu(command: Sequence[str]) -> str:
    raise probe.ProbeError("nvidia-smi: No such file or directory")


def test_parse_static_csv_from_real_output() -> None:
    (gpu,) = probe.parse_csv(STATIC, probe.STATIC_FIELDS)
    assert gpu["name"] == "NVIDIA GeForce RTX 5090 Laptop GPU"
    assert gpu["driver_version"] == 595.84  # numeric-looking text becomes float; kept exact
    assert gpu["memory.total"] == 24463.0 and gpu["memory.free"] == 540.0
    assert gpu["power.max_limit"] == 175.0 and gpu["clocks.max.sm"] == 3090.0
    assert gpu["persistence_mode"] == "Disabled"


def test_parse_csv_maps_not_available_to_none_and_rejects_bad_width() -> None:
    (row,) = probe.parse_csv("[N/A], 3, [Not Supported]\n", ("a", "b", "c"))
    assert row == {"a": None, "b": 3.0, "c": None}
    with pytest.raises(probe.ProbeError, match="expected 3 fields"):
        probe.parse_csv("1, 2\n", ("a", "b", "c"))
    assert probe.parse_csv("\n", ("a",)) == []


def test_cuda_version_meminfo_and_cpu_model() -> None:
    assert probe.parse_cuda_driver_version(BANNER) == "13.2"
    with pytest.raises(probe.ProbeError):
        probe.parse_cuda_driver_version("| CUDA Version: N/A |")
    mem = probe.parse_meminfo(MEMINFO)
    assert mem == {"MemTotal": 98226312 * 1024, "MemAvailable": 56676732 * 1024}
    with pytest.raises(probe.ProbeError, match="missing"):
        probe.parse_meminfo("MemTotal: 1 kB\n")
    with pytest.raises(probe.ProbeError, match="unit"):
        probe.parse_meminfo("MemTotal: 1 MB\nMemAvailable: 1 kB\n")
    assert probe.parse_cpu_model(CPUINFO) == "Intel(R) Core(TM) Ultra 9 275HX"
    with pytest.raises(probe.ProbeError):
        probe.parse_cpu_model("processor: 0\n")


def test_summarize_reports_median_range_and_refuses_partial_series() -> None:
    rows = [probe.parse_csv(SAMPLE, probe.SAMPLE_FIELDS)[0] for _ in range(3)]
    rows[1] = {**rows[1], "temperature.gpu": 50.0, "power.draw": 30.0}
    rows[2] = {**rows[2], "temperature.gpu": 45.0, "power.draw": None, "pstate": "P0"}
    s = probe.summarize(rows)
    assert s["n"] == 3
    assert s["temperature.gpu"] == {"median": 45.0, "min": 41.0, "max": 50.0}
    assert s["power.draw"] is None  # one sample missing: no statistic from a partial series
    assert s["pstate"] == ["P0", "P8"]


def test_compare_to_nominal_by_hand() -> None:
    (gpu,) = probe.parse_csv(STATIC, probe.STATIC_FIELDS)
    c = probe.compare_to_nominal(gpu, 98226312 * 1024, OLARES_ONE_NOMINAL)
    assert math.isclose(c["gpu_memory_total_ratio"], 24463 / 24576)
    assert c["gpu_memory_usable_bytes"] == 540 * 2**20
    assert math.isclose(c["gpu_memory_usable_ratio"], 540 / 24576)
    assert math.isclose(c["gpu_max_sm_clock_ratio"], 3090 / 2160)
    assert math.isclose(c["host_memory_total_ratio"], 98226312 / (96 * 2**20))
    with pytest.raises(probe.ProbeError):
        probe.compare_to_nominal({**gpu, "memory.free": None}, 1, OLARES_ONE_NOMINAL)


def test_collect_full_record_with_fakes() -> None:
    record = probe.collect(3, 0.0, run=fake_run, read=FILES.__getitem__)
    assert record["schema"] == probe.SCHEMA
    gpu = record["gpu"]
    assert gpu["cuda_driver_version"] == "13.2"
    assert gpu["telemetry"]["n"] == 3
    assert gpu["telemetry"]["memory.used"] == {"median": 23444.0, "min": 23444.0, "max": 23444.0}
    assert gpu["compute_processes"] == {"count": 3, "used_memory_mib": 926.0}
    host = record["host"]
    assert host["cpu_model"] == "Intel(R) Core(TM) Ultra 9 275HX"
    assert host["memory_total_bytes"] == 98226312 * 1024
    assert host["cpu_max_hz"] == 5.4e9
    assert record["vs_nominal"]["gpu_memory_usable_bytes"] == 540 * 2**20
    json.dumps(record)  # serialisable as evidence


def test_missing_gpu_and_unreadable_files_are_recorded_not_guessed() -> None:
    record = probe.collect(1, 0.0, run=no_gpu, read=FILES.__getitem__)
    assert record["gpu"] == {
        "status": "unavailable",
        "reason": "nvidia-smi: No such file or directory",
    }
    assert "vs_nominal" not in record

    def missing(path: str) -> str:
        raise FileNotFoundError(path)

    record = probe.collect(1, 0.0, run=fake_run, read=missing)
    assert record["host"]["status"] == "unavailable"
    assert "vs_nominal" not in record and "telemetry" in record["gpu"]


def test_optional_host_fields_degrade_explicitly() -> None:
    files = {k: v for k, v in FILES.items() if "cpufreq" not in k}

    def read(path: str) -> str:
        if path not in files:
            raise FileNotFoundError(path)
        return files[path]

    host = probe.probe_host(read)
    assert host["cpu_max_hz"]["status"] == "unavailable"


def test_more_than_one_gpu_is_rejected() -> None:
    def two_gpus(command: Sequence[str]) -> str:
        return STATIC * 2 if "--query-gpu=name" in command[1] else fake_run(command)

    record = probe.collect(1, 0.0, run=two_gpus, read=FILES.__getitem__)
    assert "exactly one GPU" in record["gpu"]["reason"]


def test_run_command_raises_on_failure() -> None:
    with pytest.raises(probe.ProbeError, match="exited 3"):
        probe.run_command([sys.executable, "-c", "raise SystemExit(3)"])
    with pytest.raises(probe.ProbeError):
        probe.run_command(["/nonexistent/definitely-not-a-binary"])
    assert probe.run_command([sys.executable, "-c", "print('ok')"]) == "ok\n"


def test_main_require_gpu_exit_code(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    out = tmp_path / "probe.json"
    real = probe.collect

    def offline(samples: int, interval: float) -> dict[str, object]:
        return real(samples, interval, run=no_gpu, read=FILES.__getitem__)

    monkeypatch.setattr(probe, "collect", offline)
    monkeypatch.setattr(sys, "argv", ["probe", "--samples", "1", "--out", str(out)])
    assert probe.main() == 0
    monkeypatch.setattr(sys, "argv", ["probe", "--require-gpu", "--out", str(out)])
    assert probe.main() == 2
    assert json.loads(out.read_text())["gpu"]["status"] == "unavailable"
