//! Measure brute-force vs cell-list vs spatial-hash pair search at fixed density (M3, #5).
//!
//! Usage: `neighbors_benchmark [--repeats N] [--out PATH]` (build with `--release`).
//! Diagnostic CPU evidence only; not an Olares One / GPU measurement.

use std::time::Instant;

use bangparticle::json::Json;
use bangparticle::particles::{
    DomainError, Pair, Vec3, pairs_brute, pairs_cell_list, pairs_spatial_hash,
};
use bangparticle::provenance::provenance;
use bangparticle::rng::Rng;
use bangparticle::stats::{max, median, min};

const SIZES: [usize; 5] = [250, 500, 1000, 2000, 4000];
const DENSITY: f64 = 0.5; // particles per cutoff^3 (~2 neighbours each); frozen workload
const SEED: u64 = 20_261_202;

type Finder = fn(&[Vec3], f64) -> Result<Vec<Pair>, DomainError>;

fn positions(n: usize, seed: u64) -> Vec<Vec3> {
    let mut rng = Rng::new(seed);
    let side = (n as f64 / DENSITY).cbrt();
    (0..n)
        .map(|_| std::array::from_fn(|_| rng.uniform(0.0, side)))
        .collect()
}

fn time(finder: Finder, positions: &[Vec3], repeats: usize) -> Result<Vec<f64>, DomainError> {
    let mut samples = Vec::with_capacity(repeats);
    for _ in 0..repeats {
        let start = Instant::now();
        std::hint::black_box(finder(positions, 1.0)?);
        samples.push(start.elapsed().as_secs_f64());
    }
    Ok(samples)
}

fn summary(samples: &[f64]) -> Json {
    let stat = |v: Option<f64>| v.map_or(Json::Null, Json::Float);
    Json::object([
        ("median_s", stat(median(samples))),
        ("min_s", stat(min(samples))),
        ("max_s", stat(max(samples))),
    ])
}

fn run(repeats: usize) -> Result<Json, String> {
    let mut rows = Vec::new();
    for n in SIZES {
        let p = positions(n, SEED + n as u64);
        let reference = pairs_brute(&p, 1.0).map_err(|e| e.to_string())?;
        for (name, finder) in [
            ("cell_list", pairs_cell_list as Finder),
            ("spatial_hash", pairs_spatial_hash),
        ] {
            // Never report a speedup for a candidate that disagrees with the reference.
            if finder(&p, 1.0).map_err(|e| e.to_string())? != reference {
                return Err(format!("{name}: pair set differs from reference at n={n}"));
            }
        }
        let brute = time(pairs_brute, &p, repeats).map_err(|e| e.to_string())?;
        let cell = time(pairs_cell_list, &p, repeats).map_err(|e| e.to_string())?;
        let hash = time(pairs_spatial_hash, &p, repeats).map_err(|e| e.to_string())?;
        let speedup = |candidate: &[f64]| match (median(&brute), median(candidate)) {
            (Some(b), Some(c)) if c > 0.0 => Json::Float(b / c),
            _ => Json::Null,
        };
        println!(
            "n={n:5} pairs={:5} brute={:.6}s cell={:.6}s hash={:.6}s",
            reference.len(),
            median(&brute).unwrap_or(f64::NAN),
            median(&cell).unwrap_or(f64::NAN),
            median(&hash).unwrap_or(f64::NAN),
        );
        rows.push(Json::object([
            ("n", Json::Int(n as i64)),
            ("pairs", Json::Int(reference.len() as i64)),
            ("brute", summary(&brute)),
            ("cell_list", summary(&cell)),
            ("spatial_hash", summary(&hash)),
            ("cell_list_speedup_median", speedup(&cell)),
            ("spatial_hash_speedup_median", speedup(&hash)),
        ]));
    }
    Ok(Json::object([
        ("environment", provenance()),
        (
            "profile",
            Json::str(if cfg!(debug_assertions) {
                "debug"
            } else {
                "release"
            }),
        ),
        ("seed", Json::Int(SEED as i64)),
        ("density", Json::Float(DENSITY)),
        ("repeats", Json::Int(repeats as i64)),
        ("rows", Json::Array(rows)),
    ]))
}

fn main() {
    let mut repeats = 7usize;
    let mut out = ".verification/neighbors.json".to_owned();
    let mut args = std::env::args().skip(1);
    while let Some(arg) = args.next() {
        let value = args.next();
        match (arg.as_str(), value) {
            ("--repeats", Some(v)) => match v.parse() {
                Ok(r) if r >= 1 => repeats = r,
                _ => usage(&format!("--repeats must be a positive integer, got {v:?}")),
            },
            ("--out", Some(v)) => out = v,
            _ => usage(&format!("unexpected argument {arg:?}")),
        }
    }
    let record = run(repeats).unwrap_or_else(|e| {
        eprintln!("error: {e}");
        std::process::exit(1);
    });
    let text = record.to_pretty().expect("benchmark record is finite");
    let path = std::path::Path::new(&out);
    if let Some(parent) = path.parent().filter(|p| !p.as_os_str().is_empty()) {
        std::fs::create_dir_all(parent).expect("create output directory");
    }
    std::fs::write(path, text).expect("write benchmark record");
}

fn usage(message: &str) -> ! {
    eprintln!("usage: neighbors_benchmark [--repeats N] [--out PATH]\nerror: {message}");
    std::process::exit(2);
}
