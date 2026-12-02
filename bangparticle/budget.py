"""Spec-derived particle budget for the GPU form of ``pairs_spatial_hash`` + velocity Verlet.

Roofline-style upper bound: min(capacity, bandwidth, compute) limits on particles per frame.
It is a design input, not a performance claim; M1 (#3) measurements supersede every figure.

Memory layout modelled (float32 SoA, uint32 indices), per particle:
  resident: pos 12, vel 12, force 12, cell key 4, sort index 4, sorted pos 12, sorted vel 12,
            radix-sort scratch (keys+values double buffer) 16          -> 84 B
  hash table: start/end uint32 x hash_table_size(n) <= 4n buckets      -> <= 32 B
DRAM traffic per particle per substep (neighbour rebuild every substep):
  hash 20, radix sort 4 passes x 16 = 64, reorder 52, bucket bounds 12,
  force own read+write 24, Verlet integrate 60                        -> 232 B
  + neighbour position misses: neighbour_dram_fraction x candidates x 12 B.
Verlet-skin mode (skin_fraction s > 0, see bangparticle.verlet_list): the 148 B rebuild part
is paid once per rebuild_interval substeps; each substep instead streams the stored neighbour
list (uint32 per entry, entries = (4/3) pi rho (1 + s)^3), which also stays resident.
Omitted (small once amortised over the interval, so the bound is slightly optimistic):
writing the list at each rebuild (~entries x 4 B) and position misses on the larger
rebuild candidate set.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal

from bangparticle.hardware import HardwareSpec

RESIDENT_BYTES = 84
TABLE_BYTES_MAX = 32
STREAMED_BYTES = 232
REBUILD_BYTES = 148  # hash 20 + radix sort 64 + reorder 52 + bucket bounds 12
LIST_ENTRY_BYTES = 4
POSITION_BYTES = 12
FLOP_PER_CANDIDATE = 10  # 3 sub, 3 mul, 2 add, compare, cell check
FLOP_PER_INTERACTION = 30  # sqrt, divide, scale, 6 accumulations, energy (sqrt/div ~ 8 each)

Limit = Literal["capacity", "bandwidth", "compute"]


@dataclass(frozen=True)
class Assumptions:
    """Every non-published input; values must be replaced by M1 measurements."""

    fps: float = 24.0
    substeps_per_frame: int = 8
    sim_share_of_frame: float = 0.5  # rest of the frame for capture/rendering/encode
    sim_share_of_vram: float = 0.25  # rest for render targets, assets, models
    achieved_bandwidth_fraction: float = 0.7
    achieved_flop_fraction: float = 0.3
    neighbour_dram_fraction: float = 0.1  # cell-sorted neighbours mostly hit L1/L2
    density_per_cutoff3: float = 0.5
    skin_fraction: float = 0.0  # skin / cutoff; 0 = rebuild every substep
    rebuild_interval: int = 1  # substeps per neighbour rebuild (measured, e.g. verlet_benchmark)

    def __post_init__(self) -> None:
        if self.substeps_per_frame < 1:
            raise ValueError("substeps_per_frame must be >= 1")
        if not (math.isfinite(self.skin_fraction) and self.skin_fraction >= 0):
            raise ValueError("skin_fraction must be finite and >= 0")
        if (
            type(self.rebuild_interval) is not int  # rejects bool and integral floats
            or self.rebuild_interval < 1
        ):
            raise ValueError("rebuild_interval must be an integer >= 1")
        if self.skin_fraction == 0 and self.rebuild_interval != 1:
            raise ValueError("reusing neighbours without a skin is incorrect")
        for name in ("fps", "density_per_cutoff3"):
            value = getattr(self, name)
            if not (math.isfinite(value) and value > 0):
                raise ValueError(f"{name} must be finite and positive")
        for name in (
            "sim_share_of_frame",
            "sim_share_of_vram",
            "achieved_bandwidth_fraction",
            "achieved_flop_fraction",
            "neighbour_dram_fraction",
        ):
            value = getattr(self, name)
            if not (math.isfinite(value) and 0 < value <= 1):
                raise ValueError(f"{name} must be in (0, 1]")


@dataclass(frozen=True)
class Budget:
    candidates_per_particle: float  # pairs tested per particle at each neighbour search
    interactions_per_particle: float
    bytes_per_particle_substep: float
    flop_per_particle_substep: float
    sim_seconds_per_frame: float
    max_by_capacity: int
    max_by_bandwidth: int
    max_by_compute: int

    @property
    def max_particles(self) -> int:
        return min(self.max_by_capacity, self.max_by_bandwidth, self.max_by_compute)

    @property
    def binding_limit(self) -> Limit:
        limits: dict[Limit, int] = {
            "capacity": self.max_by_capacity,
            "bandwidth": self.max_by_bandwidth,
            "compute": self.max_by_compute,
        }
        return min(limits, key=lambda name: limits[name])


def particle_budget(spec: HardwareSpec, assumptions: Assumptions | None = None) -> Budget:
    a = assumptions or Assumptions()
    cell_volume = (1.0 + 1e-6) ** 3  # cutoff^3 units; matches CELL_MARGIN
    candidates = 27 * cell_volume * a.density_per_cutoff3
    interactions = (4.0 / 3.0) * math.pi * a.density_per_cutoff3
    resident = RESIDENT_BYTES + TABLE_BYTES_MAX
    if a.skin_fraction == 0:
        bytes_step = STREAMED_BYTES + a.neighbour_dram_fraction * candidates * POSITION_BYTES
        flop_step = FLOP_PER_CANDIDATE * candidates + FLOP_PER_INTERACTION * interactions
    else:
        grow = (1 + a.skin_fraction) ** 3
        entries = (4.0 / 3.0) * math.pi * a.density_per_cutoff3 * grow
        candidates *= grow  # cells sized c + s searched at each rebuild
        bytes_step = (
            STREAMED_BYTES
            - REBUILD_BYTES
            + REBUILD_BYTES / a.rebuild_interval
            + entries * LIST_ENTRY_BYTES
            + a.neighbour_dram_fraction * entries * POSITION_BYTES
        )
        flop_step = (
            FLOP_PER_CANDIDATE * candidates / a.rebuild_interval
            + FLOP_PER_CANDIDATE * entries
            + FLOP_PER_INTERACTION * interactions
        )
        resident += entries * LIST_ENTRY_BYTES
    sim_seconds = a.sim_share_of_frame / a.fps
    steps = a.substeps_per_frame
    capacity = spec.gpu_memory.value * a.sim_share_of_vram / resident
    bandwidth = (
        spec.gpu_memory_bandwidth.value
        * a.achieved_bandwidth_fraction
        * sim_seconds
        / (bytes_step * steps)
    )
    compute = (
        spec.gpu_fp32_peak.value * a.achieved_flop_fraction * sim_seconds / (flop_step * steps)
    )
    return Budget(
        candidates_per_particle=candidates,
        interactions_per_particle=interactions,
        bytes_per_particle_substep=bytes_step,
        flop_per_particle_substep=flop_step,
        sim_seconds_per_frame=sim_seconds,
        max_by_capacity=math.floor(capacity),
        max_by_bandwidth=math.floor(bandwidth),
        max_by_compute=math.floor(compute),
    )
