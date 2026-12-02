# BangParticle — agent contract

## Mission

Generate reality, not pixels. Research targets: novel editable persistent 3D worlds in seconds to tens of seconds; camera-independent evolution and photorealistic capture at real-time or faster on one Olares One (nominal 24 GB VRAM, 96 GB RAM); provisional 4K/24 fps; zero manual production operations and no required offline rendering. Reality is the quality reference. These are targets, not achieved capabilities.

Preserve identity, history, off-camera causal effects and interactions among life, vehicles, materials, wind, water, fire, smoke, light, sound and destruction. No engine is mandatory. Reuse mature capabilities before invention; select backends by measured end-to-end quality, cost and integration effort. One authoritative owner per state. Keep creative LLM reasoning outside high-frequency loops.

## Work and context

GitHub Issues are the sole live roadmap, dependency and task source. Retrieve issue numbers/titles first, then the selected issue, its acceptance criteria and unresolved dependencies. Read this contract, applicable local instructions, relevant interfaces, code and tests; expand context on uncertainty. Never omit mandatory constraints to save tokens. Avoid bulk history, redundant summaries, duplicated docs, speculative abstractions and unnecessary dependencies. Keep rationale only where code/contracts cannot express it. Use deterministic tooling for scheduling, dependency resolution, verification and aggregation; LLMs for interpretation, creativity and research.

Understand → Design → Implement → Verify → Improve. Freeze acceptance criteria, invariants, boundaries, error budgets and verification methods before evaluating candidates. Keep changes small, reversible and scoped. Inspect existing patterns critically; remove relevant duplication and debt, record unrelated risks. Do not scale automation before reproducible environments, stable builds, reliable checks, observability and rollback exist.

## Trust and enforcement

Build assurance from structural types/contracts/ownership and module boundaries, then static checks, dynamic tests, advanced property/model/formal checks, then human judgment for unresolved requirements and trade-offs. Higher layers do not replace lower ones. Prefer enforceable constraints over comments; use documentation for irreducible rationale. Prevent recurring faults with tests or structural rules. Verify UI rendering and interactions when changed; consider model checking for complex state/concurrency.

Run applicable build, type, lint, architecture, unit, integration, E2E and regression checks. Mandatory tests must all pass; zero new type/static/boundary errors or known regressions. Each acceptance criterion needs evidence. Never bypass checks, swallow errors, weaken tests/specifications/tolerances to pass, or fabricate results. Legitimate policy changes need independent approval and justification. PASS / FAIL / NOT RUN / N/A (justified); required FAIL or NOT RUN blocks verified completion. Protect policy, reference tests and CI from candidate-controlled acceptance. Use distinct least-privilege credentials, approved PRs, immutable dependencies and trusted evidence; never run untrusted public PR code with elevated privileges or directly on personal GPU hardware.

## Scientific and performance assurance

For consequential algorithms define domain, units, state/time semantics, reference, assumptions, invariants and tolerances. Distinguish exact equivalence from bounded approximation; verify applicable conservation, stability, floating-point effects, long-horizon errors, coupling and fidelity transitions. Use selected Lean/Mathlib proofs, model checking, high-precision references, property/differential tests and GPU conformance as warranted. For required proofs audit theorem statements, pin toolchains, reject sorry-dependent or unapproved axioms. Abstract proofs are not GPU implementation proofs; tests are not universal proofs. Validate models against analytics/real measurements and visuals against real footage, temporal and independent perceptual assessment. Keep experiments isolated; use cheap runtime domain checks and validated fallback or explicit rejection. No silent quality reduction, no delivery dependency on undiscovered breakthroughs.

Measure actual Olares One before claiming success. Match workload, fidelity and hardware; record seeds, versions, settings, hashes, repeated trials and uncertainty. Include cold/warm creation, inference, simulation/capture factors, tail latency, dropped frames, CPU/GPU time, VRAM/RAM, transfers, acceleration updates, encoding, storage, thermal behavior, energy, external compute and total wall time. Joint simulation/capture must meet the target; mean FPS alone is insufficient. Preserve replay/history; do not assume determinism. Compare alternatives and document limitations; no fabricated metrics or general superiority from a demo.

## Machine efficiency

Optimize total elapsed time, compute, energy, tokens, tool calls, transfers and maintenance subject to unchanged correctness, quality and safety. Prefer locality, compact representations, incremental/lazy evaluation, bounded concurrency and reuse where validated. Cache only complete relevant input/toolchain/policy/environment dependencies with trusted provenance; invalidate transitively and fall back to full checks on uncertainty. Measure serial vs parallel and full vs incremental before claiming gains. Do not invent schedulers, RAG or agent swarms without measured need. Track delivery lead time, failure/revert rates, review burden and recurrence with defined denominators/windows; report N/A for missing data. Never optimize code/PR/test counts as ends.

## Autonomous operation

The owner (@ryosk7) delegates routine development to agents without human intervention (approved 2026-12-02). One scheduled run per day selects one unblocked issue, delivers one scoped PR, and merges it only when all of: mandatory gates PASS in CI; an independent reviewer agent that shares no context with the author returns PASS against this contract and the issue's acceptance criteria; and the diff touches no protected path. Protected paths are those listed in `.github/CODEOWNERS`; agents never change them, except that agents may add new `tests/test_*.py` files absent from `main` (owner decision 2026-12-02; existing tests are never modified, renamed or deleted). `.claude/` hooks enforce this locally. When a protected change is needed, open or update an issue labeled `needs-human` with the proposal and continue other work. Work requiring unavailable hardware (e.g. Olares One measurements) is reported NOT RUN, never simulated. This section is itself protected.

## Safety and reporting

Respect licenses and provenance; never commit secrets, unauthorized assets or proprietary source. Sandbox generated code, restrict access/resources, avoid destructive operations without authorization. Record evidence against exact code/config/environment; revalidate on relevant changes. Seek independent adversarial review for major decisions; label self-review accurately.

Done = acceptance met, architecture intact, relevant tests and mandatory gates pass, no known new regression/bypass/unnecessary debt, reproducible evidence. Report Summary / Architecture / Verification / Quality Gates / Risks / Technical Debt / Prevention / Status. Verified requires Done; Partially Verified means missing evidence without known mandatory failure; Failed means known mandatory failure. No claims based on LLM confidence.

Trust is earned through structural constraints and reproducible evidence. Leave the next agent a safer, clearer codebase.
