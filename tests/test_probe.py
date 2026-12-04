"""Hardware probe: parsers on captured Olares One output, explicit unavailability, no guessing."""

from __future__ import annotations

import dataclasses
import json
import sys
from collections.abc import Sequence
from fractions import Fraction
from pathlib import Path

import pytest

from bangparticle import probe
from bangparticle.hardware import OLARES_ONE_NOMINAL

# Captured on Olares One, 2026-12-04 (driver 595.84), with the exact queries probe issues:
#   nvidia-smi --query-gpu=<STATIC fields> --format=csv,nounits   (likewise SAMPLE, APPS).
STATIC_OUT = (
    "name, uuid, pci.bus_id, driver_version, vbios_version, memory.total [MiB], "
    "memory.used [MiB], memory.free [MiB], power.default_limit [W], power.max_limit [W], "
    "clocks.max.sm [MHz], clocks.max.memory [MHz], compute_mode, persistence_mode\n"
    "NVIDIA GeForce RTX 5090 Laptop GPU, GPU-f455fc33-16d2-bcf5-53f6-f28db8ab4110, "
    "00000000:02:00.0, 595.84, 98.03.95.00.12, 24463, 23444, 540, 95.00, 175.00, 3090, 14001, "
    "Default, Disabled\n"
)
SAMPLE_HEADER = (
    "temperature.gpu, power.draw [W], clocks.current.sm [MHz], clocks.current.memory [MHz], "
    "utilization.gpu [%], memory.used [MiB], pstate, clocks_event_reasons.active\n"
)
SAMPLE_OUT = SAMPLE_HEADER + "42, 8.34, 180, 405, 0, 23444, P8, 0x0000000000000000\n"
APPS_HEADER = "pid, used_gpu_memory [MiB]\n"
APPS_OUT = APPS_HEADER + "36034, 308\n13973, 288\n64679, 330\n"
BANNER = (
    "+-----------------------------------------------------------------------------------------+\n"
    "| NVIDIA-SMI 595.84                 Driver Version: 595.84         CUDA Version: 13.2     |\n"
)
# Values from the same host, trimmed to the lines probe reads (+ one unrelated line it must skip).
MEMINFO = "MemTotal:       98226312 kB\nMemFree:  1 kB\nMemAvailable:   56676732 kB\n"
CPUINFO = "processor\t: 0\nmodel name\t: Intel(R) Core(TM) Ultra 9 275HX\n"
FILES = {
    "/proc/meminfo": MEMINFO,
    "/proc/cpuinfo": CPUINFO,
    "/sys/devices/system/cpu/cpu0/cpufreq/cpuinfo_max_freq": "5400000\n",
    probe.RAPL: "123456789\n",
}


def fields(columns: Sequence[probe.Column]) -> str:
    return ",".join(f for f, _, _ in columns)


def make_run(
    static: str = STATIC_OUT, sample: str = SAMPLE_OUT, apps: str = APPS_OUT
) -> probe.Runner:
    def run(command: Sequence[str]) -> str:
        if list(command) == ["nvidia-smi"]:
            return BANNER
        assert command[2] == "--format=csv,nounits"
        outputs = {
            "--query-gpu=" + fields(probe.STATIC): static,
            "--query-gpu=" + fields(probe.SAMPLE): sample,
            "--query-compute-apps=" + fields(probe.APPS): apps,
        }
        if command[1] not in outputs:
            raise AssertionError(f"unexpected command {command}")
        return outputs[command[1]]

    return run


fake_run = make_run()


def no_gpu(command: Sequence[str]) -> str:
    raise probe.ProbeError("nvidia-smi: No such file or directory")


def test_parse_static_csv_from_real_output() -> None:
    (gpu,) = probe.parse_csv(STATIC_OUT, probe.STATIC)
    assert gpu["name"] == "NVIDIA GeForce RTX 5090 Laptop GPU"
    assert gpu["driver_version"] == "595.84" and gpu["vbios_version"] == "98.03.95.00.12"
    assert gpu["memory.total"] == 24463.0 and gpu["memory.free"] == 540.0
    assert gpu["power.max_limit"] == 175.0 and gpu["clocks.max.sm"] == 3090.0
    assert gpu["persistence_mode"] == "Disabled"


def test_identity_fields_stay_verbatim() -> None:
    out = STATIC_OUT.replace("595.84", "550.120")
    (gpu,) = probe.parse_csv(out, probe.STATIC)
    assert gpu["driver_version"] == "550.120"


