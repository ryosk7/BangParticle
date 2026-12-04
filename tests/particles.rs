//! M3 (#5) acceptance tests for soft-sphere neighbour search and state update.

use bangparticle::particles::{
    DomainError, MAX_EXTENT_IN_CUTOFFS, Pair, SoftSphere, State, Vec3, forces, kinetic_energy,
    momentum, pairs_brute, pairs_cell_list, pairs_spatial_hash, step,
};
use bangparticle::rng::Rng;

const CUTOFF: f64 = 1.0;

fn uniform(rng: &mut Rng, n: usize, side: f64, origin: f64) -> Vec<Vec3> {
    (0..n)
        .map(|_| std::array::from_fn(|_| origin + rng.uniform(0.0, side)))
        .collect()
}

fn gaussian(rng: &mut Rng, n: usize) -> Vec<Vec3> {
    (0..n)
        .map(|_| std::array::from_fn(|_| rng.gauss(0.0, 1.0)))
        .collect()
}

fn all_match(positions: &[Vec3], cutoff: f64) {
    let expected = pairs_brute(positions, cutoff).unwrap();
    assert_eq!(pairs_cell_list(positions, cutoff).unwrap(), expected);
    assert_eq!(pairs_spatial_hash(positions, cutoff).unwrap(), expected);
}

#[test]
fn cell_list_equals_brute_on_random_configurations() {
    for seed in 0..20 {
        let mut rng = Rng::new(seed);
        let cutoff = rng.choose(&[1e-3, 0.37, 1.0, 13.0]);
        let n = rng.below(301);
        let side = cutoff * rng.choose(&[0.5, 3.0, 8.0]);
        let origin = rng.choose(&[0.0, -side / 2.0, -1e5 * cutoff]);
        all_match(&uniform(&mut rng, n, side, origin), cutoff);
    }
}

#[test]
fn cell_list_equals_brute_on_cell_boundaries_and_exact_cutoff() {
    // Adversarial: coordinates on and one ulp around cell edges, separations at exactly c.
    let mut values = Vec::new();
    for k in -3..=3 {
        let x = f64::from(k) * CUTOFF;
        values.extend([x, x.next_down(), x.next_up(), x + 0.5]);
    }
    let mut rng = Rng::new(7);
    let mut positions: Vec<Vec3> = Vec::new();
    for _ in 0..400 {
        let p: Vec3 = std::array::from_fn(|_| rng.choose(&values));
        if !positions.contains(&p) {
            positions.push(p);
        }
    }
    all_match(&positions, CUTOFF);
    assert_eq!(
        pairs_brute(&[[0.0; 3], [1.0, 0.0, 0.0]], CUTOFF).unwrap(),
        Vec::<Pair>::new()
    );
    let below = 1.0f64.next_down();
    assert_eq!(
        pairs_cell_list(&[[0.0; 3], [below, 0.0, 0.0]], CUTOFF).unwrap(),
        vec![(0, 1)]
    );
}

#[test]
fn cell_list_equals_brute_near_extent_limit() {
    let edge = MAX_EXTENT_IN_CUTOFFS * CUTOFF;
    let mut rng = Rng::new(3);
    let positions: Vec<Vec3> = (0..200)
        .map(|_| {
            [
                edge - rng.uniform(0.0, 3.0),
                -edge + rng.uniform(0.0, 3.0),
                rng.uniform(-1.0, 1.0),
            ]
        })
        .collect();
    all_match(&positions, CUTOFF);
}

#[test]
fn out_of_domain_positions_are_rejected() {
    for bad in [
        f64::NAN,
        f64::INFINITY,
        MAX_EXTENT_IN_CUTOFFS * CUTOFF * 1.0001,
    ] {
        let positions = [[0.0; 3], [bad, 0.0, 0.0]];
        for finder in [pairs_brute, pairs_cell_list, pairs_spatial_hash] {
            assert!(matches!(
                finder(&positions, CUTOFF),
                Err(DomainError::OutOfDomain { index: 1, .. })
            ));
        }
    }
}

#[test]
fn invalid_model_parameters_are_rejected() {
    for value in [0.0, -1.0, f64::NAN, f64::INFINITY] {
        assert!(SoftSphere::new(value, 1.0, 1.0).is_err());
        assert!(SoftSphere::new(1.0, value, 1.0).is_err());
        assert!(SoftSphere::new(1.0, 1.0, value).is_err());
    }
}

#[test]
fn invalid_state_and_dt_are_rejected() {
    let model = SoftSphere::new(1.0, 1.0, 1.0).unwrap();
    assert!(State::new(vec![[0.0; 3]], vec![]).is_err());
    assert!(State::new(vec![[0.0; 3]], vec![[f64::NAN, 0.0, 0.0]]).is_err());
    let state = State::new(vec![[0.0; 3]], vec![[0.0; 3]]).unwrap();
    for dt in [0.0, -1e-3, f64::NAN, f64::INFINITY] {
        assert!(step(&state, &model, dt, &mut pairs_cell_list).is_err());
    }
    let err = forces(
        &[[1.0, 2.0, 3.0], [1.0, 2.0, 3.0]],
        &model,
        &mut pairs_cell_list,
    );
    assert!(err.unwrap_err().to_string().contains("coincide"));
}

