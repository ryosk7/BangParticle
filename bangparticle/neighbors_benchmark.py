"""Measure brute-force vs cell-list pair search at fixed density (M3, #5).

Usage: python -m bangparticle.neighbors_benchmark [--repeats 7] [--out PATH]
Diagnostic evidence only; CPU, pure Python. Not an Olares One / GPU measurement.
"""

from __future__ import annotations

import argparse
import json
import platform
import random
import statistics
import subprocess
import sys
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from bangparticle.particles import PairFinder, Vec3, pairs_brute, pairs_cell_list

SIZES = (250, 500, 1000, 2000)
DENSITY = 0.5  # particles per cutoff^3 (~2 neighbours each); frozen workload
SEED = 20261202


def _positions(n: int, seed: int) -> list[Vec3]:
    rng = random.Random(seed)
    side = (n / DENSITY) ** (1 / 3)
    return [(rng.uniform(0, side), rng.uniform(0, side), rng.uniform(0, side)) for _ in range(n)]


def _time(finder: PairFinder, positions: Sequence[Vec3], repeats: int) -> list[float]:
    samples: list[float] = []
    for _ in range(repeats):
        start = time.perf_counter()
        finder(positions, 1.0)
        samples.append(time.perf_counter() - start)
    return samples


def _commit() -> str | None:
    try:
        out = subprocess.run(
            ["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True
        ).stdout
    except (OSError, subprocess.CalledProcessError):
        return None
    return out.strip() or None


def run(repeats: int) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    for n in SIZES:
        positions = _positions(n, SEED + n)
        if pairs_cell_list(positions, 1.0) != pairs_brute(positions, 1.0):
            raise AssertionError(f"pair sets differ at n={n}")  # never report a speedup then
        brute = _time(pairs_brute, positions, repeats)
        cell = _time(pairs_cell_list, positions, repeats)
        rows.append(
            {
                "n": n,
                "pairs": len(pairs_brute(positions, 1.0)),
                "brute_median_s": statistics.median(brute),
                "brute_min_s": min(brute),
                "brute_max_s": max(brute),
                "cell_median_s": statistics.median(cell),
                "cell_min_s": min(cell),
                "cell_max_s": max(cell),
                "speedup_median": statistics.median(brute) / statistics.median(cell),
            }
        )
    return {
        "commit": _commit(),
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "processor": platform.processor() or None,
        "seed": SEED,
        "density": DENSITY,
        "repeats": repeats,
        "rows": rows,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeats", type=int, default=7)
    parser.add_argument("--out", type=Path, default=Path(".verification/neighbors.json"))
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("--repeats must be positive")
    result = run(args.repeats)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2) + "\n")
    for row in result["rows"]:
        print(
            f"n={row['n']:5d} pairs={row['pairs']:5d} brute={row['brute_median_s']:.4f}s "
            f"cell={row['cell_median_s']:.4f}s speedup={row['speedup_median']:.1f}x"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