def test_parse_csv_checks_header_units_values_and_width() -> None:
    cols: tuple[probe.Column, ...] = (("a", "a [W]", "number"), ("b", "b", "text"))
    assert probe.parse_csv("a [W], b\n[N/A], [Not Supported]\n", cols) == [{"a": None, "b": None}]
    with pytest.raises(probe.ProbeError, match="header"):
        probe.parse_csv("a [mW], b\n1, x\n", cols)  # unit changed: refuse, do not rescale
    with pytest.raises(probe.ProbeError, match="header"):
        probe.parse_csv("", cols)
    with pytest.raises(probe.ProbeError, match="expected a number"):
        probe.parse_csv("a [W], b\nfast, x\n", cols)
    with pytest.raises(probe.ProbeError, match="expected 2 fields"):
        probe.parse_csv("a [W], b\n1\n", cols)
    assert probe.parse_csv("a [W], b\n", cols) == []


def test_cuda_version_meminfo_and_cpu_model() -> None:
    assert probe.parse_cuda_driver_version(BANNER) == "13.2"
    with pytest.raises(probe.ProbeError):
        probe.parse_cuda_driver_version("| CUDA Version: N/A |")
    for truncated in ("| CUDA Version:", "CUDA Version:   \n"):
        with pytest.raises(probe.ProbeError, match="CUDA Version not found"):
            probe.parse_cuda_driver_version(truncated)
    mem = probe.parse_meminfo(MEMINFO)
    assert mem == {"MemTotal": 98226312 * 1024, "MemAvailable": 56676732 * 1024}
    with pytest.raises(probe.ProbeError, match="missing"):
        probe.parse_meminfo("MemTotal: 1 kB\n")
    for bad in ("MemTotal: 1 MB", "MemTotal: 5", "MemTotal: x kB"):
        with pytest.raises(probe.ProbeError, match="unparseable"):
            probe.parse_meminfo(bad + "\nMemAvailable: 1 kB\n")
    assert probe.parse_cpu_model(CPUINFO) == "Intel(R) Core(TM) Ultra 9 275HX"
    with pytest.raises(probe.ProbeError):
        probe.parse_cpu_model("processor: 0\n")


def test_summarize_reports_median_range_and_refuses_partial_series() -> None:
    rows = [probe.parse_csv(SAMPLE_OUT, probe.SAMPLE)[0] for _ in range(3)]
    rows[0] = {**rows[0], "temperature.gpu": 41.0}
    rows[1] = {**rows[1], "temperature.gpu": 50.0, "power.draw": 30.0}
    rows[2] = {**rows[2], "temperature.gpu": 45.0, "power.draw": None, "pstate": None}
    s = probe.summarize(rows)
    assert s["n"] == 3
    assert s["temperature.gpu"] == {"median": 45.0, "min": 41.0, "max": 50.0}
    assert s["power.draw"] is None  # one sample missing: no statistic from a partial series
    assert s["pstate"] == {"values": ["P8"], "missing": 1}  # never the string "None"


def test_compare_to_nominal_by_hand() -> None:
    (gpu,) = probe.parse_csv(STATIC_OUT, probe.STATIC)
    c = probe.compare_to_nominal(gpu, 98226312 * 1024, OLARES_ONE_NOMINAL)
    # Exact: integer-valued operands below 2**53 and power-of-two scaling, so each ratio is
    # the correctly rounded value of the exact fraction.
    assert c["gpu_memory_total_ratio"] == float(Fraction(24463, 24576))
    assert c["gpu_memory_usable_bytes"] == 540 * 2**20
    assert c["gpu_memory_usable_ratio"] == float(Fraction(540, 24576))
    assert c["host_memory_total_ratio"] == float(Fraction(98226312, 96 * 2**20))
    assert "gpu_max_sm_clock_ratio" not in c  # max clock and boost clock are not like-for-like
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
    assert host["cpu_energy_counter"] == "readable"
    assert record["vs_nominal"]["gpu_memory_usable_bytes"] == 540 * 2**20
    json.dumps(record)  # serialisable as evidence