fn random_state(seed: u64, n: usize, side: f64) -> State {
    let mut rng = Rng::new(seed);
    let positions = uniform(&mut rng, n, side, 0.0);
    State::new(positions, gaussian(&mut rng, n)).unwrap()
}

#[test]
fn step_is_bitwise_identical_between_reference_and_candidates() {
    let model = SoftSphere::new(1.0, 50.0, 1.0).unwrap();
    let mut reference = random_state(11, 150, 4.0);
    let mut cell = reference.clone();
    let mut hash = reference.clone();
    for _ in 0..30 {
        reference = step(&reference, &model, 1e-3, &mut pairs_brute).unwrap();
        cell = step(&cell, &model, 1e-3, &mut pairs_cell_list).unwrap();
        hash = step(&hash, &model, 1e-3, &mut pairs_spatial_hash).unwrap();
    }
    assert_eq!(cell, reference);
    assert_eq!(hash, reference);
}

#[test]
fn pair_forces_conserve_momentum_and_energy_drift_is_bounded() {
    let model = SoftSphere::new(1.0, 100.0, 1.0).unwrap();
    let mut state = random_state(5, 60, 3.0);
    let energy = |s: &State| {
        kinetic_energy(s, &model)
            + forces(s.positions(), &model, &mut pairs_cell_list)
                .unwrap()
                .1
    };
    let p0 = momentum(&state, &model);
    let e0 = energy(&state);
    let mut worst = 0.0f64;
    for _ in 0..2000 {
        state = step(&state, &model, 1e-3, &mut pairs_cell_list).unwrap();
        worst = worst.max((energy(&state) - e0).abs() / e0);
    }
    let p1 = momentum(&state, &model);
    for axis in 0..3 {
        assert!((p0[axis] - p1[axis]).abs() < 1e-11, "momentum axis {axis}");
    }
    // Symplectic integrator: error stays bounded rather than accumulating (frozen budget 1%).
    assert!(worst < 1e-2, "energy drift {worst}");
}

/// (outgoing relative velocity, contact duration) for a head-on two-body hit.
fn head_on(dt: f64) -> (f64, f64) {
    let model = SoftSphere::new(1.0, 200.0, 2.0).unwrap();
    let v0 = 1.0;
    let mut state = State::new(
        vec![[-1.0, 0.0, 0.0], [1.0, 0.0, 0.0]],
        vec![[v0 / 2.0, 0.0, 0.0], [-v0 / 2.0, 0.0, 0.0]],
    )
    .unwrap();
    let mut t = 0.0;
    let mut contact_start = None;
    loop {
        state = step(&state, &model, dt, &mut pairs_cell_list).unwrap();
        t += dt;
        let touching = !pairs_cell_list(state.positions(), model.cutoff())
            .unwrap()
            .is_empty();
        if touching && contact_start.is_none() {
            contact_start = Some(t);
        }
        if let Some(start) = contact_start
            && !touching
        {
            let relative = state.velocities()[1][0] - state.velocities()[0][0];
            return (relative, t - start);
        }
        assert!(t < 10.0);
    }
}

#[test]
fn two_body_collision_matches_analytic_harmonic_solution() {
    // Reduced mass m/2 on spring k: omega = sqrt(2k/m), contact lasts pi/omega, elastic exit.
    let omega = (2.0f64 * 200.0 / 2.0).sqrt();
    let expected_duration = std::f64::consts::PI / omega;
    let mut errors = Vec::new();
    for dt in [4e-4, 2e-4, 1e-4] {
        let (relative, duration) = head_on(dt);
        assert!((relative - 1.0).abs() < 2e-5, "dt={dt} relative={relative}");
        assert!((duration - expected_duration).abs() <= 2.0 * dt);
        errors.push((relative - 1.0).abs());
    }
    // Velocity error must shrink as dt halves (convergence, not a single lucky dt).
    assert!(errors[0] > errors[1] && errors[1] > errors[2], "{errors:?}");
}

#[test]
fn spatial_hash_resolves_bucket_collisions_exactly() {
    // Many distinct far-apart cells in few buckets: tiny n forces a small table.
    let mut rng = Rng::new(9);
    for _ in 0..50 {
        let extra = rng.below(7);
        let mut positions: Vec<Vec3> = (0..extra)
            .map(|_| {
                [
                    rng.range_inclusive(-50, 50) as f64,
                    rng.range_inclusive(-50, 50) as f64,
                    rng.uniform(0.0, 0.9),
                ]
            })
            .collect();
        positions.extend([[0.1, 0.1, 0.1], [0.6, 0.1, 0.1]]);
        assert_eq!(
            pairs_spatial_hash(&positions, CUTOFF).unwrap(),
            pairs_brute(&positions, CUTOFF).unwrap()
        );
    }
}
