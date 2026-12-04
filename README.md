# BangParticle

Generate reality, not pixels.

Research target: autonomous persistent worlds and real-time or faster photorealistic filming on one Olares One. See [agent contract](AGENTS.md) and [GitHub Issues](https://github.com/ryosk7/BangParticle/issues) for the live roadmap and acceptance criteria.

## Layout

- `src/`: Rust crate. CPU reference simulation (`particles`, `verlet_list`), spec-derived budget, hardware probe and evidence tooling. No third-party crates.
- `src/bin/`: `probe` (read-only host record, M1 #3), `neighbors_benchmark`, `verlet_benchmark` (M3 #5).
- `proofs/`: Lean 4 + Mathlib proofs of the real-number correctness arguments behind the neighbour search. They do not cover floating-point rounding or GPU code. `AxiomAudit.lean` enumerates every declaration and rejects `sorry` or non-standard axioms; `AuditFixtures/` are its regression cases.

## Development

Install [rustup](https://rustup.rs) and [elan](https://github.com/leanprover/elan); the pinned toolchains (`rust-toolchain.toml`, `proofs/lean-toolchain`) are selected automatically.

```sh
(cd proofs && lake exe cache get)   # once: Mathlib build cache
tools/verify.sh                     # format, clippy, tests, proofs, axiom audit
cargo run --release --bin verlet_benchmark
cargo run --release --bin probe -- --samples 30 --require-gpu
```

This is a CPU reference and measurement foundation, not a demonstrated reality engine.
