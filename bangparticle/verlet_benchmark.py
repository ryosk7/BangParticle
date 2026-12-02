"""Measure rebuild-every-substep vs Verlet-skin neighbour cache on one trajectory (M3, #5).

Usage: python -m bangparticle.verlet_benchmark [--repeats 5]
Diagnostic CPU evidence only; not an Olares One / GPU measurement. Both runs must produce
bitwise-identical states, otherwise no timing is reported.
"""

from __future__ import annotations

import argparse
import random
import statistics
import time

from bangparticle.particles import (
    PairFinder,
    SoftSphere,
    State,
    pairs_brute,
    pairs_spatial_hash,
    step,
)
from bangparticle.verlet_list import NeighbourCache

SEED = 20261202
N = 800
DENSITY = 0.5
STEPS = 100
DT = 1e-3
SKINS = (0.1, 0.2, 0.4)
MIN_SPEEDUP = 2.0  # frozen acceptance threshold (#19); exit 1 if no skin reaches it
MODEL = SoftSphere(cutoff=1.0, stiffness=50.0, mass=1.0)


def initial_state() -> State:
    rng = random.Random(SEED)
    side = (N / DENSITY) ** (1 / 3)
    positions = tuple(
        (rng.uniform(0, side), rng.uniform(0, side), rng.uniform(0, side)) for _ in range(N)
    )
    velocities = tuple((rng.gauss(0, 1), rng.gauss(0, 1), rng.gauss(0, 1)) for _ in range(N))
    return State(positions, velocities)


def run(finder: PairFinder) -> tuple[State, float]:
    state = initial_state()
    start = time.perf_counter()
    for _ in range(STEPS):
        state = step(state, MODEL, DT, finder)
    return state, time.perf_counter() - start


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeats", type=int, default=5)
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("--repeats must be positive")
    reference, _ = run(pairs_brute)  # exact O(N^2) reference, not the candidate path
    if run(pairs_spatial_hash)[0] != reference:
        raise AssertionError("spatial hash trajectory differs from brute-force reference")
    base = [run(pairs_spatial_hash)[1] for _ in range(args.repeats)]
    print(f"N={N} steps={STEPS} dt={DT} seed={SEED} repeats={args.repeats}")
    print(
        f"rebuild every query: median {statistics.median(base):.3f}s "
        f"(min {min(base):.3f}, max {max(base):.3f}), queries {2 * STEPS}"
    )
    best = 0.0
    for skin in SKINS:
        times: list[float] = []
        rebuilds = 0
        for _ in range(args.repeats):
            cache = NeighbourCache(MODEL.cutoff, skin)
            state, seconds = run(cache)
            if state != reference:
                raise AssertionError(f"skin={skin}: trajectory differs from reference")
            times.append(seconds)
            rebuilds = cache.rebuilds
        median = statistics.median(times)
        best = max(best, statistics.median(base) / median)
        print(
            f"skin={skin}: median {median:.3f}s (min {min(times):.3f}, max {max(times):.3f}), "
            f"rebuilds {rebuilds}/{2 * STEPS}, speedup {statistics.median(base) / median:.2f}x"
        )
    if best < MIN_SPEEDUP:
        print(f"REJECTED: best speedup {best:.2f}x < {MIN_SPEEDUP}x")
        return 1
    print(f"ACCEPTED: best speedup {best:.2f}x >= {MIN_SPEEDUP}x")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
