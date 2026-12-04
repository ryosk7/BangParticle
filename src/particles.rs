//! Soft-sphere particle state update with a brute-force reference and cell-list candidates.
//!
//! Domain (frozen for M3, #5):
//! - 3D, open (non-periodic) space, consistent units chosen by the caller.
//! - Equal-mass particles; pair force F = k (c - r) along the separation for r < c, else 0.
//!   Potential U = k (c - r)^2 / 2. c = cutoff > 0, k = stiffness > 0, m = mass > 0.
//! - Coordinates finite with |x| <= `MAX_EXTENT_IN_CUTOFFS` * c; no coincident interacting
//!   pair. Inputs outside the domain are rejected with [`DomainError`] (no silent fallback).
//!
//! Exact equivalence of [`pairs_cell_list`] / [`pairs_spatial_hash`] with [`pairs_brute`]:
//! all use the same predicate `dist2(p[i], p[j]) < c*c` with i < j and return sorted pairs,
//! so equal sets give bitwise-equal downstream force sums. Cells have width
//! w = c (1 + `CELL_MARGIN`). Over the reals, |x - y| < w implies the cell indices
//! floor(x/w), floor(y/w) differ by at most 1 (machine-checked:
//! `BangParticle.cell_index_adjacent` in `proofs/`). The floating-point part (the predicate
//! admits true separations up to c (1 + ~4u), u = 2^-53, which stay below (1 - 9e-7) w, and
//! the rounding of x / w is below 2.3e-10 cells inside the extent bound) is a pen-and-paper
//! argument checked by tests, not a machine-checked proof.

use std::collections::HashMap;
use std::fmt;

pub type Vec3 = [f64; 3];
pub type Pair = (usize, usize);

pub const CELL_MARGIN: f64 = 1e-6;
pub const MAX_EXTENT_IN_CUTOFFS: f64 = 1e6;

#[derive(Debug, Clone, PartialEq)]
pub enum DomainError {
    NotFinitePositive { name: &'static str, value: f64 },
    LengthMismatch { positions: usize, velocities: usize },
    NonFinite { what: &'static str, index: usize },
    OutOfDomain { index: usize, limit: f64 },
    Coincident { i: usize, j: usize },
    CutoffMismatch { built: f64, asked: f64 },
    SkinTooSmall { skin: f64, minimum: f64 },
}

impl fmt::Display for DomainError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::NotFinitePositive { name, value } => {
                write!(f, "{name} must be finite and positive, got {value:?}")
            }
            Self::LengthMismatch {
                positions,
                velocities,
            } => write!(
                f,
                "positions ({positions}) and velocities ({velocities}) must have equal length"
            ),
            Self::NonFinite { what, index } => write!(f, "{what} {index} must be 3 finite floats"),
            Self::OutOfDomain { index, limit } => {
                write!(f, "position {index} outside domain |x| <= {limit:?}")
            }
            Self::Coincident { i, j } => {
                write!(
                    f,
                    "particles {i} and {j} coincide; force direction undefined"
                )
            }
            Self::CutoffMismatch { built, asked } => {
                write!(f, "cache built for cutoff {built:?}, asked {asked:?}")
            }
            Self::SkinTooSmall { skin, minimum } => {
                write!(f, "skin must be finite and >= {minimum:?}, got {skin:?}")
            }
        }
    }
}

impl std::error::Error for DomainError {}

pub(crate) fn finite_positive(name: &'static str, value: f64) -> Result<f64, DomainError> {
    if value.is_finite() && value > 0.0 {
        Ok(value)
    } else {
        Err(DomainError::NotFinitePositive { name, value })
    }
}

#[derive(Debug, Clone, Copy, PartialEq)]
pub struct SoftSphere {
    cutoff: f64,
    stiffness: f64,
    mass: f64,
}

impl SoftSphere {
    pub fn new(cutoff: f64, stiffness: f64, mass: f64) -> Result<Self, DomainError> {
        Ok(Self {
            cutoff: finite_positive("cutoff", cutoff)?,
            stiffness: finite_positive("stiffness", stiffness)?,
            mass: finite_positive("mass", mass)?,
        })
    }

    #[must_use]
    pub fn cutoff(&self) -> f64 {
        self.cutoff
    }

    #[must_use]
    pub fn stiffness(&self) -> f64 {
        self.stiffness
    }

    #[must_use]
    pub fn mass(&self) -> f64 {
        self.mass
    }
}

/// Positions and velocities; equality is exact (bitwise up to the sign of zero).
#[derive(Debug, Clone, PartialEq)]
pub struct State {
    positions: Vec<Vec3>,
    velocities: Vec<Vec3>,
}

