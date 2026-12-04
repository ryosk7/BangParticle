#!/usr/bin/env bash
# Mandatory gate, identical locally and in CI.
#   tools/verify.sh [rust|lean|all]   (default: all)
# rust: format, lint (warnings are errors), tests, all against the pinned toolchain and lock.
# lean: build the proofs and audit that every theorem depends only on the standard axioms.
set -euo pipefail
cd "$(dirname "$0")/.."

rust() {
  cargo fmt --check
  cargo clippy --locked --all-targets -- -D warnings
  cargo test --locked
}

lean() {
  (
    cd proofs
    lake build
    # Every theorem in the library must be listed in CheckAxioms.lean ...
    local missing=0
    while read -r name; do
      if ! grep -qx "#print axioms BangParticle.${name}" CheckAxioms.lean; then
        echo "axiom audit: theorem ${name} is not listed in proofs/CheckAxioms.lean" >&2
        missing=1
      fi
    done < <(grep -rhoE '^theorem [A-Za-z0-9_]+' BangParticle | awk '{print $2}')
    [ "$missing" -eq 0 ]
    # ... and may depend only on propext, Classical.choice and Quot.sound (no sorryAx).
    local out expected allowed total
    out=$(lake env lean CheckAxioms.lean)
    printf '%s\n' "$out"
    expected=$(grep -c '^#print axioms' CheckAxioms.lean)
    allowed=$(printf '%s\n' "$out" | grep -cE "^'[^']+' (depends on axioms: \[((propext|Classical\.choice|Quot\.sound)(, )?)+\]|does not depend on any axioms)$" || true)
    total=$(printf '%s\n' "$out" | grep -c . || true)
    if [ "$allowed" -ne "$expected" ] || [ "$total" -ne "$expected" ]; then
      echo "axiom audit FAILED: ${allowed}/${expected} theorems on allowed axioms, ${total} output lines" >&2
      exit 1
    fi
  )
}

case "${1:-all}" in
  rust) rust ;;
  lean) lean ;;
  all) rust; lean ;;
  *) echo "usage: tools/verify.sh [rust|lean|all]" >&2; exit 2 ;;
esac
echo "verify ${1:-all}: PASS"
