"""Soft-sphere particle state update with a brute-force reference and a cell-list candidate.

Domain (frozen for M3, #5):
- 3D, open (non-periodic) space, SI-like consistent units chosen by the caller.
- Equal-mass particles; pair force F = k (c - r) along the separation for r < c, else 0.
  Potential U = k (c - r)^2 / 2. c = cutoff > 0, k = stiffness > 0, m = mass > 0.
- Coordinates finite with |x| <= MAX_EXTENT_IN_CUTOFFS * c; no coincident interacting pair.
  Inputs outside the domain are rejected with ValueError (no silent fallback).

Exact-equivalence argument for ``pairs_cell_list`` == ``pairs_brute``:
both use the same predicate ``_dist2(p[i], p[j]) < c*c`` with i < j, and both return the
pairs sorted, so equal sets give bitwise-equal downstream force sums. Cells have width
w = c * (1 + CELL_MARGIN). If the floating-point predicate holds, each true component
separation is at most c * (1 + ~4u) (u = 2^-53), i.e. < (1 - 9e-7) w. With the extent bound,
the rounding error of x / w is below 2.3e-10 cells per coordinate, so the two cell indices
differ by at most 1 and the pair is among the 27 neighbouring cells searched.
This is a pen-and-paper argument checked by tests, not a machine-checked proof.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass

Vec3 = tuple[float, float, float]
Pair = tuple[int, int]
PairFinder = Callable[[Sequence[Vec3], float], list[Pair]]

CELL_MARGIN = 1e-6
MAX_EXTENT_IN_CUTOFFS = 1e6


@dataclass(frozen=True)
class SoftSphere:
    cutoff: float
    stiffness: float
    mass: float

    def __post_init__(self) -> None:
        for name in ("cutoff", "stiffness", "mass"):
            value = getattr(self, name)
            if not (math.isfinite(value) and value > 0):
                raise ValueError(f"{name} must be finite and positive, got {value!r}")


@dataclass(frozen=True)
class State:
    positions: tuple[Vec3, ...]
    velocities: tuple[Vec3, ...]

    def __post_init__(self) -> None:
        if len(self.positions) != len(self.velocities):
            raise ValueError("positions and velocities must have equal length")
        for vectors, name in ((self.positions, "position"), (self.velocities, "velocity")):
            for index, vector in enumerate(vectors):
                if len(vector) != 3 or not all(math.isfinite(x) for x in vector):
                    raise ValueError(f"{name} {index} must be 3 finite floats")


def _dist2(a: Vec3, b: Vec3) -> float:
    dx = a[0] - b[0]
    dy = a[1] - b[1]
    dz = a[2] - b[2]
    return dx * dx + dy * dy + dz * dz


def _check_domain(positions: Sequence[Vec3], cutoff: float) -> None:
    if not (math.isfinite(cutoff) and cutoff > 0):
        raise ValueError(f"cutoff must be finite and positive, got {cutoff!r}")
    limit = MAX_EXTENT_IN_CUTOFFS * cutoff
    for index, p in enumerate(positions):
        if not all(math.isfinite(x) and abs(x) <= limit for x in p):
            raise ValueError(f"position {index} outside domain |x| <= {limit!r}")


def pairs_brute(positions: Sequence[Vec3], cutoff: float) -> list[Pair]:
    """Reference: all i < j with squared distance < cutoff^2, O(N^2), sorted."""
    _check_domain(positions, cutoff)
    c2 = cutoff * cutoff
    n = len(positions)
    return [
        (i, j) for i in range(n) for j in range(i + 1, n) if _dist2(positions[i], positions[j]) < c2
    ]


def pairs_cell_list(positions: Sequence[Vec3], cutoff: float) -> list[Pair]:
    """Candidate: same pair set as ``pairs_brute`` via a uniform cell grid, ~O(N) at fixed
    density, sorted."""
    _check_domain(positions, cutoff)
    c2 = cutoff * cutoff
    width = cutoff * (1 + CELL_MARGIN)
    cells: dict[tuple[int, int, int], list[int]] = {}
    for index, p in enumerate(positions):
        key = (math.floor(p[0] / width), math.floor(p[1] / width), math.floor(p[2] / width))
        cells.setdefault(key, []).append(index)
    offsets = [(a, b, c) for a in (-1, 0, 1) for b in (-1, 0, 1) for c in (-1, 0, 1)]
    found: list[Pair] = []
    for (cx, cy, cz), members in cells.items():
        for ox, oy, oz in offsets:
            others = cells.get((cx + ox, cy + oy, cz + oz))
            if others is None:
                continue
            for i in members:
                pi = positions[i]
                for j in others:
                    if i < j and _dist2(pi, positions[j]) < c2:
                        found.append((i, j))
    found.sort()
    return found


_UINT32 = 0xFFFFFFFF
_HASH_PRIMES = (73856093, 19349663, 83492791)


def _cell_hash(cell: tuple[int, int, int], mask: int) -> int:
    """32-bit spatial hash as used by GPU kernels (Teschner et al. 2003 primes)."""
    h = (
        ((cell[0] & _UINT32) * _HASH_PRIMES[0])
        ^ ((cell[1] & _UINT32) * _HASH_PRIMES[1])
        ^ ((cell[2] & _UINT32) * _HASH_PRIMES[2])
    )
    return (h & _UINT32) & mask


def hash_table_size(n: int) -> int:
    """Power-of-two bucket count >= 2n (load factor <= 0.5); fixed so memory is bounded."""
    size = 1
    while size < 2 * max(n, 1):
        size *= 2
    return size


def pairs_spatial_hash(positions: Sequence[Vec3], cutoff: float) -> list[Pair]:
    """GPU-structured candidate: hashed cells, counting sort, flat start/end arrays.

    Uses only fixed-size flat arrays (no dynamic maps) so it maps 1:1 to a kernel sequence:
    hash -> histogram -> exclusive scan -> scatter -> per-particle 27-cell gather. Bucket
    collisions are resolved by comparing exact cell coordinates, so each pair is found once
    and the result equals ``pairs_brute`` exactly.
    """
    _check_domain(positions, cutoff)
    n = len(positions)
    c2 = cutoff * cutoff
    width = cutoff * (1 + CELL_MARGIN)
    size = hash_table_size(n)
    mask = size - 1
    cells = [
        (math.floor(p[0] / width), math.floor(p[1] / width), math.floor(p[2] / width))
        for p in positions
    ]
    keys = [_cell_hash(cell, mask) for cell in cells]
    start = [0] * (size + 1)
    for key in keys:
        start[key + 1] += 1
    for b in range(size):
        start[b + 1] += start[b]
    cursor = start[:size]
    order = [0] * n
    for index, key in enumerate(keys):
        order[cursor[key]] = index
        cursor[key] += 1
    found: list[Pair] = []
    offsets = [(a, b, c) for a in (-1, 0, 1) for b in (-1, 0, 1) for c in (-1, 0, 1)]
    for i in range(n):
        ci = cells[i]
        pi = positions[i]
        for ox, oy, oz in offsets:
            neighbour = (ci[0] + ox, ci[1] + oy, ci[2] + oz)
            bucket = _cell_hash(neighbour, mask)
            for slot in range(start[bucket], start[bucket + 1]):
                j = order[slot]
                if i < j and cells[j] == neighbour and _dist2(pi, positions[j]) < c2:
                    found.append((i, j))
    found.sort()
    return found


def forces(
    positions: Sequence[Vec3], model: SoftSphere, find_pairs: PairFinder = pairs_cell_list
) -> tuple[list[Vec3], float]:
    """Return per-particle forces and total potential energy.

    Each pair contributes exactly opposite vectors, accumulated in sorted pair order.
    """
    fx = [0.0] * len(positions)
    fy = [0.0] * len(positions)
    fz = [0.0] * len(positions)
    energy = 0.0
    for i, j in find_pairs(positions, model.cutoff):
        a, b = positions[i], positions[j]
        r = math.sqrt(_dist2(a, b))
        if r == 0.0:
            raise ValueError(f"particles {i} and {j} coincide; force direction undefined")
        overlap = model.cutoff - r
        scale = model.stiffness * overlap / r
        gx, gy, gz = (a[0] - b[0]) * scale, (a[1] - b[1]) * scale, (a[2] - b[2]) * scale
        fx[i] += gx
        fy[i] += gy
        fz[i] += gz
        fx[j] -= gx
        fy[j] -= gy
        fz[j] -= gz
        energy += 0.5 * model.stiffness * overlap * overlap
    return list(zip(fx, fy, fz, strict=True)), energy


def kinetic_energy(state: State, model: SoftSphere) -> float:
    return 0.5 * model.mass * sum(v[0] * v[0] + v[1] * v[1] + v[2] * v[2] for v in state.velocities)


def momentum(state: State, model: SoftSphere) -> Vec3:
    return (
        model.mass * math.fsum(v[0] for v in state.velocities),
        model.mass * math.fsum(v[1] for v in state.velocities),
        model.mass * math.fsum(v[2] for v in state.velocities),
    )


def step(
    state: State, model: SoftSphere, dt: float, find_pairs: PairFinder = pairs_cell_list
) -> State:
    """Advance one velocity-Verlet step (symplectic, second order for smooth forces).

    The force derivative is discontinuous at r = cutoff, so contact entry/exit is first order.
    """
    if not (math.isfinite(dt) and dt > 0):
        raise ValueError(f"dt must be finite and positive, got {dt!r}")
    inv_m = 1.0 / model.mass
    f0, _ = forces(state.positions, model, find_pairs)
    half = [
        (
            v[0] + 0.5 * dt * f[0] * inv_m,
            v[1] + 0.5 * dt * f[1] * inv_m,
            v[2] + 0.5 * dt * f[2] * inv_m,
        )
        for v, f in zip(state.velocities, f0, strict=True)
    ]
    moved = tuple(
        (p[0] + dt * h[0], p[1] + dt * h[1], p[2] + dt * h[2])
        for p, h in zip(state.positions, half, strict=True)
    )
    f1, _ = forces(moved, model, find_pairs)
    velocities = tuple(
        (
            h[0] + 0.5 * dt * f[0] * inv_m,
            h[1] + 0.5 * dt * f[1] * inv_m,
            h[2] + 0.5 * dt * f[2] * inv_m,
        )
        for h, f in zip(half, f1, strict=True)
    )
    return State(moved, velocities)
