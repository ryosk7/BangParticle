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
import math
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
from bangparticle.provenance import provenance

SCHEMA = 2  # 2: environment is bangparticle.provenance (no dev-tool versions)
MIB = 2**20

# (query field, exact csv header nvidia-smi prints for it, kind). The header carries the unit, so
# checking it verifies units instead of assuming them; a renamed field or unit fails explicitly.
Column = tuple[str, str, str]
STATIC: tuple[Column, ...] = (
    ("name", "name", "text"),
    ("uuid", "uuid", "text"),
    ("pci.bus_id", "pci.bus_id", "text"),
    ("driver_version", "driver_version", "text"),
    ("vbios_version", "vbios_version", "text"),
    ("memory.total", "memory.total [MiB]", "number"),
    ("memory.used", "memory.used [MiB]", "number"),
    ("memory.free", "memory.free [MiB]", "number"),
    ("power.default_limit", "power.default_limit [W]", "number"),
    ("power.max_limit", "power.max_limit [W]", "number"),
    ("clocks.max.sm", "clocks.max.sm [MHz]", "number"),
    ("clocks.max.memory", "clocks.max.memory [MHz]", "number"),
    ("compute_mode", "compute_mode", "text"),
    ("persistence_mode", "persistence_mode", "text"),
)
SAMPLE: tuple[Column, ...] = (
    ("temperature.gpu", "temperature.gpu", "number"),  # degrees C; nvidia-smi prints no unit
    ("power.draw", "power.draw [W]", "number"),
    ("clocks.sm", "clocks.current.sm [MHz]", "number"),
    ("clocks.mem", "clocks.current.memory [MHz]", "number"),
    ("utilization.gpu", "utilization.gpu [%]", "number"),
    ("memory.used", "memory.used [MiB]", "number"),
    ("pstate", "pstate", "text"),
    ("clocks_event_reasons.active", "clocks_event_reasons.active", "text"),
)
APPS: tuple[Column, ...] = (
    ("pid", "pid", "number"),
    ("used_memory", "used_gpu_memory [MiB]", "number"),
)
TOOLCHAIN = ("nvidia-smi", "nvcc", "vulkaninfo", "ffmpeg")
RAPL = "/sys/class/powercap/intel-rapl:0/energy_uj"
NOT_AVAILABLE = ("[N/A]", "N/A", "[Not Supported]", "")

Runner = Callable[[Sequence[str]], str]
Row = dict[str, str | float | None]


class ProbeError(RuntimeError):
    """A query command failed or produced output that cannot be parsed unambiguously."""


