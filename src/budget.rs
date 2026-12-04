//! Spec-derived particle budget for the GPU form of `pairs_spatial_hash` + velocity Verlet.
//!
//! Roofline-style upper bound: min(capacity, bandwidth, compute) limits on particles per frame.
//! It is a design input, not a performance claim; M1 (#3) measurements supersede every figure.
//!
//! ```text
//! Memory layout modelled (float32 SoA, uint32 indices), per particle:
//!   resident: pos 12, vel 12, force 12, cell key 4, sort index 4, sorted pos 12, sorted vel 12,
//!             radix-sort scratch (keys+values double buffer) 16          -> 84 B
//!   hash table: start/end uint32 x `hash_table_size(n)` <= 4n buckets    -> <= 32 B
//! DRAM traffic per particle per substep (neighbour rebuild every substep):
//!   hash 20, radix sort 4 passes x 16 = 64, reorder 52, bucket bounds 12,
//!   force own read+write 24, Verlet integrate 60                        -> 232 B
//!   + neighbour position misses: neighbour_dram_fraction x candidates x 12 B.
//! ```
//!
//! Verlet-skin mode (`skin_fraction` s > 0, see [`crate::verlet_list`]): the 148 B rebuild part
//! is paid once per `rebuild_interval` substeps; each substep instead streams the stored
//! neighbour list (uint32 per entry, entries = (4/3) pi rho (1 + s)^3), which stays resident.
//! Omitted (small once amortised over the interval, so the bound is slightly optimistic):
//! writing the list at each rebuild (~entries x 4 B) and position misses on the larger
//! rebuild candidate set.

use std::fmt;

use crate::hardware::HardwareSpec;
use crate::particles::CELL_MARGIN;

pub const RESIDENT_BYTES: f64 = 84.0;
pub const TABLE_BYTES_MAX: f64 = 32.0;
pub const STREAMED_BYTES: f64 = 232.0;
pub const REBUILD_BYTES: f64 = 148.0; // hash 20 + radix sort 64 + reorder 52 + bucket bounds 12
pub const LIST_ENTRY_BYTES: f64 = 4.0;
pub const POSITION_BYTES: f64 = 12.0;
pub const FLOP_PER_CANDIDATE: f64 = 10.0; // 3 sub, 3 mul, 2 add, compare, cell check
pub const FLOP_PER_INTERACTION: f64 = 30.0; // sqrt, divide, scale, 6 accumulations, energy

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Limit {
    Capacity,
    Bandwidth,
    Compute,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct InvalidAssumption {
    pub field: &'static str,
    pub requirement: &'static str,
}

impl fmt::Display for InvalidAssumption {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "{} {}", self.field, self.requirement)
    }
}

impl std::error::Error for InvalidAssumption {}

/// Every non-published input; values must be replaced by M1 measurements.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Assumptions {
    pub fps: f64,
    pub substeps_per_frame: u32,
    /// Rest of the frame is for capture/rendering/encode.
    pub sim_share_of_frame: f64,
    /// Rest of VRAM is for render targets, assets, models.
    pub sim_share_of_vram: f64,
    pub achieved_bandwidth_fraction: f64,
    pub achieved_flop_fraction: f64,
    /// Cell-sorted neighbours mostly hit L1/L2.
    pub neighbour_dram_fraction: f64,
    pub density_per_cutoff3: f64,
    /// skin / cutoff; 0 = rebuild every substep.
    pub skin_fraction: f64,
    /// Substeps per neighbour rebuild (measured, e.g. by the verlet benchmark).
    pub rebuild_interval: u32,
}

impl Default for Assumptions {
    fn default() -> Self {
        Self {
            fps: 24.0,
            substeps_per_frame: 8,
            sim_share_of_frame: 0.5,
            sim_share_of_vram: 0.25,
            achieved_bandwidth_fraction: 0.7,
            achieved_flop_fraction: 0.3,
            neighbour_dram_fraction: 0.1,
            density_per_cutoff3: 0.5,
            skin_fraction: 0.0,
            rebuild_interval: 1,
        }
    }
}

