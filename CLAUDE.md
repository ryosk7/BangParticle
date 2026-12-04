@AGENTS.md

Use /next to advance actionable work autonomously. Use /review <PR> for independent review when warranted. Run `tools/verify.sh` (Rust format, clippy, tests; Lean proofs and axiom audit) before merge; `tools/verify.sh rust` or `tools/verify.sh lean` for one half. No per-edit or Stop hooks; CI is the acceptance gate. Report missing hardware evidence as NOT RUN and continue independent work.
