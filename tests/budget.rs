//! Spec-derived budget: published figures, arithmetic and assumption validation.

use bangparticle::budget::{
    Assumptions, Limit, REBUILD_BYTES, RESIDENT_BYTES, STREAMED_BYTES, TABLE_BYTES_MAX,
    particle_budget,
};
use bangparticle::hardware::{OLARES_ONE_NOMINAL as SPEC, Provenance};
use bangparticle::particles::hash_table_size;

fn close(a: f64, b: f64) -> bool {
    (a - b).abs() <= 1e-9 * a.abs().max(b.abs())
}

fn budget(a: Assumptions) -> bangparticle::budget::Budget {
    particle_budget(&SPEC, &a).unwrap()
}

#[test]
fn published_figures_match_cited_sources() {
    assert_eq!(SPEC.gpu_cuda_cores.value, 10496.0);
    assert_eq!(SPEC.gpu_memory.value, 24.0 * f64::from(1u32 << 30));
    assert_eq!(SPEC.gpu_memory_bandwidth.value, 896e9);
    assert_eq!(SPEC.host_memory.value, 96.0 * f64::from(1u32 << 30));
    assert_eq!(
        (
            SPEC.cpu_cores_performance.value,
            SPEC.cpu_cores_efficiency.value
        ),
        (8.0, 16.0)
    );
    for figure in SPEC.figures() {
        assert!(!figure.source.is_empty());
        assert!(matches!(
            figure.provenance,
            Provenance::Published | Provenance::Derived
        ));
    }
}

#[test]
fn derived_figures_follow_from_published_ones() {
    assert_eq!(
        SPEC.gpu_fp32_peak.value,
        2.0 * SPEC.gpu_cuda_cores.value * SPEC.gpu_boost_clock.value
    );
    assert!(close(SPEC.host_memory_bandwidth.value, 89.6e9));
    assert_eq!(SPEC.gpu_sms.value * 128.0, SPEC.gpu_cuda_cores.value);
}

#[test]
fn hash_table_fits_modelled_bytes() {
    for n in [1usize, 2, 3, 1000, 1025, 1_000_001] {
        let size = hash_table_size(n);
        assert!(size.is_power_of_two() && 2 * n <= size && size <= 4 * n);
        assert!((size * 8) as f64 <= TABLE_BYTES_MAX * n.max(1) as f64);
    }
}

#[test]
fn default_budget_by_hand() {
    let b = budget(Assumptions::default());
    let candidates = 27.0 * (1.0f64 + 1e-6).powi(3) * 0.5;
    let bytes_step = STREAMED_BYTES + 0.1 * candidates * 12.0;
    assert!(close(b.bytes_per_particle_substep, bytes_step));
    let sim = 0.5 / 24.0;
    assert_eq!(
        b.max_by_bandwidth,
        (896e9 * 0.7 * sim / (bytes_step * 8.0)).floor() as u64
    );
    assert_eq!(
        b.max_by_capacity,
        (24.0 * f64::from(1u32 << 30) * 0.25 / (RESIDENT_BYTES + TABLE_BYTES_MAX)).floor() as u64
    );
    assert_eq!(b.binding_limit(), Limit::Bandwidth);
    assert_eq!(b.max_particles(), b.max_by_bandwidth);
    assert!(1_000_000 < b.max_particles() && b.max_particles() < 100_000_000);
}

#[test]
fn budget_is_monotone_in_resources_and_load() {
    let base = budget(Assumptions::default()).max_particles();
    let mut faster = SPEC.clone();
    faster.gpu_memory_bandwidth.value = 1792e9;
    assert!(
        particle_budget(&faster, &Assumptions::default())
            .unwrap()
            .max_particles()
            > base
    );
    assert!(
        budget(Assumptions {
            substeps_per_frame: 16,
            ..Default::default()
        })
        .max_particles()
            < base
    );
    assert!(
        budget(Assumptions {
            fps: 60.0,
            ..Default::default()
        })
        .max_particles()
            < base
    );
    let dense = budget(Assumptions {
        density_per_cutoff3: 4.0,
        ..Default::default()
    });
    assert!(dense.max_by_compute < budget(Assumptions::default()).max_by_compute);
}

#[test]
fn invalid_assumptions_are_rejected() {
    let d = Assumptions::default();
    for bad in [
        Assumptions { fps: 0.0, ..d },
        Assumptions {
            fps: f64::INFINITY,
            ..d
        },
        Assumptions {
            substeps_per_frame: 0,
            ..d
        },
        Assumptions {
            sim_share_of_frame: 0.0,
            ..d
        },
        Assumptions {
            sim_share_of_vram: 1.5,
            ..d
        },
        Assumptions {
            achieved_bandwidth_fraction: f64::NAN,
            ..d
        },
        Assumptions {
            density_per_cutoff3: -1.0,
            ..d
        },
        Assumptions {
            skin_fraction: -0.1,
            ..d
        },
        Assumptions {
            skin_fraction: f64::NAN,
            ..d
        },
        Assumptions {
            rebuild_interval: 0,
            ..d
        },
        Assumptions {
            skin_fraction: 0.0,
            rebuild_interval: 4,
            ..d
        },
    ] {
        assert!(bad.validate().is_err(), "{bad:?}");
        assert!(particle_budget(&SPEC, &bad).is_err());
    }
}

#[test]
fn budget_without_skin_is_unchanged() {
    assert_eq!(
        budget(Assumptions::default()),
        budget(Assumptions {
            skin_fraction: 0.0,
            rebuild_interval: 1,
            ..Default::default()
        })
    );
}

#[test]
fn verlet_budget_by_hand() {
    let b = budget(Assumptions {
        skin_fraction: 0.2,
        rebuild_interval: 8,
        ..Default::default()
    });
    let entries = (4.0 / 3.0) * std::f64::consts::PI * 0.5 * 1.2f64.powi(3);
    let expected =
        STREAMED_BYTES - REBUILD_BYTES + REBUILD_BYTES / 8.0 + entries * 4.0 + 0.1 * entries * 12.0;
    assert!(close(b.bytes_per_particle_substep, expected));
    let base = budget(Assumptions::default());
    assert!(b.max_by_bandwidth > base.max_by_bandwidth);
    assert!(
        b.max_by_capacity < base.max_by_capacity,
        "the neighbour list costs memory"
    );
}

#[test]
fn skin_without_reuse_costs_more_than_no_skin() {
    let base = budget(Assumptions::default());
    let no_reuse = budget(Assumptions {
        skin_fraction: 0.2,
        ..Default::default()
    });
    assert!(no_reuse.bytes_per_particle_substep > base.bytes_per_particle_substep);
}

#[test]
fn candidates_grow_with_skin_search_radius() {
    let plain = budget(Assumptions::default()).candidates_per_particle;
    let skinned = budget(Assumptions {
        skin_fraction: 0.2,
        rebuild_interval: 8,
        ..Default::default()
    })
    .candidates_per_particle;
    assert!(close(skinned, plain * 1.2f64.powi(3)));
}
