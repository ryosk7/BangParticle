@AGENTS.md

Use /next to advance actionable work autonomously. Use /review <PR> for independent review when warranted. Run `uv sync --locked` when the environment or lock changes and `uv run --locked python -m tools.verify` before merge. No per-edit or Stop hooks; CI is the acceptance gate. Report missing hardware evidence as NOT RUN and continue independent work.
