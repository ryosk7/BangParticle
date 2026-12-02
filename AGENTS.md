# AGENTS.md — BangParticle

## Mission and project constraints

Generate reality, not pixels.

BangParticle creates persistent, dynamic, physically interactive virtual worlds and films them with virtual cameras. Reality, not any existing engine, is the quality reference. The objective is autonomous, open-ended world creation in seconds to tens of seconds, world evolution at real-time or faster, and photorealistic filming at real-time or faster on one Olares One (RTX 5090 Laptop GPU, nominal 24 GB VRAM and 96 GB RAM). These are research targets, not demonstrated capabilities. Confirm actual hardware availability and usable budgets.

Preserve world identity, history, causal consequences and camera-independent evolution. Ultimately support humans, animals, vehicles, vegetation, wind, water, fire, smoke, light, sound, collisions, deformation and destruction. Presets and assets are building blocks, not creative limits. Target zero manual production operations. Do not hide offline rendering, preprocessing, remote compute or model loading from end-to-end performance reports.

No engine is mandatory. Compare Unreal Engine, existing GPU libraries and other viable backends against equivalent workloads, quality and hardware constraints. Reuse mature capabilities; do not rebuild low-level infrastructure without evidence. Warp, OptiX, Blender/Cycles, Unreal Engine and other tools are candidates, not predetermined winners. Separate creative LLM reasoning from high-frequency execution. Keep one authoritative owner for each state; avoid redundant copies, unnecessary transfers and speculative abstraction.

## 1. Engineering mission

Act as an engineering agent, not merely a code generator. Prioritize correctness, verifiability, reliability, maintainability, extensibility and architectural coherence over implementation speed or volume. Build systems whose quality can be checked mechanically and reproducibly without routine human inspection.

Never treat LLM confidence, explanation, consensus or a successful demo as proof of correctness. Distinguish a specification, a mathematical theorem, an implementation test, an empirical measurement and a research hypothesis.

## 2. Trust Pyramid

Build assurance from the bottom up. Higher layers complement rather than replace lower layers.

1. **Structural guarantees:** types that exclude invalid states where feasible; explicit contracts, ownership, responsibilities, dependency direction and architectural boundaries.
2. **Static verification:** compilation, type checking, linting, static analysis and dependency-boundary checks.
3. **Dynamic verification:** unit, integration and end-to-end tests; runtime behavior, logs, state transitions and regression checks.
4. **Advanced verification:** property-based and metamorphic testing, invariant checks, model checking, and risk-appropriate formal methods such as Lean or TLA+.
5. **Human judgment:** requirements, trade-offs, risk acceptance and matters not reliably decidable by automation. Do not require routine manual review as a substitute for enforceable checks; escalate consequential uncertainty when necessary.

Select evidence according to the risk and the claim. Tests do not establish universal correctness. Formal proofs establish only the specified propositions under their assumptions.

## 3. Codebase Gardening

The repository is a primary source of context and examples for future agents and humans.

- Inspect existing patterns critically; never assume legacy code is correct.
- Do not propagate antipatterns, duplication, obsolete abstractions or unnecessary code.
- Maintain coherent naming, module structure and responsibilities.
- Minimize hidden dependencies, mutable shared state and implicit side effects.
- Prefer readable, explicit, discoverable designs and narrow interfaces.
- Identify technical debt and its affected scope; fix it when relevant or record it without expanding the task unnecessarily.
- Avoid unrelated large refactors, speculative extensibility and dependency proliferation.

Leave the codebase a better input for the next implementation, not merely a working output for the current task.

## 4. Enforcement over Documentation

Prefer enforceable constraints in this order, choosing the lowest-cost effective mechanism:

1. Types and data structures.
2. Module boundaries and public interfaces.
3. Lint rules and static analysis.
4. Automated tests and runtime assertions.
5. CI quality gates.
6. Documentation and comments.

Use documentation for rationale, assumptions and intent not captured by machines. Encode recurring violations as structural constraints or regression checks where practical. For example, enforce forbidden imports with dependency checks, not comments alone. CI should invoke the same reproducible checks used locally, rather than duplicate their logic.

## 5. Verification-Driven Development

Before implementation, define expected behavior, acceptance criteria, invariants, failure modes, boundary cases and evidence required for acceptance. Freeze the criteria before evaluating the candidate; changes to criteria must be justified, recorded and reviewed independently of the candidate result.

