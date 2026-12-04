//! M3 (#5): the Verlet-skin cache must be exactly equivalent to the reference pair search.

use bangparticle::particles::{SoftSphere, State, Vec3, pairs_brute, pairs_cell_list, step};
use bangparticle::rng::Rng;
use bangparticle::verlet_list::{NeighbourCache, SKIN_SAFETY};

fn model() -> SoftSphere {
    SoftSphere::new(1.0, 80.0, 1.0).unwrap()
}

fn random_state(seed: u64, n: usize, side: f64, speed: f64) -> State {
    let mut rng = Rng::new(seed);
    let positions: Vec<Vec3> = (0..n)
        .map(|_| std::array::from_fn(|_| rng.uniform(0.0, side)))
        .collect();
    let velocities: Vec<Vec3> = (0..n)
        .map(|_| std::array::from_fn(|_| rng.gauss(0.0, speed)))
        .collect();
    State::new(positions, velocities).unwrap()
}

#[test]
fn trajectory_is_bitwise_identical_to_reference() {
    let model = model();
    for skin in [1e-6, 0.05, 0.3, 2.0] {
        for seed in 0..4 {
            let mut reference = random_state(seed, 90, 3.5, 2.0);
            let mut candidate = reference.clone();
            let mut cache = NeighbourCache::new(1.0, skin).unwrap();
            for _ in 0..60 {
                reference = step(&reference, &model, 2e-3, &mut pairs_brute).unwrap();
                candidate = step(&candidate, &model, 2e-3, &mut |p: &[Vec3], c| {
                    cache.query(p, c)
                })
                .unwrap();
            }
            assert_eq!(candidate, reference, "skin={skin} seed={seed}");
            assert!(cache.rebuilds() >= 1);
            assert_eq!(cache.queries(), 120);
        }
    }
}

#[test]
fn cache_reuses_search_when_motion_is_small() {
    let model = model();
    let mut state = random_state(1, 60, 3.0, 0.1);
    let mut cache = NeighbourCache::new(1.0, 0.4).unwrap();
    for _ in 0..50 {
        state = step(&state, &model, 1e-3, &mut |p: &[Vec3], c| cache.query(p, c)).unwrap();
    }
    assert!(cache.rebuilds() * 5 < cache.queries());
}

#[test]
fn adversarial_motion_just_past_half_skin_forces_rebuild() {
    let skin = 0.2;
    let mut cache = NeighbourCache::with_builder(1.0, skin, pairs_cell_list).unwrap();
    // Outside c + s at build: not a candidate.
    assert!(
        cache
            .query(&[[0.0; 3], [1.0 + skin, 0.0, 0.0]], 1.0)
            .unwrap()
            .is_empty()
    );
    // Both move towards each other by just under s/2: still not within c, no rebuild needed.
    let d = skin / 2.0 * (1.0 - 1e-3);
    assert!(
        cache
            .query(&[[d, 0.0, 0.0], [1.0 + skin - d, 0.0, 0.0]], 1.0)
            .unwrap()
            .is_empty()
    );
    assert_eq!(cache.rebuilds(), 1);
    // Each moves s/2 + a tiny extra: now within c, must be found (rebuild triggered).
    let d = (skin / 2.0 + 1e-9).next_up();
    let moved = [[d, 0.0, 0.0], [1.0 + skin - d, 0.0, 0.0]];
    assert_eq!(cache.query(&moved, 1.0).unwrap(), vec![(0, 1)]);
    assert_eq!(pairs_brute(&moved, 1.0).unwrap(), vec![(0, 1)]);
    assert_eq!(cache.rebuilds(), 2);
}

