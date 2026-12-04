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
    # Every declaration under BangParticle (enumerated from the Lean environment, not grepped)
    # may depend only on propext, Classical.choice and Quot.sound; sorry or any axiom fails.
    lake env lean CheckAxioms.lean
    # Regression fixtures for the audit itself: "-- expect: PASS" must pass, "-- expect: FAIL"
    # must fail with the audit error (not with some unrelated error).
    local fixture expect out status failed=0
    for fixture in AuditFixtures/*.lean; do
      expect=$(grep -oE -- "-- expect: (PASS|FAIL)" "$fixture" | awk '{print $3}')
      set +e
      out=$(lake env lean "$fixture" 2>&1)
      status=$?
      set -e
      if [ "$expect" = PASS ] && [ "$status" -eq 0 ]; then
        echo "audit fixture $fixture: PASS as expected"
      elif [ "$expect" = FAIL ] && [ "$status" -ne 0 ] && grep -q "axiom audit: disallowed axiom" <<<"$out"; then
        echo "audit fixture $fixture: rejected as expected"
      else
        echo "audit fixture $fixture: expected ${expect:-<missing expect line>}, got exit $status" >&2
        printf '%s\n' "$out" >&2
        failed=1
      fi
    done
    [ "$failed" -eq 0 ]
  )
}

case "${1:-all}" in
  rust) rust ;;
  lean) lean ;;
  all) rust; lean ;;
  *) echo "usage: tools/verify.sh [rust|lean|all]" >&2; exit 2 ;;
esac
echo "verify ${1:-all}: PASS"
