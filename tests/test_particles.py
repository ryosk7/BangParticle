"""M3 (#5) acceptance tests for soft-sphere neighbour search and state update."""

from __future__ import annotations

import math
import random

import pytest

from bangparticle.particles import (
    MAX_EXTENT_IN_CUTOFFS,
    SoftSphere,
    State,
    Vec3,
    forces,
    kinetic_energy,
    momentum,
    pairs_brute,
    pairs_cell_list,
    pairs_spatial_hash,
    step,
)

CUTOFF = 1.0


def _uniform(rng: random.Random, n: int, side: float, origin: float = 0.0) -> list[Vec3]:
    return [
        (
            origin + rng.uniform(0, side),
            origin + rng.uniform(0, side),
            origin + rng.uniform(0, side),
        )
        for _ in range(n)
    ]


@pytest.mark.parametrize("seed", range(20))
def test_cell_list_equals_brute_on_random_configurations(seed: int) -> None:
    rng = random.Random(seed)
    cutoff = rng.choice([1e-3, 0.37, 1.0, 13.0])
    n = rng.randint(0, 300)
    side = cutoff * rng.choice([0.5, 3.0, 8.0])
    origin = rng.choice([0.0, -side / 2, -1e5 * cutoff])
    positions = _uniform(rng, n, side, origin)
    expected = pairs_brute(positions, cutoff)
    assert pairs_cell_list(positions, cutoff) == expected
    assert pairs_spatial_hash(positions, cutoff) == expected


def test_cell_list_equals_brute_on_cell_boundaries_and_exact_cutoff() -> None:
    # Adversarial: coordinates on and one ulp around cell edges, separations at exactly c.
    values: list[float] = []
    for k in range(-3, 4):
        x = k * CUTOFF
        values += [x, math.nextafter(x, -math.inf), math.nextafter(x, math.inf), x + 0.5]
    rng = random.Random(7)
    positions = [(rng.choice(values), rng.choice(values), rng.choice(values)) for _ in range(400)]
    positions = list(dict.fromkeys(positions))
    expected = pairs_brute(positions, CUTOFF)
    assert pairs_cell_list(positions, CUTOFF) == expected
    assert pairs_spatial_hash(positions, CUTOFF) == expected
    assert pairs_brute([(0.0, 0.0, 0.0), (1.0, 0.0, 0.0)], CUTOFF) == []
    below = math.nextafter(1.0, 0.0)
    assert pairs_cell_list([(0.0, 0.0, 0.0), (below, 0.0, 0.0)], CUTOFF) == [(0, 1)]


def test_cell_list_equals_brute_near_extent_limit() -> None:
    edge = MAX_EXTENT_IN_CUTOFFS * CUTOFF
    rng = random.Random(3)
    positions = [
        (edge - rng.uniform(0, 3), -edge + rng.uniform(0, 3), rng.uniform(-1, 1))
        for _ in range(200)
    ]
    expected = pairs_brute(positions, CUTOFF)
    assert pairs_cell_list(positions, CUTOFF) == expected
    assert pairs_spatial_hash(positions, CUTOFF) == expected


@pytest.mark.parametrize(
    "bad",
    [
        (math.nan, 0.0, 0.0),
        (math.inf, 0.0, 0.0),
        (MAX_EXTENT_IN_CUTOFFS * CUTOFF * 1.0001, 0.0, 0.0),
    ],
)
def test_out_of_domain_positions_are_rejected(bad: Vec3) -> None:
    for finder in (pairs_brute, pairs_cell_list, pairs_spatial_hash):
        with pytest.raises(ValueError):
            finder([(0.0, 0.0, 0.0), bad], CUTOFF)


@pytest.mark.parametrize("field", ["cutoff", "stiffness", "mass"])
@pytest.mark.parametrize("value", [0.0, -1.0, math.nan, math.inf])
def test_invalid_model_parameters_are_rejected(field: str, value: float) -> None:
    params = {"cutoff": 1.0, "stiffness": 1.0, "mass": 1.0, field: value}
    with pytest.raises(ValueError):
        SoftSphere(**params)


def test_invalid_state_and_dt_are_rejected() -> None:
    model = SoftSphere(1.0, 1.0, 1.0)
    with pytest.raises(ValueError):
        State(((0.0, 0.0, 0.0),), ())
    with pytest.raises(ValueError):
        State(((0.0, 0.0, 0.0),), ((math.nan, 0.0, 0.0),))
    state = State(((0.0, 0.0, 0.0),), ((0.0, 0.0, 0.0),))
    for dt in (0.0, -1e-3, math.nan, math.inf):
        with pytest.raises(ValueError):
            step(state, model, dt)
    with pytest.raises(ValueError, match="coincide"):
        forces([(1.0, 2.0, 3.0), (1.0, 2.0, 3.0)], model)


