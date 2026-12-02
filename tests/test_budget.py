"""Spec-derived budget: published figures, arithmetic and assumption validation."""

from __future__ import annotations

import dataclasses
import math

import pytest

from bangparticle.budget import (
    RESIDENT_BYTES,
    STREAMED_BYTES,
    TABLE_BYTES_MAX,
    Assumptions,
    particle_budget,
)
from bangparticle.hardware import OLARES_ONE_NOMINAL, Figure, HardwareSpec
from bangparticle.particles import hash_table_size

SPEC = OLARES_ONE_NOMINAL


def test_published_figures_match_cited_sources() -> None:
    assert SPEC.gpu_cuda_cores.value == 10496
    assert SPEC.gpu_memory.value == 24 * 2**30
    assert SPEC.gpu_memory_bandwidth.value == 896e9
    assert SPEC.host_memory.value == 96 * 2**30
    assert (SPEC.cpu_cores_performance.value, SPEC.cpu_cores_efficiency.value) == (8, 16)
    figures = [f for f in vars(SPEC).values() if isinstance(f, Figure)]
    assert figures and all(f.source for f in figures)
    assert all(f.provenance in ("published", "derived") for f in figures)


def test_derived_figures_follow_from_published_ones() -> None:
    assert SPEC.gpu_fp32_peak.value == 2 * SPEC.gpu_cuda_cores.value * SPEC.gpu_boost_clock.value
    assert math.isclose(SPEC.host_memory_bandwidth.value, 89.6e9)
    assert SPEC.gpu_sms.value * 128 == SPEC.gpu_cuda_cores.value


def test_hash_table_fits_modelled_bytes() -> None:
    for n in (1, 2, 3, 1000, 1025, 10**6 + 1):
        size = hash_table_size(n)
        assert size & (size - 1) == 0 and 2 * n <= size <= 4 * n
        assert size * 8 <= TABLE_BYTES_MAX * max(n, 1)


def test_default_budget_by_hand() -> None:
    b = particle_budget(SPEC)
    candidates = 27 * (1 + 1e-6) ** 3 * 0.5
    bytes_step = STREAMED_BYTES + 0.1 * candidates * 12
    assert math.isclose(b.bytes_per_particle_substep, bytes_step)
    sim = 0.5 / 24
    assert b.max_by_bandwidth == math.floor(896e9 * 0.7 * sim / (bytes_step * 8))
    assert b.max_by_capacity == math.floor(24 * 2**30 * 0.25 / (RESIDENT_BYTES + TABLE_BYTES_MAX))
    assert b.binding_limit == "bandwidth"
    assert b.max_particles == b.max_by_bandwidth
    assert 1e6 < b.max_particles < 1e8  # sanity: millions, not billions


def test_budget_is_monotone_in_resources_and_load() -> None:
    base = particle_budget(SPEC).max_particles
    faster = dataclasses.replace(
        SPEC, gpu_memory_bandwidth=dataclasses.replace(SPEC.gpu_memory_bandwidth, value=1792e9)
    )
    assert particle_budget(faster).max_particles > base
    assert particle_budget(SPEC, Assumptions(substeps_per_frame=16)).max_particles < base
    assert particle_budget(SPEC, Assumptions(fps=60)).max_particles < base
    dense = particle_budget(SPEC, Assumptions(density_per_cutoff3=4.0))
    assert dense.max_by_compute < particle_budget(SPEC).max_by_compute


@pytest.mark.parametrize(
    "kwargs",
    [
        {"fps": 0.0},
        {"fps": math.inf},
        {"substeps_per_frame": 0},
        {"sim_share_of_frame": 0.0},
        {"sim_share_of_vram": 1.5},
        {"achieved_bandwidth_fraction": math.nan},
        {"density_per_cutoff3": -1.0},
    ],
)
def test_invalid_assumptions_are_rejected(kwargs: dict[str, float]) -> None:
    with pytest.raises(ValueError):
        Assumptions(**kwargs)  # type: ignore[arg-type]


def test_spec_type_is_frozen() -> None:
    with pytest.raises(dataclasses.FrozenInstanceError):
        SPEC.gpu_name = "x"  # type: ignore[misc]
    assert isinstance(SPEC, HardwareSpec)