impl State {
    pub fn new(positions: Vec<Vec3>, velocities: Vec<Vec3>) -> Result<Self, DomainError> {
        if positions.len() != velocities.len() {
            return Err(DomainError::LengthMismatch {
                positions: positions.len(),
                velocities: velocities.len(),
            });
        }
        for (vectors, what) in [(&positions, "position"), (&velocities, "velocity")] {
            if let Some(index) = vectors
                .iter()
                .position(|v| !v.iter().all(|x| x.is_finite()))
            {
                return Err(DomainError::NonFinite { what, index });
            }
        }
        Ok(Self {
            positions,
            velocities,
        })
    }

    #[must_use]
    pub fn positions(&self) -> &[Vec3] {
        &self.positions
    }

    #[must_use]
    pub fn velocities(&self) -> &[Vec3] {
        &self.velocities
    }
}

#[must_use]
pub fn dist2(a: &Vec3, b: &Vec3) -> f64 {
    let dx = a[0] - b[0];
    let dy = a[1] - b[1];
    let dz = a[2] - b[2];
    dx * dx + dy * dy + dz * dz
}

pub fn check_domain(positions: &[Vec3], cutoff: f64) -> Result<(), DomainError> {
    finite_positive("cutoff", cutoff)?;
    let limit = MAX_EXTENT_IN_CUTOFFS * cutoff;
    match positions
        .iter()
        .position(|p| !p.iter().all(|x| x.is_finite() && x.abs() <= limit))
    {
        Some(index) => Err(DomainError::OutOfDomain { index, limit }),
        None => Ok(()),
    }
}

/// Reference: all i < j with squared distance < cutoff^2, O(N^2), sorted.
pub fn pairs_brute(positions: &[Vec3], cutoff: f64) -> Result<Vec<Pair>, DomainError> {
    check_domain(positions, cutoff)?;
    let c2 = cutoff * cutoff;
    let mut found = Vec::new();
    for i in 0..positions.len() {
        for j in i + 1..positions.len() {
            if dist2(&positions[i], &positions[j]) < c2 {
                found.push((i, j));
            }
        }
    }
    Ok(found)
}

type Cell = [i64; 3];

fn cell_of(p: &Vec3, width: f64) -> Cell {
    // Inside the extent bound |x / width| < 1e6 + 1, so the conversion is exact.
    [
        (p[0] / width).floor() as i64,
        (p[1] / width).floor() as i64,
        (p[2] / width).floor() as i64,
    ]
}

const OFFSETS: [Cell; 27] = {
    let mut out = [[0; 3]; 27];
    let mut k = 0;
    while k < 27 {
        out[k] = [
            (k / 9) as i64 - 1,
            ((k / 3) % 3) as i64 - 1,
            (k % 3) as i64 - 1,
        ];
        k += 1;
    }
    out
};

fn neighbour(cell: Cell, offset: Cell) -> Cell {
    [
        cell[0] + offset[0],
        cell[1] + offset[1],
        cell[2] + offset[2],
    ]
}

/// Candidate: same pair set as [`pairs_brute`] via a uniform cell grid, ~O(N) at fixed density.
pub fn pairs_cell_list(positions: &[Vec3], cutoff: f64) -> Result<Vec<Pair>, DomainError> {
    check_domain(positions, cutoff)?;
    let c2 = cutoff * cutoff;
    let width = cutoff * (1.0 + CELL_MARGIN);
    let mut cells: HashMap<Cell, Vec<usize>> = HashMap::new();
    for (index, p) in positions.iter().enumerate() {
        cells.entry(cell_of(p, width)).or_default().push(index);
    }
    let mut found = Vec::new();
    for (cell, members) in &cells {
        for offset in OFFSETS {
            let Some(others) = cells.get(&neighbour(*cell, offset)) else {
                continue;
            };
            for &i in members {
                for &j in others {
                    if i < j && dist2(&positions[i], &positions[j]) < c2 {
                        found.push((i, j));
                    }
                }
            }
        }
    }
    found.sort_unstable();
    Ok(found)
}

const HASH_PRIMES: [u32; 3] = [73_856_093, 19_349_663, 83_492_791];

/// 32-bit spatial hash as used by GPU kernels (Teschner et al. 2003 primes). Each coordinate
/// is reduced to its low 32 bits (two's complement) before the wrapping multiply.
fn cell_hash(cell: Cell, mask: u32) -> u32 {
    let h = (cell[0] as u32).wrapping_mul(HASH_PRIMES[0])
        ^ (cell[1] as u32).wrapping_mul(HASH_PRIMES[1])
        ^ (cell[2] as u32).wrapping_mul(HASH_PRIMES[2]);
    h & mask
}

/// Power-of-two bucket count >= 2n (load factor <= 0.5); fixed so memory is bounded.
#[must_use]
pub fn hash_table_size(n: usize) -> usize {
    (2 * n.max(1)).next_power_of_two()
}

