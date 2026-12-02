"""M3 (#5): Verlet-skin cache must be exactly equivalent to the reference pair search."""

from __future__ import annotations

import math
import random

import pytest

from bangparticle.particles import (
    SoftSphere,
    State,
    Vec3,
    pairs_brute,
    pairs_cell_list,
    step,
)
from bangparticle.verlet_list import NeighbourCache

MODEL = SoftSphere(cutoff=1.0, stiffness=80.0, mass=1.0)


def _state(seed: int, n: int, side: float, speed: float) -> State:
    rng = random.Random(seed)
    positions = tuple(
        (rng.uniform(0, side), rng.uniform(0, side), rng.uniform(0, side)) for _ in range(n)
    )
    velocities = tuple(
        (rng.gauss(0, speed), rng.gauss(0, speed), rng.gauss(0, speed)) for _ in range(n)
    )
    return State(positions, velocities)


@pytest.mark.parametrize("skin", [1e-6, 0.05, 0.3, 2.0])
@pytest.mark.parametrize("seed", range(4))
def test_trajectory_is_bitwise_identical_to_reference(skin: float, seed: int) -> None:
    ref = cand = _state(seed, 90, 3.5, 2.0)
    cache = NeighbourCache(MODEL.cutoff, skin)
    for _ in range(60):
        ref = step(ref, MODEL, 2e-3, pairs_brute)
        cand = step(cand, MODEL, 2e-3, cache)
    assert cand == ref
    assert cache.rebuilds >= 1 and cache.queries == 120


def test_cache_reuses_search_when_motion_is_small() -> None:
    state = _state(1, 60, 3.0, 0.1)
    cache = NeighbourCache(MODEL.cutoff, 0.4)
    for _ in range(50):
        state = step(state, MODEL, 1e-3, cache)
    assert cache.rebuilds < cache.queries / 5


def test_adversarial_motion_just_past_half_skin_forces_rebuild() -> None:
    skin = 0.2
    cache = NeighbourCache(1.0, skin, pairs_cell_list)
    a: Vec3 = (0.0, 0.0, 0.0)
    far: Vec3 = (1.0 + skin, 0.0, 0.0)  # outside c + s at build: not a candidate
    assert cache([a, far], 1.0) == []
    # Both move towards each other by just under s/2: still not within c, no rebuild needed.
    d = skin / 2 * (1 - 1e-3)
    assert cache([(d, 0.0, 0.0), (1.0 + skin - d, 0.0, 0.0)], 1.0) == []
    assert cache.rebuilds == 1
    # Each moves s/2 + ulp-scale extra: now within c, must be found (rebuild triggered).
    d = math.nextafter(skin / 2 + 1e-9, math.inf)
    moved = [(d, 0.0, 0.0), (1.0 + skin - d, 0.0, 0.0)]
    assert cache(moved, 1.0) == pairs_brute(moved, 1.0) == [(0, 1)]
    assert cache.rebuilds == 2


@pytest.mark.parametrize("seed", range(10))
def test_random_jitter_sequences_match_reference(seed: int) -> None:
    rng = random.Random(seed)
    skin = rng.choice([1e-6, 0.01, 0.25, 1.0])
    cache = NeighbourCache(1.0, skin)
    positions = [(rng.uniform(0, 4), rng.uniform(0, 4), rng.uniform(0, 4)) for _ in range(70)]
    for _ in range(40):
        step_size = rng.choice([skin * 0.1, skin * 0.49, skin * 0.51, skin * 3])
        positions = [
            (x + rng.uniform(-step_size, step_size), y, z + rng.uniform(-step_size, step_size))
            for x, y, z in positions
        ]
        assert cache(positions, 1.0) == pairs_brute(positions, 1.0)


def test_particle_count_change_rebuilds() -> None:
    cache = NeighbourCache(1.0, 0.5)
    assert cache([(0.0, 0.0, 0.0), (0.5, 0.0, 0.0)], 1.0) == [(0, 1)]
    three = [(0.0, 0.0, 0.0), (0.5, 0.0, 0.0), (0.0, 0.5, 0.0)]
    assert cache(three, 1.0) == pairs_brute(three, 1.0)
    assert cache.rebuilds == 2


@pytest.mark.parametrize(
    ("cutoff", "skin"),
    [(0.0, 0.1), (math.nan, 0.1), (1.0, 0.0), (1.0, 1e-7), (1.0, math.inf), (1.0, -0.1)],
)
def test_invalid_parameters_are_rejected(cutoff: float, skin: float) -> None:
    with pytest.raises(ValueError):
        NeighbourCache(cutoff, skin)


def test_invalid_queries_are_rejected_even_without_rebuild() -> None:
    cache = NeighbourCache(1.0, 0.5)
    cache([(0.0, 0.0, 0.0), (3.0, 0.0, 0.0)], 1.0)
    with pytest.raises(ValueError):
        cache([(0.0, 0.0, 0.0), (3.0, 0.0, 0.0)], 0.9)
    with pytest.raises(ValueError):
        cache([(math.nan, 0.0, 0.0), (3.0, 0.0, 0.0)], 1.0)