#[test]
fn random_jitter_sequences_match_reference() {
    for seed in 0..18 {
        let mut rng = Rng::new(1000 + seed);
        let skin = rng.choose(&[1e-6, 0.01, 0.05, 0.25, 0.3, 1.0]);
        let mut cache = NeighbourCache::new(1.0, skin).unwrap();
        let mut positions: Vec<Vec3> = (0..70)
            .map(|_| std::array::from_fn(|_| rng.uniform(0.0, 4.0)))
            .collect();
        for _ in 0..40 {
            let h = rng.choose(&[0.1, 0.2, 0.49, 0.51, 2.0, 3.0]) * skin;
            for p in &mut positions {
                for x in p.iter_mut() {
                    *x += rng.uniform(-h, h);
                }
            }
            assert_eq!(
                cache.query(&positions, 1.0).unwrap(),
                pairs_brute(&positions, 1.0).unwrap()
            );
        }
    }
}

#[test]
fn particle_count_change_rebuilds() {
    let mut cache = NeighbourCache::new(1.0, 0.5).unwrap();
    assert_eq!(
        cache.query(&[[0.0; 3], [0.5, 0.0, 0.0]], 1.0).unwrap(),
        vec![(0, 1)]
    );
    let three = [[0.0; 3], [0.5, 0.0, 0.0], [0.0, 0.5, 0.0]];
    assert_eq!(
        cache.query(&three, 1.0).unwrap(),
        pairs_brute(&three, 1.0).unwrap()
    );
    assert_eq!(cache.rebuilds(), 2);
}

#[test]
fn invalid_parameters_are_rejected() {
    for (cutoff, skin) in [
        (0.0, 0.1),
        (f64::NAN, 0.1),
        (1.0, 0.0),
        (1.0, 1e-7),
        (1.0, f64::INFINITY),
        (1.0, -0.1),
    ] {
        assert!(
            NeighbourCache::new(cutoff, skin).is_err(),
            "{cutoff} {skin}"
        );
    }
}

#[test]
fn invalid_queries_are_rejected_even_without_rebuild() {
    let mut cache = NeighbourCache::new(1.0, 0.5).unwrap();
    cache.query(&[[0.0; 3], [3.0, 0.0, 0.0]], 1.0).unwrap();
    assert!(cache.query(&[[0.0; 3], [3.0, 0.0, 0.0]], 0.9).is_err());
    assert!(
        cache
            .query(&[[f64::NAN, 0.0, 0.0], [3.0, 0.0, 0.0]], 1.0)
            .is_err()
    );
}

#[test]
fn rebuild_boundary_is_exact_to_a_few_ulps() {
    for skin in [1e-6, 0.2, 1.0] {
        let edge = skin * (1.0 - SKIN_SAFETY) / 2.0;
        let mut cache = NeighbourCache::new(1.0, skin).unwrap();
        cache.query(&[[0.0; 3], [5.0, 0.0, 0.0]], 1.0).unwrap();
        cache
            .query(
                &[[edge.next_down().next_down(), 0.0, 0.0], [5.0, 0.0, 0.0]],
                1.0,
            )
            .unwrap();
        assert_eq!(cache.rebuilds(), 1, "just under the threshold: reuse");
        cache
            .query(
                &[[edge.next_up().next_up(), 0.0, 0.0], [5.0, 0.0, 0.0]],
                1.0,
            )
            .unwrap();
        assert_eq!(cache.rebuilds(), 2, "just over: rebuild");
    }
}

#[test]
fn motion_along_each_axis_is_tracked() {
    let skin = 0.2;
    for axis in 0..3 {
        let mut cache = NeighbourCache::new(1.0, skin).unwrap();
        let mut b = [0.0; 3];
        b[axis] = 1.0 + skin;
        assert!(cache.query(&[[0.0; 3], b], 1.0).unwrap().is_empty());
        let d = skin / 2.0 + 1e-6;
        let (mut p, mut q) = ([0.0; 3], [0.0; 3]);
        p[axis] = d;
        q[axis] = 1.0 + skin - d;
        assert_eq!(cache.query(&[p, q], 1.0).unwrap(), vec![(0, 1)]);
        assert_eq!(pairs_brute(&[p, q], 1.0).unwrap(), vec![(0, 1)]);
    }
}
