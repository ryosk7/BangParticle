# AGENTS.md — BangParticle

## Mission

Generate reality, not pixels.

BangParticle is an AI-native system for creating persistent, dynamic, physically interactive virtual worlds and filming them with virtual cameras. Its primary deliverables are high-quality editable 3D worlds and cinematic footage, not games, isolated effects, or directly synthesized video frames.

The long-term ambition is to reproduce the observable behavior of reality with radically efficient computation. Treat universal physical fidelity as a research objective, not an achieved capability or a guaranteed result.

## Non-negotiable principles

- World first: create the world before filming it. The world must evolve independently of any particular camera.
- Open-ended creation: an LLM must be able to invent novel environments, objects, materials, relationships, behaviors and events. Presets and existing assets are reusable building blocks, not limits on creativity.
- Living world: people, vehicles, animals, vegetation, wind, water, fire, smoke, light, sound, collisions, deformation and destruction must ultimately coexist and interact causally.
- Persistence: preserve identity, state, history and consequences across time, camera changes, streaming and fidelity changes.
- Autonomous production: target zero manual editor or GUI operations during world creation, simulation, filming and export.
- Quality first, efficiency always: minimize end-to-end computational and production cost subject to explicit visual, physical and temporal quality requirements.
- Reuse before invention: use mature high-level systems instead of rebuilding renderers, physics solvers, asset pipelines or animation systems without evidence of necessity.

## Architecture policy

Start with Unreal Engine as the primary world execution, rendering and virtual production backend. Reuse its native capabilities wherever suitable: PCG, Geometry Script, Nanite, Lumen, Chaos, Niagara, Mass, StateTree, animation, MetaHuman, World Partition, Sequencer and Movie Render Pipeline. Verify availability, limitations, compatibility and licensing for the selected engine version.

Prefer existing APIs, automation scripts and small plugins over engine modifications. Use Python for orchestration where appropriate and native C++ only where runtime integration or measured performance requires it. Do not assume editor-only Python APIs are available in packaged runtime builds.

Keep semantic world intent, simulation state and camera/shot descriptions logically distinct. Do not create a second authoritative copy of the entire world merely to achieve engine independence. Define state ownership, units, coordinate conventions, time synchronization and data exchange at actual integration boundaries.

Separate the LLM's creative planning, tool use and visual critique from the high-frequency simulation loop. Use lightweight behavioral systems, procedural rules and native solvers for routine execution. Permit novel generated rules and isolated extension code when existing capabilities are insufficient.

Unreal Engine is a starting point, not an immutable architectural constraint. Escalate from configuration to high-level API, plugin, targeted native modification, and only then external solver or engine replacement when evidence warrants it. Do not fork the engine or introduce a second runtime speculatively.

Do not mandate Lean, Rust, a custom DSL, a custom compiler, an independent ECS, a new renderer or a universal physics solver. Introduce them only to solve a demonstrated problem with a justified cost-benefit analysis.

## Simulation and algorithm research

Investigate compact procedural representations, spatial and temporal locality, incremental computation, event-driven updates, multirate integration, adaptive fidelity, shared fields, batching, instancing, caching, reduced-order models and validated learned surrogates.

Never equate a compact description with cheap execution. Account for state reconstruction, memory, synchronization, transfers, preprocessing and rendering costs. Do not discard off-camera causal influences. Fidelity transitions must preserve relevant state, identity, history and physical constraints within declared tolerances.

Use established physical models and trustworthy material data. Couple solvers through explicit state and interaction contracts only as needed; avoid a speculative universal abstraction. Validate applicable conservation laws, numerical stability, error bounds and cross-system interactions. A visually convincing effect is not automatically a physically valid simulation.

Search for better algorithms continuously, but do not make delivery depend on an undiscovered breakthrough. Keep research candidates isolated from production until validated. Prefer exact improvements where practical; use error-controlled approximations and perceptual optimizations with explicitly stated limits. Reject optimizations that silently reduce required quality.

## Autonomous cinematography

Treat camera placement, lenses, focus, exposure, motion, staging, lighting, shot selection and editing as controllable production decisions. Use rendered previews and structured spatial observations to evaluate and refine the world.

Support multiple cameras and repeated filming of the same evolving world. Use simulation caches, checkpoints or recorded state where appropriate; do not assume all engine subsystems are deterministic or replayable. Do not silently alter world history between shots.

Use inexpensive previews before expensive final rendering. Select rendering quality according to the output requirements, not a fixed assumption that path tracing is always necessary. Preserve reusable world assets and sequences.

## Engineering workflow

1. Identify the user objective and define a measurable acceptance criterion.
2. Inspect existing code, documentation, dependencies and relevant prior art before designing new infrastructure.
3. Compare the simplest viable alternatives, including doing nothing and reusing native functionality.
4. Implement the smallest end-to-end vertical slice that tests the important assumption.
5. Run relevant tests and benchmarks; record failures, limitations and missing evidence.
6. Perform an adversarial review before major architectural changes. Seek genuinely independent review when available; otherwise label it self-review.
7. Keep changes focused, reproducible and reversible. Document significant decisions and rejected alternatives.

Avoid premature abstraction, speculative scalability infrastructure, unnecessary dependencies and unrelated refactoring. Do not invent APIs, citations, test outcomes or performance results. Verify current external claims against primary sources.

## Evaluation and acceptance

Benchmark against a native Unreal baseline on equivalent hardware, workloads and output quality. Record engine version, hardware, settings, seeds, workload, repeated measurements and test methodology.

Track end-to-end generation time, simulation throughput, CPU/GPU time, RAM/VRAM, asset loading, model inference cost, final render time, storage and manual intervention count. Use Unreal Insights and suitable native profilers where available. Evaluate visual quality, spatial consistency, temporal continuity, physical behavior and cross-system causality separately.

Report trade-offs and regressions, not only improvements. Distinguish theoretical complexity, estimated performance and measured performance. Do not claim general superiority from a single demonstration.

Initial vertical slice: autonomously create a small original street or natural environment containing people, vehicles, animals and dynamic environmental effects. Demonstrate continuous world evolution, representative cross-system interactions, a persistent destructive state change, and multiple camera shots of the same world. Expand the range and fidelity of phenomena after establishing this baseline. Hardware and numerical targets remain provisional until measured.

## Safety, licensing and reproducibility

Respect engine, asset, model and dataset licenses; public source access is not equivalent to open-source redistribution permission. Record asset provenance and applicable restrictions. Do not commit proprietary engine source, unlicensed assets, credentials or secrets.

Run untrusted generated code in an appropriately restricted environment. Validate tool inputs, constrain filesystem/network access and resource budgets, and avoid destructive operations without authorization. Pin dependencies and engine versions once selected, and provide reproducible CLI workflows where feasible.

## Reporting

Clearly distinguish implemented, tested, proposed and unknown capabilities. State blockers and assumptions. Never present a simulated review as independent review or claim a test was executed when it was not.

The project succeeds by producing better worlds and films with less computation and less manual work, not by maximizing the amount of custom engine code.
