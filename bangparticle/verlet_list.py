"""Verlet-skin neighbour cache: reuse one pair search across many substeps (M3, #5).

The spec-derived budget (bangparticle.budget) is bandwidth-bound, and the neighbour rebuild
(hash, sort, reorder, bounds) is ~148 of 232 streamed bytes per particle-substep. A skin s
lets one search at radius c + s serve every substep until some particle has moved s/2.

Exactness: ``NeighbourCache(...)(positions, c)`` returns exactly ``pairs_brute(positions, c)``.
Candidates are all pairs with fl(d^2) < (c + s)^2 at build time, filtered by the same
predicate fl(d^2) < c^2 the reference uses, in sorted order, so forces are bitwise equal.
Completeness: if fl(d_now^2) < c^2 then true d_now < c(1 + 4u); with the rebuild rule
2 * fl(max displacement) < s * (1 - SKIN_SAFETY), the triangle inequality gives a true build
distance < c + s - s * SKIN_SAFETY + O(u)(c + s), which is below the FP build threshold when
s >= MIN_SKIN_FRACTION * c (u = 2^-53). Pen-and-paper argument; tests check equivalence.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence

from bangparticle.particles import Pair, Vec3, check_domain, dist2, pairs_spatial_hash

SKIN_SAFETY = 1e-6
MIN_SKIN_FRACTION = 1e-6

PairBuilder = Callable[[Sequence[Vec3], float], list[Pair]]


class NeighbourCache:
    """Stateful ``PairFinder`` for one simulation. Not shared across simulations."""

    def __init__(self, cutoff: float, skin: float, build: PairBuilder = pairs_spatial_hash):
        if not (math.isfinite(cutoff) and cutoff > 0):
            raise ValueError(f"cutoff must be finite and positive, got {cutoff!r}")
        if not (math.isfinite(skin) and skin >= MIN_SKIN_FRACTION * cutoff):
            raise ValueError(f"skin must be finite and >= {MIN_SKIN_FRACTION} * cutoff")
        self.cutoff = cutoff
        self.skin = skin
        self._build = build
        self._reference: tuple[Vec3, ...] | None = None
        self._candidates: list[Pair] = []
        self.rebuilds = 0
        self.queries = 0

    def _needs_rebuild(self, positions: Sequence[Vec3]) -> bool:
        reference = self._reference
        if reference is None or len(reference) != len(positions):
            return True
        limit = (self.skin * (1 - SKIN_SAFETY) / 2) ** 2
        return any(dist2(p, r) >= limit for p, r in zip(positions, reference, strict=True))

    def __call__(self, positions: Sequence[Vec3], cutoff: float) -> list[Pair]:
        if cutoff != self.cutoff:
            raise ValueError(f"cache built for cutoff {self.cutoff!r}, asked {cutoff!r}")
        check_domain(positions, cutoff)  # every query: no stale result for invalid input
        self.queries += 1
        if self._needs_rebuild(positions):
            self._candidates = self._build(positions, cutoff + self.skin)
            self._reference = tuple(positions)
            self.rebuilds += 1
        c2 = cutoff * cutoff
        return [(i, j) for i, j in self._candidates if dist2(positions[i], positions[j]) < c2]
