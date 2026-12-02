# BangParticle — Evidence-gated roadmap

## North star

Create novel persistent worlds in seconds to tens of seconds; evolve them independently of cameras at real-time or faster; capture photorealistic video at real-time or faster on one Olares One, without required offline rendering or manual production operations. Reality is the reference. 4K/24 fps is a provisional output target, not a demonstrated capability. No engine is mandatory. Preserve the full end-to-end cost accounting defined in AGENTS.md.

## Execution model

Use exit criteria, not invented delivery dates. Maintain small independent changes and one active integration baseline. Research may proceed in parallel with implementation only within validated interfaces and resource budgets. A failed experiment is useful evidence, not a completed production capability. Do not require an undiscovered algorithm to deliver a baseline. Each milestone has explicit artifacts, acceptance tests, and unresolved risks. Revisit architecture when evidence changes.

## Milestones

| ID | Milestone | Dependencies | Exit evidence |
|---|---|---|---|
| M0 | Engineering foundation | none | Locked environment, lint/format/types/tests passing, negative gate tests, protected main, independently reviewed verifier and immutable CI dependencies |
| M1 | Target hardware and measurement | M0 | Olares One device/driver/runtime inventory, isolated GPU execution, reproducible cold/warm timing, memory and sustained load measurements |
| M2 | Rendering and execution feasibility | M1 | Comparable dynamic scene on viable native engine and lightweight GPU candidates; measured quality, frame latency, memory, energy and integration cost; backend decision record |
| M3 | Verified computational primitive | M0; GPU evidence requires M1 | Concrete exact or bounded-error optimization, reference implementation, appropriate formal proof, numerical and GPU conformance tests, measured improvement or recorded rejection |
| M4 | Autonomous world-to-camera slice | M2 | From a novel prompt, generate editable 3D environment, evolve state, observe and record on target machine without manual editor operations; full timing and quality evidence |
| M5 | Persistent interacting world | M3, M4 | Human/animal/vehicle/environment behaviors, representative bidirectional couplings, persistent destruction, off-camera effects and consistent multi-camera capture; explicit domains and fidelity limits |
| M6 | Adaptive reality optimization | M5 | Measured Pareto improvements from selected representations, error-controlled updates, scheduling and light-transport reuse; validated fallback and no silent quality regression |
| M7 | Autonomous real-time filmmaking | M6 | Multiple novel held-out scenarios meeting frozen creation/filming latency, sustained frame delivery, memory, physical and perceptual quality budgets on one machine |
| M8 | Generalization and continuous research | M7 | Broader held-out environments and phenomena; reproducible agent research loop that rejects invalid candidates; ongoing regressions and resource tracking |

M3 starts as a small CPU/reference/proof experiment while hardware and backend discovery proceeds. M4 should begin with the simplest viable baseline; do not wait for every research hypothesis or implement every backend. The milestones are evidence thresholds, not a promise that universal physical realism is achievable.

## M0 immediate critical path

- Resolve the missing dependency lock in PR #1 and commit it.
- Pin third-party CI actions to reviewed immutable SHAs.
- Run all required checks and inspect failures; test negative cases, including missing or failed checks.
- Configure main protection and separate agent credentials; require trusted status checks and independent approval for changes to verification policy. Verify rejection behavior rather than relying on CODEOWNERS alone.
- Record baseline serial vs bounded-parallel verification times and resource use; no performance claim until measured.
- Merge only when mandatory acceptance gates pass. An unavailable independent reviewer or administrative permission remains a blocker, not a reason to bypass gates.

## M1 measurement contract

Record hardware, usable VRAM/RAM, driver, CUDA/OptiX/Vulkan compatibility where relevant, operating conditions, seeds, code/configuration hashes, warmup, repetitions, uncertainty and tool versions. Measure host wall time, synchronized GPU time, peak memory, transfers, power/energy where available, thermal throttling and failures. Separate cold setup, creation, simulation, capture and encoding, but also report total wall time. Never expose personal data or privileged credentials to untrusted public PR workloads.

## M2 backend experiment

Compare existing Unreal capabilities with a lightweight GPU path (e.g. Warp/OptiX integration if compatible), and use an offline reference renderer only for validation when helpful. Confirm licensing and platform support before selection. Match scene semantics, motion, camera, output resolution and quality criteria; report differences that prevent fair comparison. Select one integration path based on measured quality, speed, memory and engineering effort; avoid a universal abstraction or multiple maintained backends before need is demonstrated.

## M3 first research experiment

Choose a small state-update problem with an exact analytical or high-precision reference and a known locality/structure opportunity. Freeze input domain, invariant, error tolerance and performance threshold before comparison. Demonstrate proof/reference/GPU evidence linkage; distinguish formal model proof from floating-point implementation tests. Test adversarial inputs and fallback. Reject candidates whose measured total cost or quality is worse. Reuse verification tooling for subsequent algorithms.

## M4–M7 acceptance contract

Freeze workload families, held-out prompts, world scale, camera trajectories, physics observables, perceptual quality and temporal thresholds before evaluating candidates. The provisional capture target is 4K/24 fps: 41.67 ms average frame interval, with bounded tail latency and no unacceptable dropped frames. Simulation real-time factor and capture real-time factor must each be at least one for the target workload; measure joint execution rather than inferring it from separate tests. Report creation time, end-to-end time, storage and all external compute; the target is one local machine. Do not claim general reality fidelity from isolated tests.

## Continuous machine-efficiency track

- E0 (M0): single locked setup, bounded concurrency, dependency caches, cancel obsolete work, baseline wall/CPU time and failure feedback latency.
- E1 (M1–M3): machine-readable evidence and deterministic gate selection; measure agent input/output tokens, tool calls, verification CPU/GPU time and resource peaks where observable.
- E2 (M3–M5): dependency-aware incremental checks only with demonstrated sound invalidation and full fallback; reuse proof/build artifacts keyed by complete inputs and trusted provenance. Never cache a PASS merely by filename or commit label.
- E3 (M5–M8): profile search and verification pipelines; schedule by dependencies, measured cost and resource limits; eliminate duplicate computations and redundant LLM decisions; periodically compare against full verification.
- Optimize both elapsed time and total compute/energy, subject to unchanged quality and safety. No speculative scheduler, evidence registry service or agent swarm before measured need.

## Progress and governance

At roadmap creation, PR #1 is open in draft and its observed CI run failed; M0 is not complete. See PR #1 and Actions run 46852518573. Investigate the actual failed job before assigning cause. Remaining milestones are planned, not implemented. Hardware access and independent review remain unconfirmed. Track tasks through GitHub issues only when actionable; maintain this roadmap as the milestone dependency and acceptance reference, not a duplicate task database.
