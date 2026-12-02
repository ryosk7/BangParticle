# BangParticle

Generate reality, not pixels.

Research target: autonomous persistent worlds and real-time or faster photorealistic filming on one Olares One. No engine is mandatory. See [AGENTS.md](AGENTS.md).

## Engineering foundation

Python 3.12 is the initial control-plane language, not a commitment for GPU kernels.
Install uv, then run:

```sh
uv sync --locked
uv run --locked python -m tools.verify
```

The verifier runs independent read-only checks concurrently with bounded parallelism, fails closed on missing tools, timeout or nonzero exit, and writes JSON timing evidence to .verification/results.json. Use --jobs 1 to measure sequential execution. All checks run for every change at this stage. No result caching or path-based skipping until dependency closure is proven.

See [foundation design](docs/ENGINEERING_FOUNDATION.md) for trust boundaries and remaining setup. This is an initial foundation, not a demonstrated physics or rendering system.