/// GPU-structured candidate: hashed cells, counting sort, flat start/end arrays.
///
/// Uses only fixed-size flat arrays (no dynamic maps) so it maps 1:1 to a kernel sequence:
/// hash -> histogram -> exclusive scan -> scatter -> per-particle 27-cell gather. Bucket
/// collisions are resolved by comparing exact cell coordinates, so each pair is found once
/// and the result equals [`pairs_brute`] exactly.
pub fn pairs_spatial_hash(positions: &[Vec3], cutoff: f64) -> Result<Vec<Pair>, DomainError> {
    check_domain(positions, cutoff)?;
    let n = positions.len();
    let c2 = cutoff * cutoff;
    let width = cutoff * (1.0 + CELL_MARGIN);
    let size = hash_table_size(n);
    // size <= 2^33 would overflow u32 masks; the domain caps n far below that in practice.
    let mask = u32::try_from(size - 1).expect("hash table size exceeds 2^32 buckets");
    let cells: Vec<Cell> = positions.iter().map(|p| cell_of(p, width)).collect();
    let keys: Vec<usize> = cells.iter().map(|&c| cell_hash(c, mask) as usize).collect();
    let mut start = vec![0usize; size + 1];
    for &key in &keys {
        start[key + 1] += 1;
    }
    for b in 0..size {
        start[b + 1] += start[b];
    }
    let mut cursor = start[..size].to_vec();
    let mut order = vec![0usize; n];
    for (index, &key) in keys.iter().enumerate() {
        order[cursor[key]] = index;
        cursor[key] += 1;
    }
    let mut found = Vec::new();
    for i in 0..n {
        for offset in OFFSETS {
            let cell = neighbour(cells[i], offset);
            let bucket = cell_hash(cell, mask) as usize;
            for &j in &order[start[bucket]..start[bucket + 1]] {
                if i < j && cells[j] == cell && dist2(&positions[i], &positions[j]) < c2 {
                    found.push((i, j));
                }
            }
        }
    }
    found.sort_unstable();
    Ok(found)
}

/// Per-particle forces and total potential energy.
///
/// Each pair contributes exactly opposite vectors, accumulated in sorted pair order.
pub fn forces<F>(
    positions: &[Vec3],
    model: &SoftSphere,
    find_pairs: &mut F,
) -> Result<(Vec<Vec3>, f64), DomainError>
where
    F: FnMut(&[Vec3], f64) -> Result<Vec<Pair>, DomainError>,
{
    let mut out = vec![[0.0; 3]; positions.len()];
    let mut energy = 0.0;
    for (i, j) in find_pairs(positions, model.cutoff)? {
        let (a, b) = (&positions[i], &positions[j]);
        let r = dist2(a, b).sqrt();
        if r == 0.0 {
            return Err(DomainError::Coincident { i, j });
        }
        let overlap = model.cutoff - r;
        let scale = model.stiffness * overlap / r;
        for axis in 0..3 {
            let g = (a[axis] - b[axis]) * scale;
            out[i][axis] += g;
            out[j][axis] -= g;
        }
        energy += 0.5 * model.stiffness * overlap * overlap;
    }
    Ok((out, energy))
}

#[must_use]
pub fn kinetic_energy(state: &State, model: &SoftSphere) -> f64 {
    let sum: f64 = state
        .velocities
        .iter()
        .map(|v| v[0] * v[0] + v[1] * v[1] + v[2] * v[2])
        .sum();
    0.5 * model.mass * sum
}

/// Total momentum; each component is a correctly rounded sum.
#[must_use]
pub fn momentum(state: &State, model: &SoftSphere) -> Vec3 {
    let component = |axis: usize| crate::fsum::fsum(state.velocities.iter().map(|v| v[axis]));
    [
        model.mass * component(0),
        model.mass * component(1),
        model.mass * component(2),
    ]
}

/// Advance one velocity-Verlet step (symplectic, second order for smooth forces).
///
/// The force derivative is discontinuous at r = cutoff, so contact entry/exit is first order.
pub fn step<F>(
    state: &State,
    model: &SoftSphere,
    dt: f64,
    find_pairs: &mut F,
) -> Result<State, DomainError>
where
    F: FnMut(&[Vec3], f64) -> Result<Vec<Pair>, DomainError>,
{
    finite_positive("dt", dt)?;
    let inv_m = 1.0 / model.mass;
    let (f0, _) = forces(&state.positions, model, find_pairs)?;
    let half: Vec<Vec3> = state
        .velocities
        .iter()
        .zip(&f0)
        .map(|(v, f)| std::array::from_fn(|k| v[k] + 0.5 * dt * f[k] * inv_m))
        .collect();
    let moved: Vec<Vec3> = state
        .positions
        .iter()
        .zip(&half)
        .map(|(p, h)| std::array::from_fn(|k| p[k] + dt * h[k]))
        .collect();
    let (f1, _) = forces(&moved, model, find_pairs)?;
    let velocities: Vec<Vec3> = half
        .iter()
        .zip(&f1)
        .map(|(h, f)| std::array::from_fn(|k| h[k] + 0.5 * dt * f[k] * inv_m))
        .collect();
    State::new(moved, velocities)
}
