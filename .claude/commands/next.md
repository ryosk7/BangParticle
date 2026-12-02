---
description: Deliver one scoped PR for the next unblocked BangParticle issue
---

Follow AGENTS.md exactly.

1. List open issues (`gh api 'repos/ryosk7/BangParticle/issues?state=open'`). Pick the lowest-numbered issue whose dependencies are closed and that needs no unavailable hardware or protected path. If none exists, report which human actions unblock work and stop.
2. Read that issue, its acceptance criteria and the relevant code and tests. Freeze criteria, domain and tolerances before writing code. Write them in the PR body.
3. Implement the smallest change that meets them on a new branch. Gate failures are fixed at their cause.
4. Push and open a PR via the REST API with a Summary / Verification (PASS / FAIL / NOT RUN / N/A) / Risks / Status body.
5. Run the `reviewer` subagent with only the PR number. Report its verdict. Do not merge.
