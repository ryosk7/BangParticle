# BangParticle

Generate reality, not pixels.

Research target: autonomous persistent worlds and real-time or faster photorealistic filming on one Olares One. See [agent contract](AGENTS.md) and [GitHub Issues](https://github.com/ryosk7/BangParticle/issues) for the live roadmap and acceptance criteria.

## Development

Install uv 0.8.22 (the version CI pins) and use Python 3.12.

```sh
uv sync --locked
uv run --locked python -m tools.verify
```

Use `--jobs 1` for sequential verification. Diagnostic timing evidence: `.verification/results.json`. All checks run for every change until safe incremental verification is established. This is a bootstrap, not a demonstrated reality engine.
