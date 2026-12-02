"""Nominal target-hardware specification (published figures, not measurements).

M1 (#3) must replace these with measured values on the actual Olares One. Every field records
where it came from so derived budgets can be traced and invalidated when M1 lands.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

Provenance = Literal["published", "derived", "assumed"]


@dataclass(frozen=True)
class Figure:
    value: float
    unit: str
    provenance: Provenance
    source: str


@dataclass(frozen=True)
class HardwareSpec:
    name: str
    gpu_name: str
    gpu_cuda_cores: Figure
    gpu_sms: Figure
    gpu_boost_clock: Figure
    gpu_fp32_peak: Figure
    gpu_memory: Figure
    gpu_memory_bandwidth: Figure
    gpu_l2_cache: Figure
    gpu_power_max: Figure
    cpu_name: str
    cpu_cores_performance: Figure
    cpu_cores_efficiency: Figure
    cpu_max_clock: Figure
    host_memory: Figure
    host_memory_bandwidth: Figure


_OLARES = "https://docs.olares.com/one/spec.html"
_NVIDIA = "https://www.nvidia.com/en-gb/geforce/laptops/50-series/"
_NBC = "https://www.notebookcheck.net/Nvidia-GeForce-RTX-5090-Laptop-Benchmarks-and-Specs.934947.0.html"
_OLARES_GAME = "https://game.olares.com/"

OLARES_ONE_NOMINAL = HardwareSpec(
    name="Olares One (nominal)",
    gpu_name="NVIDIA GeForce RTX 5090 Laptop GPU (Blackwell GB203)",
    gpu_cuda_cores=Figure(10496, "cores", "published", _NVIDIA),
    gpu_sms=Figure(82, "SM", "derived", "10496 cores / 128 FP32 lanes per Blackwell SM"),
    gpu_boost_clock=Figure(2.16e9, "Hz", "published", f"{_NVIDIA} (upper end of 1597-2160 MHz)"),
    gpu_fp32_peak=Figure(
        2 * 10496 * 2.16e9, "FLOP/s", "derived", "2 FLOP (FMA) x cores x max boost clock"
    ),
    gpu_memory=Figure(24 * 2**30, "B", "published", f"{_OLARES}; 24 GB GDDR7"),
    gpu_memory_bandwidth=Figure(896e9, "B/s", "published", _NVIDIA),
    gpu_l2_cache=Figure(64 * 2**20, "B", "published", _NBC),
    gpu_power_max=Figure(175, "W", "published", f"{_OLARES_GAME} (max TGP)"),
    cpu_name="Intel Core Ultra 9 275HX",
    cpu_cores_performance=Figure(8, "cores", "published", _OLARES),
    cpu_cores_efficiency=Figure(16, "cores", "published", _OLARES),
    cpu_max_clock=Figure(5.4e9, "Hz", "published", _OLARES_GAME),
    host_memory=Figure(96 * 2**30, "B", "published", f"{_OLARES}; 2 x 48 GB DDR5-5600"),
    host_memory_bandwidth=Figure(
        2 * 8 * 5600e6, "B/s", "derived", "2 channels x 8 B x 5600 MT/s (theoretical peak)"
    ),
)
