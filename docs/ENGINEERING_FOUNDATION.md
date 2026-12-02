# Engineering Foundation — bootstrap

## Acceptance

All lint, format, strict type and test checks must pass on the candidate.
Negative tests exercise failed commands, missing commands, timeout and missing
or duplicated gate results. The bootstrap PR is not verified until CI passes
and an independent owner reviews the verification definitions.

## Machine efficiency

Optimize feedback wall time and total compute separately, not just parallelism.
Run independent read-only checks with bounded concurrency and one dependency
installation. Cache downloaded dependencies, not PASS verdicts. Cancel obsolete
CI runs for the same ref. Record wall and per-check duration; compare --jobs 1
and --jobs 4 using repeated equivalent runs before claiming speedup.

Do not skip gates based on paths yet. Future incremental execution requires
trusted dependency closure, policy/toolchain/input hashes, invalidation for
transitive changes and full checks on unknown changes. Heavy formal/GPU checks
will be introduced with actual algorithms; risk-based selection must be
determined outside candidate-controlled code. Prefer standard tools over a
custom scheduler until profiling demonstrates need.

## Trust boundary

GitHub Actions is a bootstrap verifier, NOT an independent trusted attestation
service. Candidate PRs can change workflow or tests. CODEOWNERS alone does not
enforce review. The owner must configure a main ruleset requiring pull requests,
independent code-owner review for protected files, required Quality / verify
check, current base validation, no force pushes/deletions and no agent bypass.
Use distinct least-privilege agent credentials; an owner token cannot enforce
separation. Pin third-party actions to reviewed immutable SHAs before treating
the pipeline as a trusted acceptance authority. Protect reference tests and
specifications as they are added. Never use pull_request_target to execute
untrusted PR code with elevated permissions.

Do not connect a public PR runner directly to Olares One. Future GPU evidence
must come from an isolated approved candidate execution and a trusted external
collector. Local JSON is diagnostic evidence only, not a signed acceptance
certificate. No formal or GPU gates exist yet.

## Next gates

Introduce import-boundary checks when real module boundaries exist; add
property tests and Lean proof audit for the first mathematical algorithm;
then isolated hardware benchmarks. Do not build speculative abstractions.
