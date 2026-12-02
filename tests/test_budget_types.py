"""rebuild_interval must be a true int; candidate count reflects the search radius."""

from __future__ import annotations

import math

import pytest

from bangparticle.budget import Assumptions, particle_budget
from bangparticle.hardware import OLARES_ONE_NOMINAL


@pytest.mark.parametrize("value", [8.0, 1.0, True])
def test_rebuild_interval_rejects_non_int_types(value: object) -> None:
    with pytest.raises(ValueError):
        Assumptions(skin_fraction=0.2, rebuild_interval=value)  # type: ignore[arg-type]


def test_rebuild_interval_accepts_int() -> None:
    assert Assumptions(skin_fraction=0.2, rebuild_interval=8).rebuild_interval == 8


def test_candidates_grow_with_skin_search_radius() -> None:
    plain = particle_budget(OLARES_ONE_NOMINAL).candidates_per_particle
    skinned = particle_budget(
        OLARES_ONE_NOMINAL, Assumptions(skin_fraction=0.2, rebuild_interval=8)
    ).candidates_per_particle
    assert math.isclose(skinned, plain * 1.2**3)
