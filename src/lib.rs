//! BangParticle: CPU reference simulation, hardware measurement and evidence tooling.
//!
//! The CPU code here is the exact reference that GPU candidates (selected in #4) must match.
//! It is not the production hot path. Machine-checked proofs of the abstract (real-number)
//! arguments live in `proofs/` (Lean 4 + Mathlib).

pub mod budget;
pub mod fsum;
pub mod hardware;
pub mod json;
pub mod particles;
pub mod probe;
pub mod provenance;
pub mod rng;
pub mod sha256;
pub mod stats;
pub mod verlet_list;
