@AGENTS.md

## Claude Code workflow

- Gates: `uv run --locked python -m tools.verify` (the Stop hook runs it for you before finishing).
- `/next`: select one unblocked issue and deliver one scoped PR. `/review <PR>`: independent review.
- Hooks in `.claude/settings.json` enforce protected paths and block bypasses; a block is a policy
  signal, never something to work around. Hardware-dependent evidence is NOT RUN, never simulated.
