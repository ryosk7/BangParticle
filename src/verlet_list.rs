//! Verlet-skin neighbour cache: reuse one pair search across many substeps (M3, #5).
//!
//! The spec-derived budget ([`crate::budget`]) is bandwidth-bound, and the neighbour rebuild
//! (hash, sort, reorder, bounds) is ~148 of 232 streamed bytes per particle-substep. A skin s
//! lets one search at radius c + s serve every substep until some particle has moved s/2.
//!
//! Exactness: [`NeighbourCache::query`] returns exactly `pairs_brute(positions, c)`.
//! Candidates are all pairs with fl(d^2) < (c + s)^2 at build time, filtered by the same
//! predicate fl(d^2) < c^2 the reference uses, in sorted order, so forces are bitwise equal.
//!
//! Completeness over the reals (machine-checked: `BangParticle.skin_margin` in `proofs/`): if
//! both particles moved less than s/2 since the build and are now closer than c, they were
//! closer than c + s at the build. The floating-point margin (true d_now < c(1 + 4u); rebuild
//! rule 2 fl(max displacement) < s (1 - `SKIN_SAFETY`) leaves s `SKIN_SAFETY` - O(u)(c + s) of
//! slack, positive when s >= `MIN_SKIN_FRACTION` c, u = 2^-53) is a pen-and-paper argument
//! checked by tests, not a machine-checked proof.

use crate::particles::{
    DomainError, Pair, Vec3, check_domain, dist2, finite_positive, pairs_spatial_hash,
};

pub const SKIN_SAFETY: f64 = 1e-6;
pub const MIN_SKIN_FRACTION: f64 = 1e-6;

pub type PairBuilder = fn(&[Vec3], f64) -> Result<Vec<Pair>, DomainError>;

/// Stateful pair finder for one simulation. Not shared across simulations.
#[derive(Debug)]
pub struct NeighbourCache {
    cutoff: f64,
    skin: f64,
    build: PairBuilder,
    reference: Option<Vec<Vec3>>,
    candidates: Vec<Pair>,
    rebuilds: u64,
    queries: u64,
}

impl NeighbourCache {
    pub fn new(cutoff: f64, skin: f64) -> Result<Self, DomainError> {
        Self::with_builder(cutoff, skin, pairs_spatial_hash)
    }

    pub fn with_builder(cutoff: f64, skin: f64, build: PairBuilder) -> Result<Self, DomainError> {
        finite_positive("cutoff", cutoff)?;
        let minimum = MIN_SKIN_FRACTION * cutoff;
        if !(skin.is_finite() && skin >= minimum) {
            return Err(DomainError::SkinTooSmall { skin, minimum });
        }
        Ok(Self {
            cutoff,
            skin,
            build,
            reference: None,
            candidates: Vec::new(),
            rebuilds: 0,
            queries: 0,
        })
    }

    #[must_use]
    pub fn rebuilds(&self) -> u64 {
        self.rebuilds
    }

    #[must_use]
    pub fn queries(&self) -> u64 {
        self.queries
    }

    fn needs_rebuild(&self, positions: &[Vec3]) -> bool {
        let Some(reference) = &self.reference else {
            return true;
        };
        if reference.len() != positions.len() {
            return true;
        }
        let half = self.skin * (1.0 - SKIN_SAFETY) / 2.0;
        let limit = half * half;
        positions
            .iter()
            .zip(reference)
            .any(|(p, r)| dist2(p, r) >= limit)
    }

    /// Pairs within `cutoff`, identical to `pairs_brute(positions, cutoff)`.
    pub fn query(&mut self, positions: &[Vec3], cutoff: f64) -> Result<Vec<Pair>, DomainError> {
        if cutoff.to_bits() != self.cutoff.to_bits() {
            return Err(DomainError::CutoffMismatch {
                built: self.cutoff,
                asked: cutoff,
            });
        }
        check_domain(positions, cutoff)?; // every query: no stale result for invalid input
        self.queries += 1;
        if self.needs_rebuild(positions) {
            self.candidates = (self.build)(positions, cutoff + self.skin)?;
            self.reference = Some(positions.to_vec());
            self.rebuilds += 1;
        }
        let c2 = cutoff * cutoff;
        Ok(self
            .candidates
            .iter()
            .copied()
            .filter(|&(i, j)| dist2(&positions[i], &positions[j]) < c2)
            .collect())
    }
}
