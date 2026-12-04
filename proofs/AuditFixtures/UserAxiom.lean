import AxiomAudit
-- expect: FAIL
axiom made_up : (0 : Nat) = 1
def uses_axiom : (0 : Nat) = 1 := made_up
#audit_axioms AuditFixtures