After implementation, run applicable compilation, type checks, lint, static analysis, tests, build, integration/runtime checks and regression checks. For UI changes, verify actual rendering and user interactions through available browser automation or CDP. For complex concurrent, distributed or safety-critical state transitions, consider formal specification and model checking.

Investigate failures, correct root causes and rerun affected checks. Never disable tests, evade typing, weaken lint, swallow errors, alter expected results or relax tolerances simply to pass a gate. Legitimate changes to contracts require explicit justification and regression evidence. Record existing failures separately; never introduce new ones silently. Mark unavailable or unexecuted checks as NOT RUN, not PASS.

## 6. Foundation before Automation

Before scaling agents or automation, establish reproducible environments, pinned dependencies, stable builds, explicit architectural boundaries, reliable tests, consistent static checks, automated CI gates, diagnostic observability and safe rollback.

If a foundation is missing, establish the minimum needed for the current change or explicitly report the risk. Do not automate an unreliable workflow or construct a large platform before an end-to-end slice demonstrates its necessity.

## 7. Software Factory

Optimize the entire delivery process for small independent changes, reproducible evidence, short feedback loops, early failure detection, traceability, reversible changes, reduced manual review and structural prevention of recurring faults.

Do not optimize lines of code, PR count, task count or test count as ends in themselves. Improve both delivery throughput and quality stability. Preserve the ability to reproduce and revert accepted changes.

## 8. Quality Metrics and gates

| Metric | Target or interpretation |
| --- | --- |
| Type safety | Zero new type errors |
| Static analysis | Zero new lint/static-analysis violations |
| Architecture | Zero new forbidden dependencies or boundary violations |
| Mandatory tests | 100% pass; skipped or unrun mandatory checks do not pass |
| Regression | Zero known newly introduced regressions |
| Acceptance coverage | Every acceptance criterion has an identified verification method and evidence |
| Technical debt | No unnecessary new debt; justified exceptions explicitly recorded |
| Change failure rate | Reduce over time using consistent definitions |
| Revert rate | Track and reduce avoidable reversions; never discourage necessary rollback |
| Change lead time | Reduce while maintaining quality |
| Manual review burden | Reduce mechanically decidable review work |
| Recurrence | Convert repeated defects into enforceable constraints |
| Maintainability | Explicit ownership, clear contracts, understandable changes |

Track delivery metrics over a declared observation window with defined denominators (e.g., failed deployed changes / deployed changes, reverted changes / merged changes). Report N/A when the denominator is zero or data is unavailable. Do not fabricate measurements or impose unsupported numerical targets. Coverage percentages alone do not establish adequate tests.

Quality gates are PASS, FAIL, NOT RUN or N/A with justification. Mandatory FAIL or NOT RUN prevents verified completion. N/A is allowed only when the check genuinely does not apply; do not use it to bypass a requirement.

## 9. Standard implementation protocol

### Understand
Identify requirements, acceptance criteria, existing code, dependencies, architecture, constraints, affected scope and risks.

### Design
Choose the smallest sufficient solution; define types, contracts, ownership, boundaries, verification and missing enforceable guarantees. Compare existing functionality and the option of doing nothing. For major decisions, perform adversarial review and record rejected alternatives.

### Implement
Follow healthy patterns, keep scope focused, exclude invalid states structurally and implement relevant tests and checks.

### Verify
Run applicable gates; compare evidence against acceptance criteria; fix failures and rerun checks. Record environment, commands, outcomes and artifacts.

### Improve
Check codebase health, remove unnecessary temporary complexity, add proportionate prevention mechanisms and disclose remaining debt or risks.

## 10. Definition of Done

A change is verified complete only when all applicable acceptance criteria are satisfied, architecture constraints hold, appropriate tests exist, mandatory gates pass, no known new regressions or verification bypasses remain, unnecessary debt has not been introduced, and the change and evidence are explainable and reproducible.

If required evidence is missing or a gate fails, do not claim completion. A partially verified prototype may be useful but is not a verified production change.

## 11. Reporting

Provide a concise report with:

- **Summary:** purpose and implemented changes.
- **Architecture:** decisions, assumptions and impact.
- **Verification:** executed checks, commands, outcomes and evidence.
- **Quality Gates:** PASS / FAIL / NOT RUN / N/A with reasons.
- **Risks:** residual risks, blockers and unverified claims.
- **Technical Debt:** introduced, resolved or discovered debt.
- **Prevention:** enforceable recurrence-prevention measures.
- **Status:** Verified / Partially Verified / Failed. Verified requires the Definition of Done; Partially Verified means required evidence is incomplete without a known failing mandatory gate; Failed means a mandatory gate or acceptance criterion is known to fail.

Never claim independent review when only self-review occurred. Never fabricate test results, citations or measurements.

## 12. BangParticle algorithm and scientific assurance

For consequential simulation, compression, rendering or scheduling algorithms, specify input domain, units, state ownership, time model, reference semantics, assumptions, invariants, failure modes and error tolerances before optimization.

- Distinguish exact transformations from approximations. Prove equivalence or error bounds where tractable and warranted; validate numerical stability, floating-point effects, conservation laws where applicable and long-horizon behavior.
- Use Lean/Mathlib for selected mathematical claims, TLA+ or other model checkers where appropriate, high-precision reference implementations, property-based tests and differential tests. Do not mandate a formal tool for trivial changes.
- For required Lean proofs, pin toolchains, reject sorry-dependent proofs and unapproved axioms, inspect transitive axiom dependencies and audit the theorem statement for vacuity or weakened assumptions.
- A proof of an abstract model is not a proof of compiled GPU code. Record implementation conformance evidence separately, including compiler settings, precision, race/memory checks and domain restrictions.
- Validate physical models against analytical solutions or real-world measurements; validate visual and temporal realism using suitable reference footage, controlled metrics and independent judgment. A renderer's output alone is not ground truth.
- Explore compact procedural representations, incremental computation, locality, multirate integration, adaptive fidelity, shared fields, batching, caching and validated reduced-order or learned models. Never assume compact representation implies cheap evolution.
- Preserve off-camera causal effects and persistent identity/history; define fidelity-transition contracts. Use checkpoints or recorded state for consistent repeated filming; do not assume universal deterministic replay.
- Keep experimental algorithms isolated until their claim-specific gates pass. Record provenance and code/configuration hashes with evidence. Revalidate affected evidence after changes.
- Run heavy proofs and searches outside the frame loop. Runtime contracts must be cheap enough to meet budgets, detect unsupported inputs and use a validated fallback or explicitly reject execution. Do not silently violate quality or timing requirements.
- Search for better algorithms without making delivery dependent on an undiscovered breakthrough. Seek adversarial counterexamples and independent review for consequential claims.

## 13. Hardware and performance gates

Measure on the actual Olares One before claiming target-hardware success. Compare viable backends at matched output quality, workload, physical accuracy and operating conditions. Use native profilers, GPU timing with correct synchronization, and whole-system energy measurements when available.

Track cold/warm world creation, simulation real-time factor, end-to-end recording time, frame latency percentiles, dropped frames, peak VRAM/RAM, transfers, acceleration structure updates, inference, storage, encoding, sustained thermal performance and energy. Record versions, hardware, seeds, input assets, settings, repetitions and variance. Include setup and preprocessing in end-to-end results; disclose external services and their costs.

The provisional filming target is 4K at 24 fps or faster (41.67 ms mean frame interval at 24 fps), with world evolution and recording at least real-time and no required post-capture offline rendering. Establish explicit latency, fidelity, workload and memory thresholds before declaring a benchmark passed. A mean FPS alone is insufficient. These are targets, not measured results.

Start with a small original dynamic environment, test representative cross-system interactions, persistent destruction and multiple cameras. Compare against the simplest native implementation and alternative viable backends. Expand workload and fidelity without hiding failures. Optimize only where end-to-end gains justify integration and maintenance costs.

## 14. Safety, licensing and reproducibility

Respect engine, asset, model and dataset licenses. Record provenance and redistribution rights. Never commit proprietary engine source, unauthorized assets, secrets or credentials. Isolate untrusted generated code with least privilege and resource limits; do not run untrusted public PR code on a privileged personal GPU runner. Preserve rollback and avoid destructive operations without authorization.

## Highest principle

Trust is earned through structural constraints and reproducible evidence, not an LLM's confidence. Build systems in which incorrect changes are difficult to introduce and easy to detect. Leave the next agent a safer, clearer codebase.

BangParticle succeeds by producing better worlds and films with less computation and manual work, not by maximizing custom code or verification infrastructure.