impl Assumptions {
    pub fn validate(&self) -> Result<(), InvalidAssumption> {
        let fail = |field, requirement| Err(InvalidAssumption { field, requirement });
        if self.substeps_per_frame < 1 {
            return fail("substeps_per_frame", "must be >= 1");
        }
        if !(self.skin_fraction.is_finite() && self.skin_fraction >= 0.0) {
            return fail("skin_fraction", "must be finite and >= 0");
        }
        if self.rebuild_interval < 1 {
            return fail("rebuild_interval", "must be an integer >= 1");
        }
        if self.skin_fraction == 0.0 && self.rebuild_interval != 1 {
            return fail(
                "rebuild_interval",
                "reusing neighbours without a skin is incorrect",
            );
        }
        for (field, value) in [
            ("fps", self.fps),
            ("density_per_cutoff3", self.density_per_cutoff3),
        ] {
            if !(value.is_finite() && value > 0.0) {
                return fail(field, "must be finite and positive");
            }
        }
        for (field, value) in [
            ("sim_share_of_frame", self.sim_share_of_frame),
            ("sim_share_of_vram", self.sim_share_of_vram),
            (
                "achieved_bandwidth_fraction",
                self.achieved_bandwidth_fraction,
            ),
            ("achieved_flop_fraction", self.achieved_flop_fraction),
            ("neighbour_dram_fraction", self.neighbour_dram_fraction),
        ] {
            if !(value.is_finite() && value > 0.0 && value <= 1.0) {
                return fail(field, "must be in (0, 1]");
            }
        }
        Ok(())
    }
}

#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Budget {
    /// Pairs tested per particle at each neighbour search.
    pub candidates_per_particle: f64,
    pub interactions_per_particle: f64,
    pub bytes_per_particle_substep: f64,
    pub flop_per_particle_substep: f64,
    pub sim_seconds_per_frame: f64,
    pub max_by_capacity: u64,
    pub max_by_bandwidth: u64,
    pub max_by_compute: u64,
}

impl Budget {
    #[must_use]
    pub fn max_particles(&self) -> u64 {
        self.max_by_capacity
            .min(self.max_by_bandwidth)
            .min(self.max_by_compute)
    }

    /// The smallest limit; ties resolve in the order capacity, bandwidth, compute.
    #[must_use]
    pub fn binding_limit(&self) -> Limit {
        [
            (Limit::Capacity, self.max_by_capacity),
            (Limit::Bandwidth, self.max_by_bandwidth),
            (Limit::Compute, self.max_by_compute),
        ]
        .into_iter()
        .fold((Limit::Capacity, u64::MAX), |best, item| {
            if item.1 < best.1 { item } else { best }
        })
        .0
    }
}

pub fn particle_budget(
    spec: &HardwareSpec,
    assumptions: &Assumptions,
) -> Result<Budget, InvalidAssumption> {
    let a = assumptions;
    a.validate()?;
    let cell_volume = (1.0 + CELL_MARGIN).powi(3); // cutoff^3 units
    let mut candidates = 27.0 * cell_volume * a.density_per_cutoff3;
    let interactions = (4.0 / 3.0) * std::f64::consts::PI * a.density_per_cutoff3;
    let mut resident = RESIDENT_BYTES + TABLE_BYTES_MAX;
    let interval = f64::from(a.rebuild_interval);
    let (bytes_step, flop_step) = if a.skin_fraction == 0.0 {
        (
            STREAMED_BYTES + a.neighbour_dram_fraction * candidates * POSITION_BYTES,
            FLOP_PER_CANDIDATE * candidates + FLOP_PER_INTERACTION * interactions,
        )
    } else {
        let grow = (1.0 + a.skin_fraction).powi(3);
        let entries = (4.0 / 3.0) * std::f64::consts::PI * a.density_per_cutoff3 * grow;
        candidates *= grow; // cells sized c + s searched at each rebuild
        resident += entries * LIST_ENTRY_BYTES;
        (
            STREAMED_BYTES - REBUILD_BYTES
                + REBUILD_BYTES / interval
                + entries * LIST_ENTRY_BYTES
                + a.neighbour_dram_fraction * entries * POSITION_BYTES,
            FLOP_PER_CANDIDATE * candidates / interval
                + FLOP_PER_CANDIDATE * entries
                + FLOP_PER_INTERACTION * interactions,
        )
    };
    let sim_seconds = a.sim_share_of_frame / a.fps;
    let steps = f64::from(a.substeps_per_frame);
    let capacity = spec.gpu_memory.value * a.sim_share_of_vram / resident;
    let bandwidth = spec.gpu_memory_bandwidth.value * a.achieved_bandwidth_fraction * sim_seconds
        / (bytes_step * steps);
    let compute =
        spec.gpu_fp32_peak.value * a.achieved_flop_fraction * sim_seconds / (flop_step * steps);
    Ok(Budget {
        candidates_per_particle: candidates,
        interactions_per_particle: interactions,
        bytes_per_particle_substep: bytes_step,
        flop_per_particle_substep: flop_step,
        sim_seconds_per_frame: sim_seconds,
        max_by_capacity: capacity.floor() as u64,
        max_by_bandwidth: bandwidth.floor() as u64,
        max_by_compute: compute.floor() as u64,
    })
}