def test_step_is_bitwise_identical_between_reference_and_candidate() -> None:
    rng = random.Random(11)
    model = SoftSphere(cutoff=1.0, stiffness=50.0, mass=1.0)
    positions = _uniform(rng, 150, 4.0)
    velocities = [(rng.gauss(0, 1), rng.gauss(0, 1), rng.gauss(0, 1)) for _ in positions]
    ref = cand = State(tuple(positions), tuple(velocities))
    for _ in range(30):
        ref = step(ref, model, 1e-3, pairs_brute)
        cand = step(cand, model, 1e-3, pairs_cell_list)
    assert cand == ref


def test_pair_forces_conserve_momentum_and_energy_drift_is_bounded() -> None:
    rng = random.Random(5)
    model = SoftSphere(cutoff=1.0, stiffness=100.0, mass=1.0)
    positions = _uniform(rng, 60, 3.0)
    velocities = [(rng.gauss(0, 1), rng.gauss(0, 1), rng.gauss(0, 1)) for _ in positions]
    state = State(tuple(positions), tuple(velocities))
    p0 = momentum(state, model)
    e0 = kinetic_energy(state, model) + forces(state.positions, model)[1]
    worst = 0.0
    for _ in range(2000):
        state = step(state, model, 1e-3)
        energy = kinetic_energy(state, model) + forces(state.positions, model)[1]
        worst = max(worst, abs(energy - e0) / e0)
    p1 = momentum(state, model)
    assert all(abs(a - b) < 1e-11 for a, b in zip(p0, p1, strict=True))
    # Symplectic integrator: error stays bounded rather than accumulating (frozen budget 1%).
    assert worst < 1e-2


def _head_on(dt: float) -> tuple[float, float]:
    """Return (outgoing relative velocity, contact duration) for a head-on two-body hit."""
    model = SoftSphere(cutoff=1.0, stiffness=200.0, mass=2.0)
    v0 = 1.0
    state = State(((-1.0, 0.0, 0.0), (1.0, 0.0, 0.0)), ((v0 / 2, 0.0, 0.0), (-v0 / 2, 0.0, 0.0)))
    t = 0.0
    contact_start: float | None = None
    contact_end: float | None = None
    while contact_end is None:
        state = step(state, model, dt)
        t += dt
        touching = bool(pairs_cell_list(state.positions, model.cutoff))
        if touching and contact_start is None:
            contact_start = t
        if contact_start is not None and not touching:
            contact_end = t
        assert t < 10.0
    assert contact_start is not None
    relative = state.velocities[1][0] - state.velocities[0][0]
    return relative, contact_end - contact_start


def test_two_body_collision_matches_analytic_harmonic_solution() -> None:
    # Reduced mass m/2 on spring k: omega = sqrt(2k/m), contact lasts pi/omega, elastic exit.
    omega = math.sqrt(2 * 200.0 / 2.0)
    expected_duration = math.pi / omega
    errors: list[float] = []
    for dt in (4e-4, 2e-4, 1e-4):
        relative, duration = _head_on(dt)
        assert abs(relative - 1.0) < 2e-5
        assert abs(duration - expected_duration) <= 2 * dt
        errors.append(abs(relative - 1.0))
    # Velocity error must shrink as dt halves (convergence, not a single lucky dt).
    assert errors[0] > errors[1] > errors[2]


def test_spatial_hash_resolves_bucket_collisions_exactly() -> None:
    # Many distinct far-apart cells in few buckets: tiny n forces a 2-bucket table.
    rng = random.Random(9)
    for _ in range(50):
        positions = [
            (rng.randint(-50, 50) * 1.0, rng.randint(-50, 50) * 1.0, rng.uniform(0, 0.9))
            for _ in range(rng.randint(0, 6))
        ] + [(0.1, 0.1, 0.1), (0.6, 0.1, 0.1)]
        assert pairs_spatial_hash(positions, CUTOFF) == pairs_brute(positions, CUTOFF)


def test_step_with_spatial_hash_is_bitwise_identical_to_reference() -> None:
    rng = random.Random(13)
    model = SoftSphere(cutoff=1.0, stiffness=50.0, mass=1.0)
    positions = _uniform(rng, 120, 4.0)
    velocities = [(rng.gauss(0, 1), rng.gauss(0, 1), rng.gauss(0, 1)) for _ in positions]
    ref = cand = State(tuple(positions), tuple(velocities))
    for _ in range(20):
        ref = step(ref, model, 1e-3, pairs_brute)
        cand = step(cand, model, 1e-3, pairs_spatial_hash)
    assert cand == ref
