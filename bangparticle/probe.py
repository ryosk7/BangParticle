"""Record measured hardware and operating conditions of the execution host (M1, #3).

Usage: python -m bangparticle.probe [--samples 10] [--interval 1.0] [--require-gpu] [--out PATH]

Read-only and unprivileged: runs only query commands (nvidia-smi, /proc, /sys), no network,
no root, no GPU workload. Anything that cannot be read is recorded as unavailable with the
reason, never guessed or silently dropped. Values are measured on the host that runs it;
the JSON is diagnostic evidence, not trusted attestation.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import statistics
import subprocess
import time
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from bangparticle.hardware import OLARES_ONE_NOMINAL, HardwareSpec
from tools.verify import environment

SCHEMA = 1
MIB = 2**20

STATIC_FIELDS = (
    "name",
    "uuid",
    "pci.bus_id",
    "driver_version",
    "vbios_version",
    "memory.total",
    "memory.used",
    "memory.free",
    "power.default_limit",
    "power.max_limit",
    "clocks.max.sm",
    "clocks.max.memory",
    "compute_mode",
    "persistence_mode",
)
SAMPLE_FIELDS = (
    "temperature.gpu",
    "power.draw",
    "clocks.sm",
    "clocks.mem",
    "utilization.gpu",
    "memory.used",
    "pstate",
    "clocks_event_reasons.active",
)
NUMERIC_SAMPLE_FIELDS = SAMPLE_FIELDS[:6]
TOOLCHAIN = ("nvidia-smi", "nvcc", "vulkaninfo", "ffmpeg")

Runner = Callable[[Sequence[str]], str]


class ProbeError(RuntimeError):
    """A query command failed or produced output that cannot be parsed unambiguously."""


def run_command(command: Sequence[str]) -> str:
    try:
        completed = subprocess.run(
            list(command), capture_output=True, text=True, timeout=30, check=False
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ProbeError(f"{command[0]}: {exc}") from exc
    if completed.returncode != 0:
        raise ProbeError(f"{command[0]} exited {completed.returncode}: {completed.stderr.strip()}")
    return completed.stdout


def _value(raw: str) -> str | float | None:
    text = raw.strip()
    if text in ("[N/A]", "N/A", "[Not Supported]", ""):
        return None
    try:
        return float(text)
    except ValueError:
        return text


def parse_csv(output: str, fields: Sequence[str]) -> list[dict[str, str | float | None]]:
    """Parse `nvidia-smi --format=csv,noheader,nounits`; one dict per line (GPU or process)."""
    rows: list[dict[str, str | float | None]] = []
    for line in output.splitlines():
        if not line.strip():
            continue
        cells = line.split(",")
        if len(cells) != len(fields):
            raise ProbeError(f"expected {len(fields)} fields, got {len(cells)}: {line!r}")
        rows.append({f: _value(c) for f, c in zip(fields, cells, strict=True)})
    return rows


def parse_cuda_driver_version(banner: str) -> str:
    """Maximum CUDA version supported by the driver, from the plain `nvidia-smi` banner."""
    marker = "CUDA Version:"
    for line in banner.splitlines():
        if marker in line:
            version = line.split(marker, 1)[1].split()[0]
            if version.replace(".", "").isdigit():
                return version
    raise ProbeError("CUDA Version not found in nvidia-smi banner")


def parse_meminfo(text: str) -> dict[str, int]:
    """MemTotal / MemAvailable in bytes from /proc/meminfo."""
    found: dict[str, int] = {}
    for line in text.splitlines():
        key, _, rest = line.partition(":")
        if key in ("MemTotal", "MemAvailable"):
            number, unit = rest.split()
            if unit != "kB":
                raise ProbeError(f"unexpected unit {unit!r} for {key}")
            found[key] = int(number) * 1024
    if set(found) != {"MemTotal", "MemAvailable"}:
        raise ProbeError("MemTotal/MemAvailable missing from /proc/meminfo")
    return found


def parse_cpu_model(cpuinfo: str) -> str:
    for line in cpuinfo.splitlines():
        key, _, value = line.partition(":")
        if key.strip() == "model name":
            return value.strip()
    raise ProbeError("model name missing from /proc/cpuinfo")


def summarize(samples: Sequence[dict[str, str | float | None]]) -> dict[str, Any]:
    """Median/min/max per numeric field; null when any sample lacks the value."""
    out: dict[str, Any] = {"n": len(samples)}
    for field in NUMERIC_SAMPLE_FIELDS:
        values = [s[field] for s in samples]
        numbers = [v for v in values if isinstance(v, float)]
        if not numbers or len(numbers) != len(values):
            out[field] = None
            continue
        out[field] = {
            "median": statistics.median(numbers),
            "min": min(numbers),
            "max": max(numbers),
        }
    for field in ("pstate", "clocks_event_reasons.active"):
        out[field] = sorted({str(s[field]) for s in samples})
    return out


def compare_to_nominal(
    gpu: dict[str, str | float | None], host_mem_total: int, spec: HardwareSpec
) -> dict[str, Any]:
    """Measured / nominal ratios for figures both sides define; usable VRAM is memory.free."""
    total, free, max_sm = gpu["memory.total"], gpu["memory.free"], gpu["clocks.max.sm"]
    if not (isinstance(total, float) and isinstance(free, float) and isinstance(max_sm, float)):
        raise ProbeError("memory.total, memory.free and clocks.max.sm must be numeric")
    return {
        "gpu_memory_total_ratio": total * MIB / spec.gpu_memory.value,
        "gpu_memory_usable_bytes": free * MIB,
        "gpu_memory_usable_ratio": free * MIB / spec.gpu_memory.value,
        "gpu_max_sm_clock_ratio": max_sm * 1e6 / spec.gpu_boost_clock.value,
        "host_memory_total_ratio": host_mem_total / spec.host_memory.value,
        "nominal": spec.name,
    }


def _unavailable(reason: object) -> dict[str, str]:
    return {"status": "unavailable", "reason": str(reason)}


def _nvidia(run: Runner, query: str, fields: Sequence[str]) -> list[dict[str, str | float | None]]:
    return parse_csv(
        run(["nvidia-smi", f"--{query}={','.join(fields)}", "--format=csv,noheader,nounits"]),
        fields,
    )


def probe_gpu(run: Runner, samples: int, interval: float) -> dict[str, Any]:
    gpus = _nvidia(run, "query-gpu", STATIC_FIELDS)
    if len(gpus) != 1:
        raise ProbeError(f"expected exactly one GPU, found {len(gpus)}")
    series: list[dict[str, str | float | None]] = []
    for i in range(samples):
        if i:
            time.sleep(interval)
        series.extend(_nvidia(run, "query-gpu", SAMPLE_FIELDS))
    apps = _nvidia(run, "query-compute-apps", ("pid", "used_memory"))
    return {
        "static": gpus[0],
        "cuda_driver_version": parse_cuda_driver_version(run(["nvidia-smi"])),
        "telemetry": summarize(series),
        "telemetry_interval_s": interval,
        "compute_processes": {
            "count": len(apps),
            "used_memory_mib": sum(float(a["used_memory"] or 0) for a in apps),
        },
    }


def probe_host(read: Callable[[str], str]) -> dict[str, Any]:
    mem = parse_meminfo(read("/proc/meminfo"))
    host: dict[str, Any] = {
        "cpu_model": parse_cpu_model(read("/proc/cpuinfo")),
        "logical_cpus": os.cpu_count(),
        "memory_total_bytes": mem["MemTotal"],
        "memory_available_bytes": mem["MemAvailable"],
        "kernel": platform.release(),
    }
    try:
        host["cpu_max_hz"] = (
            int(read("/sys/devices/system/cpu/cpu0/cpufreq/cpuinfo_max_freq")) * 1e3
        )
    except (OSError, ValueError) as exc:
        host["cpu_max_hz"] = _unavailable(exc)
    try:
        host["os"] = platform.freedesktop_os_release().get("PRETTY_NAME")
    except OSError as exc:
        host["os"] = _unavailable(exc)
    rapl = Path("/sys/class/powercap/intel-rapl:0/energy_uj")
    host["cpu_energy_counter"] = (
        "readable" if os.access(rapl, os.R_OK) else _unavailable(f"{rapl} not readable")
    )
    return host


def read_file(path: str) -> str:
    return Path(path).read_text()


def collect(
    samples: int,
    interval: float,
    run: Runner = run_command,
    read: Callable[[str], str] = read_file,
) -> dict[str, Any]:
    record: dict[str, Any] = {
        "schema": SCHEMA,
        "measured_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "hostname": platform.node(),
        "environment": environment(),
        "toolchain": {t: shutil.which(t) or _unavailable("not on PATH") for t in TOOLCHAIN},
    }
    host: dict[str, Any] | None = None
    gpu: dict[str, Any] | None = None
    try:
        host = probe_host(read)
    except (OSError, ProbeError) as exc:
        record["host"] = _unavailable(exc)
    try:
        gpu = probe_gpu(run, samples, interval)
    except ProbeError as exc:
        record["gpu"] = _unavailable(exc)
    if host is not None:
        record["host"] = host
    if gpu is not None:
        record["gpu"] = gpu
    if host is not None and gpu is not None:
        record["vs_nominal"] = compare_to_nominal(
            gpu["static"], host["memory_total_bytes"], OLARES_ONE_NOMINAL
        )
    return record


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--samples", type=int, default=10)
    parser.add_argument("--interval", type=float, default=1.0)
    parser.add_argument("--require-gpu", action="store_true", help="exit 2 if no GPU is probed")
    parser.add_argument("--out", type=Path, default=Path(".verification/probe.json"))
    args = parser.parse_args()
    if args.samples < 1:
        parser.error("--samples must be positive")
    if args.interval < 0:
        parser.error("--interval must be non-negative")
    record = collect(args.samples, args.interval)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(record, indent=2) + "\n")
    print(json.dumps(record, indent=2))
    if args.require_gpu and "status" in record["gpu"]:
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
