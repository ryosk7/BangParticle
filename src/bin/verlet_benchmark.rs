//! Measure rebuild-every-query vs Verlet-skin neighbour cache on one trajectory (M3, #5).
//!
//! Usage: `verlet_benchmark [--repeats N]` (build with `--release`).
//! Diagnostic CPU evidence only; not an Olares One / GPU measurement. Every run must produce
//! a state bitwise identical to the brute-force reference, otherwise no timing is reported.
//! Exit 1 (REJECTED) if no skin reaches the frozen `MIN_SPEEDUP`.

use std::time::Instant;

use bangparticle::particles::{
    DomainError, Pair, SoftSphere, State, Vec3, pairs_brute, pairs_spatial_hash, step,
};
use bangparticle::rng::Rng;
use bangparticle::stats::{max, median, min};
use bangparticle::verlet_list::NeighbourCache;

const SEED: u64 = 20_261_202;
const N: usize = 800;
const DENSITY: f64 = 0.5;
const STEPS: usize = 100;
const DT: f64 = 1e-3;
const SKINS: [f64; 3] = [0.1, 0.2, 0.4];
const MIN_SPEEDUP: f64 = 2.0; // frozen acceptance threshold (#19)

fn model() -> SoftSphere {
    SoftSphere::new(1.0, 50.0, 1.0).expect("valid model")
}

fn initial_state() -> State {
    let mut rng = Rng::new(SEED);
    let side = (N as f64 / DENSITY).cbrt();
    let positions: Vec<Vec3> = (0..N)
        .map(|_| std::array::from_fn(|_| rng.uniform(0.0, side)))
        .collect();
    let velocities: Vec<Vec3> = (0..N)
        .map(|_| std::array::from_fn(|_| rng.gauss(0.0, 1.0)))
        .collect();
    State::new(positions, velocities).expect("finite initial state")
}

fn run<F>(mut finder: F) -> Result<(State, f64), DomainError>
where
    F: FnMut(&[Vec3], f64) -> Result<Vec<Pair>, DomainError>,
{
    let model = model();
    let mut state = initial_state();
    let start = Instant::now();
    for _ in 0..STEPS {
        state = step(&state, &model, DT, &mut finder)?;
    }
    Ok((state, start.elapsed().as_secs_f64()))
}

fn main() -> Result<std::process::ExitCode, Box<dyn std::error::Error>> {
    let mut repeats = 5usize;
    let args: Vec<String> = std::env::args().skip(1).collect();
    match args.as_slice() {
        [] => {}
        [flag, v] if flag == "--repeats" => match v.parse() {
            Ok(r) if r >= 1 => repeats = r,
            _ => return Err(format!("--repeats must be a positive integer, got {v:?}").into()),
        },
        _ => return Err("usage: verlet_benchmark [--repeats N]".into()),
    }
    let (reference, _) = run(pairs_brute)?; // exact O(N^2) reference, not the candidate path
    if run(pairs_spatial_hash)?.0 != reference {
        return Err("spatial hash trajectory differs from brute-force reference".into());
    }
    let mut base = Vec::new();
    for _ in 0..repeats {
        base.push(run(pairs_spatial_hash)?.1);
    }
    let base_median = median(&base).ok_or("no samples")?;
    let profile = if cfg!(debug_assertions) {
        "debug"
    } else {
        "release"
    };
    println!("N={N} steps={STEPS} dt={DT} seed={SEED} repeats={repeats} profile={profile}");
    println!(
        "rebuild every query: median {base_median:.4}s (min {:.4}, max {:.4}), queries {}",
        min(&base).unwrap_or(f64::NAN),
        max(&base).unwrap_or(f64::NAN),
        2 * STEPS
    );
    let mut best = 0.0f64;
    for skin in SKINS {
        let mut times = Vec::new();
        let mut rebuilds = 0;
        for _ in 0..repeats {
            let mut cache = NeighbourCache::new(1.0, skin)?;
            let (state, seconds) = run(|p: &[Vec3], c| cache.query(p, c))?;
            if state != reference {
                return Err(format!("skin={skin}: trajectory differs from reference").into());
            }
            times.push(seconds);
            rebuilds = cache.rebuilds();
        }
        let m = median(&times).ok_or("no samples")?;
        best = best.max(base_median / m);
        println!(
            "skin={skin}: median {m:.4}s (min {:.4}, max {:.4}), rebuilds {rebuilds}/{}, speedup {:.2}x",
            min(&times).unwrap_or(f64::NAN),
            max(&times).unwrap_or(f64::NAN),
            2 * STEPS,
            base_median / m
        );
    }
    if best < MIN_SPEEDUP {
        println!("REJECTED: best speedup {best:.2}x < {MIN_SPEEDUP}x");
        return Ok(std::process::ExitCode::FAILURE);
    }
    println!("ACCEPTED: best speedup {best:.2}x >= {MIN_SPEEDUP}x");
    Ok(std::process::ExitCode::SUCCESS)
}
