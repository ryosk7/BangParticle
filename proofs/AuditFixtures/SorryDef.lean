import AxiomAudit
-- expect: FAIL (non-theorem declaration)
def sorry_def : Nat := sorry
#audit_axioms AuditFixtures
