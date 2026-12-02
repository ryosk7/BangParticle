"""Follow-up to #19 review: tight rebuild boundary, y-axis motion, Verlet budget mode."""

from __future__ import annotations

import math
import random

import pytest

from bangparticle.budget import REBUILD_BYTES, STREAMED_BYTES, Assumptions, particle_budget
from bangparticle.hardware import OLARES_ONE_NOMINAL
from bangparticle.particles import pairs_brute
from bangparticle.verlet_list import SKIN_SAFETY, NeighbourCache


def _threshold(skin: float) -> float:
    return skin * (1 - SKIN_SAFETY) / 2


@pytest.mark.parametrize("skin", [1e-6, 0.2, 1.0])
def test_rebuild_boundary_is_exact_to_a_few_ulps(skin: float) -> None:
    edge = _threshold(skin)
    below = math.nextafter(math.nextafter(edge, 0.0), 0.0)
    cache = NeighbourCache(1.0, skin)
    cache([(0.0, 0.0, 0.0), (5.0, 0.0, 0.0)], 1.0)
    cache([(below, 0.0, 0.0), (5.0, 0.0, 0.0)], 1.0)
    assert cache.rebuilds == 1  # just under the threshold: reuse
    above = math.nextafter(math.nextafter(edge, 1.0), 1.0)
    cache([(above, 0.0, 0.0), (5.0, 0.0, 0.0)], 1.0)
    assert cache.rebuilds == 2  # just over: rebuild


@pytest.mark.parametrize("axis", [0, 1, 2])
def test_motion_along_each_axis_is_tracked(axis: int) -> None:
    skin = 0.2
    cache = NeighbourCache(1.0, skin)
    start = [[0.0, 0.0, 0.0], [0.0, 0.0, 0.0]]
    start[1][axis] = 1.0 + skin
    a, b = (tuple(p) for p in start)
    assert cache([a, b], 1.0) == []  # type: ignore[list-item]
    d = skin / 2 + 1e-6
    moved = [[0.0, 0.0, 0.0], [0.0, 0.0, 0.0]]
    moved[0][axis] = d
    moved[1][axis] = 1.0 + skin - d
    positions = [(p[0], p[1], p[2]) for p in moved]
    assert cache(positions, 1.0) == pairs_brute(positions, 1.0) == [(0, 1)]


@pytest.mark.parametrize("seed", range(8))
def test_random_three_axis_jitter_matches_reference(seed: int) -> None:
    rng = random.Random(1000 + seed)
    skin = rng.choice([1e-6, 0.05, 0.3])
    cache = NeighbourCache(1.0, skin)
    positions = [(rng.uniform(0, 4), rng.uniform(0, 4), rng.uniform(0, 4)) for _ in range(60)]
    for _ in range(40):
        h = rng.choice([0.2, 0.49, 0.51, 2.0]) * skin
        positions = [
            (x + rng.uniform(-h, h), y + rng.uniform(-h, h), z + rng.uniform(-h, h))
            for x, y, z in positions
        ]
        assert cache(positions, 1.0) == pairs_brute(positions, 1.0)


def test_budget_without_skin_is_unchanged() -> None:
    assert particle_budget(OLARES_ONE_NOMINAL) == particle_budget(
        OLARES_ONE_NOMINAL, Assumptions(skin_fraction=0.0, rebuild_interval=1)
    )


def test_verlet_budget_by_hand() -> None:
    a = Assumptions(skin_fraction=0.2, rebuild_interval=8)
    b = particle_budget(OLARES_ONE_NOMINAL, a)
    entries = (4 / 3) * math.pi * 0.5 * 1.2**3
    expected = STREAMED_BYTES - REBUILD_BYTES + REBUILD_BYTES / 8 + entries * 4 + 0.1 * entries * 12
    assert math.isclose(b.bytes_per_particle_substep, expected)
    base = particle_budget(OLARES_ONE_NOMINAL)
    assert b.max_by_bandwidth > base.max_by_bandwidth
    assert b.max_by_capacity < base.max_by_capacity  # the neighbour list costs memory


def test_skin_without_reuse_costs_more_than_no_skin() -> None:
    base = particle_budget(OLARES_ONE_NOMINAL)
    no_reuse = particle_budget(OLARES_ONE_NOMINAL, Assumptions(skin_fraction=0.2))
    assert no_reuse.bytes_per_particle_substep > base.bytes_per_particle_substep


@pytest.mark.parametrize(
    "kwargs",
    [
        {"skin_fraction": -0.1},
        {"skin_fraction": math.nan},
        {"rebuild_interval": 0},
        {"skin_fraction": 0.1, "rebuild_interval": 1.5},
        {"skin_fraction": 0.1, "rebuild_interval": True},
        {"skin_fraction": 0.0, "rebuild_interval": 4},
    ],
)
def test_invalid_verlet_assumptions_are_rejected(kwargs: dict[str, float]) -> None:
    with pytest.raises(ValueError):
        Assumptions(**kwargs)  # type: ignore[arg-type]
