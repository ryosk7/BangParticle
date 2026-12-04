/-
Axiom audit used by `tools/verify.sh lean`.

`#audit_axioms P` checks every constant declared in an imported module whose name starts with
`P`, plus every constant declared in the current file, and fails unless each depends only on
`propext`, `Classical.choice` and `Quot.sound`. It enumerates the environment, so `lemma`,
`private`, attribute-prefixed or indented declarations cannot escape it, and `sorry`
(`sorryAx`) or any user `axiom` fails it.
-/
import Lean

open Lean Elab Command

namespace AxiomAudit

def allowed : List Name := [``propext, ``Classical.choice, ``Quot.sound]

def audit (pfx : Name) : CommandElabM Unit := do
  let env ← getEnv
  let names := env.header.moduleNames
  let imported := env.constants.map₁.toList.filterMap fun (n, _) =>
    match env.getModuleIdxFor? n with
    | some idx => if pfx.isPrefixOf (names[idx.toNat]!) then some n else none
    | none => none
  let local_ := env.constants.map₂.toList.map (·.1)
  let targets := imported ++ local_
  if targets.isEmpty then
    throwError "axiom audit: no declarations found for {pfx}"
  let mut bad : Array MessageData := #[]
  for n in targets do
    let axioms ← liftCoreM (collectAxioms n)
    let disallowed := axioms.filter (fun a => !allowed.contains a)
    if !disallowed.isEmpty then
      bad := bad.push m!"{n}: {disallowed.toList}"
  if !bad.isEmpty then
    throwError "axiom audit: disallowed axiom in {bad.size} declaration(s):\n{MessageData.joinSep bad.toList "\n"}"
  logInfo m!"axiom audit: {targets.length} declaration(s) under {pfx} use only {allowed}"

elab "#audit_axioms " pfx:ident : command => audit pfx.getId

end AxiomAudit