def test_missing_gpu_and_unreadable_files_are_recorded_not_guessed() -> None:
    record = probe.collect(1, 0.0, run=no_gpu, read=FILES.__getitem__)
    assert record["gpu"] == {
        "status": "unavailable",
        "reason": "nvidia-smi: No such file or directory",
    }
    assert record["vs_nominal"]["status"] == "unavailable"

    def missing(path: str) -> str:
        raise FileNotFoundError(path)

    record = probe.collect(1, 0.0, run=fake_run, read=missing)
    assert record["host"]["status"] == "unavailable"
    assert record["vs_nominal"]["status"] == "unavailable" and "telemetry" in record["gpu"]


def test_not_available_memory_keeps_record_and_marks_comparison_unavailable() -> None:
    static = STATIC_OUT.replace(", 24463, 23444, 540,", ", [N/A], 23444, 540,")
    record = probe.collect(1, 0.0, run=make_run(static=static), read=FILES.__getitem__)
    assert record["gpu"]["static"]["memory.total"] is None
    assert record["vs_nominal"] == {
        "status": "unavailable",
        "reason": "memory.total and memory.free must be numeric",
    }


def test_process_memory_not_available_is_null_not_zero() -> None:
    record = probe.collect(
        1, 0.0, run=make_run(apps=APPS_HEADER + "1, 10\n2, [N/A]\n"), read=FILES.__getitem__
    )
    assert record["gpu"]["compute_processes"] == {"count": 2, "used_memory_mib": None}
    record = probe.collect(
        1, 0.0, run=make_run(apps=APPS_HEADER + "1, lots\n"), read=FILES.__getitem__
    )
    assert "expected a number" in record["gpu"]["reason"]


def test_optional_host_fields_degrade_explicitly() -> None:
    files = {k: v for k, v in FILES.items() if "cpufreq" not in k and k != probe.RAPL}

    def read(path: str) -> str:
        if path not in files:
            raise FileNotFoundError(path)
        return files[path]

    host = probe.probe_host(read)
    assert host["cpu_max_hz"]["status"] == "unavailable"
    assert host["cpu_energy_counter"]["status"] == "unavailable"


def test_more_than_one_gpu_is_rejected() -> None:
    second = STATIC_OUT.splitlines()[1] + "\n"
    record = probe.collect(1, 0.0, run=make_run(static=STATIC_OUT + second), read=FILES.__getitem__)
    assert "exactly one GPU" in record["gpu"]["reason"]


def test_gpu_count_change_between_samples_is_rejected() -> None:
    second = SAMPLE_OUT.splitlines()[1] + "\n"
    record = probe.collect(2, 0.0, run=make_run(sample=SAMPLE_OUT + second), read=FILES.__getitem__)
    assert "sample 0: expected exactly one GPU, found 2" in record["gpu"]["reason"]


def test_undecodable_proc_file_is_recorded() -> None:
    def garbled(path: str) -> str:
        raise UnicodeDecodeError("utf-8", b"\xff", 0, 1, "invalid start byte")

    record = probe.collect(1, 0.0, run=fake_run, read=garbled)
    assert record["host"]["status"] == "unavailable"


def test_nominal_units_are_checked() -> None:
    (gpu,) = probe.parse_csv(STATIC_OUT, probe.STATIC)
    spec = dataclasses.replace(
        OLARES_ONE_NOMINAL,
        gpu_memory=dataclasses.replace(OLARES_ONE_NOMINAL.gpu_memory, unit="GiB"),
    )
    with pytest.raises(probe.ProbeError, match="bytes"):
        probe.compare_to_nominal(gpu, 1, spec)


@pytest.mark.parametrize("interval", ["nan", "inf", "-1"])
def test_interval_must_be_finite(interval: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "argv", ["probe", "--interval", interval])
    with pytest.raises(SystemExit):
        probe.main()


def test_run_command_raises_on_failure() -> None:
    with pytest.raises(probe.ProbeError, match="exited 3"):
        probe.run_command([sys.executable, "-c", "raise SystemExit(3)"])
    with pytest.raises(probe.ProbeError):
        probe.run_command(["/nonexistent/definitely-not-a-binary"])
    assert probe.run_command([sys.executable, "-c", "print('ok')"]) == "ok\n"


def test_undecodable_command_output_is_a_probe_error() -> None:
    script = "import sys; sys.stdout.buffer.write(bytes([0xff, 0xfe]))"
    with pytest.raises(probe.ProbeError, match="undecodable"):
        probe.run_command([sys.executable, "-c", script])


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
