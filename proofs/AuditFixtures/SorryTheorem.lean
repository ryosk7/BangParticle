import AxiomAudit
-- expect: FAIL
theorem sorry_fixture : (1 : Nat) = 2 := by sorry
#audit_axioms AuditFixtures