def run_command(command: Sequence[str]) -> str:
    try:
        completed = subprocess.run(
            list(command), capture_output=True, encoding="utf-8", timeout=30, check=False
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ProbeError(f"{command[0]}: {exc}") from exc
    except UnicodeDecodeError as exc:  # undecodable output fails explicitly, never "replaced"
        raise ProbeError(f"{command[0]}: undecodable output: {exc}") from exc
    if completed.returncode != 0:
        raise ProbeError(f"{command[0]} exited {completed.returncode}: {completed.stderr.strip()}")
    return completed.stdout


def _cell(raw: str, kind: str, field: str) -> str | float | None:
    text = raw.strip()
    if text in NOT_AVAILABLE:
        return None
    if kind == "text":
        return text  # identity fields (driver, VBIOS) stay verbatim: "550.120" must not lose a 0
    try:
        return float(text)
    except ValueError:
        raise ProbeError(f"{field}: expected a number, got {text!r}") from None


def parse_csv(output: str, columns: Sequence[Column]) -> list[Row]:
    """Parse `nvidia-smi --format=csv,nounits`: verify the header, then one row per line."""
    lines = [line for line in output.splitlines() if line.strip()]
    expected = [header for _, header, _ in columns]
    if not lines or [c.strip() for c in lines[0].split(",")] != expected:
        got = lines[0] if lines else ""
        raise ProbeError(f"unexpected header {got!r}; expected {', '.join(expected)!r}")
    rows: list[Row] = []
    for line in lines[1:]:
        cells = line.split(",")
        if len(cells) != len(columns):
            raise ProbeError(f"expected {len(columns)} fields, got {len(cells)}: {line!r}")
        rows.append({f: _cell(c, kind, f) for (f, _, kind), c in zip(columns, cells, strict=True)})
    return rows


def parse_cuda_driver_version(banner: str) -> str:
    """Maximum CUDA version supported by the driver, from the plain `nvidia-smi` banner."""
    marker = "CUDA Version:"
    for line in banner.splitlines():
        if marker in line:
            words = line.split(marker, 1)[1].split()  # empty when the banner ends at the marker
            if words and words[0].replace(".", "").isdigit():
                return words[0]
    raise ProbeError("CUDA Version not found in nvidia-smi banner")


def parse_meminfo(text: str) -> dict[str, int]:
    """MemTotal / MemAvailable in bytes from /proc/meminfo."""
    found: dict[str, int] = {}
    for line in text.splitlines():
        key, _, rest = line.partition(":")
        if key in ("MemTotal", "MemAvailable"):
            parts = rest.split()
            if len(parts) != 2 or parts[1] != "kB" or not parts[0].isdigit():
                raise ProbeError(f"unparseable /proc/meminfo line {line!r}")
            found[key] = int(parts[0]) * 1024
    if set(found) != {"MemTotal", "MemAvailable"}:
        raise ProbeError("MemTotal/MemAvailable missing from /proc/meminfo")
    return found


def parse_cpu_model(cpuinfo: str) -> str:
    for line in cpuinfo.splitlines():
        key, _, value = line.partition(":")
        if key.strip() == "model name":
            return value.strip()
    raise ProbeError("model name missing from /proc/cpuinfo")


def summarize(samples: Sequence[Row]) -> dict[str, Any]:
    """Median/min/max per numeric field (null if any sample lacks it); distinct text values."""
    out: dict[str, Any] = {"n": len(samples)}
    for field, _, kind in SAMPLE:
        values = [s[field] for s in samples]
        if kind == "text":
            out[field] = {
                "values": sorted({str(v) for v in values if v is not None}),
                "missing": sum(v is None for v in values),
            }
            continue
        numbers = [v for v in values if isinstance(v, float)]
        if not numbers or len(numbers) != len(values):
            out[field] = None
            continue
        out[field] = {
            "median": statistics.median(numbers),
            "min": min(numbers),
            "max": max(numbers),
        }
    return out


def compare_to_nominal(gpu: Row, host_mem_total: int, spec: HardwareSpec) -> dict[str, Any]:
    """Measured / nominal ratios for like-for-like figures; usable VRAM is memory.free."""
    total, free = gpu["memory.total"], gpu["memory.free"]
    if spec.gpu_memory.unit != "B" or spec.host_memory.unit != "B":
        raise ProbeError("nominal memory figures must be in bytes")
    if not (isinstance(total, float) and isinstance(free, float)):
        raise ProbeError("memory.total and memory.free must be numeric")
    return {
        "gpu_memory_total_ratio": total * MIB / spec.gpu_memory.value,
        "gpu_memory_usable_bytes": free * MIB,
        "gpu_memory_usable_ratio": free * MIB / spec.gpu_memory.value,
        "host_memory_total_ratio": host_mem_total / spec.host_memory.value,
        "nominal": spec.name,
    }


def _unavailable(reason: object) -> dict[str, str]:
    return {"status": "unavailable", "reason": str(reason)}


def _nvidia(run: Runner, query: str, columns: Sequence[Column]) -> list[Row]:
    fields = ",".join(f for f, _, _ in columns)
    return parse_csv(run(["nvidia-smi", f"--{query}={fields}", "--format=csv,nounits"]), columns)


def probe_gpu(run: Runner, samples: int, interval: float) -> dict[str, Any]:
    gpus = _nvidia(run, "query-gpu", STATIC)
    if len(gpus) != 1:
        raise ProbeError(f"expected exactly one GPU, found {len(gpus)}")
    series: list[Row] = []
    for i in range(samples):
        if i:
            time.sleep(interval)
        rows = _nvidia(run, "query-gpu", SAMPLE)
        if len(rows) != 1:  # a GPU appearing or vanishing mid-run must not mix devices
            raise ProbeError(f"sample {i}: expected exactly one GPU, found {len(rows)}")
        series.extend(rows)
    apps = _nvidia(run, "query-compute-apps", APPS)
    used = [a["used_memory"] for a in apps]
    return {
        "static": gpus[0],
        "cuda_driver_version": parse_cuda_driver_version(run(["nvidia-smi"])),
        "telemetry": summarize(series),
        "telemetry_interval_s": interval,
        "compute_processes": {
            "count": len(apps),
            # null, not 0, when any process reports [N/A]: no partial sum passed off as a total
            "used_memory_mib": (
                sum(u for u in used if isinstance(u, float))
                if all(isinstance(u, float) for u in used)
                else None
            ),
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
        host["os"] = platform.freedesktop_os_release()["PRETTY_NAME"]
    except (OSError, KeyError) as exc:
        host["os"] = _unavailable(exc)
    try:
        int(read(RAPL))
        host["cpu_energy_counter"] = "readable"
    except (OSError, ValueError) as exc:
        host["cpu_energy_counter"] = _unavailable(exc)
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
        "environment": provenance(),
        "toolchain": {t: shutil.which(t) or _unavailable("not on PATH") for t in TOOLCHAIN},
    }
    host: dict[str, Any] | None = None
    gpu: dict[str, Any] | None = None
    try:
        host = probe_host(read)
    except (OSError, ValueError, ProbeError) as exc:  # ValueError covers UnicodeDecodeError
        record["host"] = _unavailable(exc)
    try:
        gpu = probe_gpu(run, samples, interval)
    except ProbeError as exc:
        record["gpu"] = _unavailable(exc)
    if host is not None:
        record["host"] = host
    if gpu is not None:
        record["gpu"] = gpu
    if host is None or gpu is None:
        record["vs_nominal"] = _unavailable("host or gpu section unavailable")
    else:
        try:
            record["vs_nominal"] = compare_to_nominal(
                gpu["static"], host["memory_total_bytes"], OLARES_ONE_NOMINAL
            )
        except ProbeError as exc:
            record["vs_nominal"] = _unavailable(exc)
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
    if not (math.isfinite(args.interval) and args.interval >= 0):
        parser.error("--interval must be finite and non-negative")
    record = collect(args.samples, args.interval)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(record, indent=2) + "\n")
    print(json.dumps(record, indent=2))
    if args.require_gpu and "status" in record["gpu"]:
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
