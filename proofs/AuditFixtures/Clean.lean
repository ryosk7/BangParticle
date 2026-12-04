import AxiomAudit
-- expect: PASS
theorem clean_fixture : (1 : Nat) + 1 = 2 := rfl
#audit_axioms AuditFixtures
