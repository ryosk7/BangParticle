import AxiomAudit
-- expect: FAIL (private, attribute-prefixed, indented)
  @[simp] private theorem hidden_fixture : (3 : Nat) = 4 := by sorry
#audit_axioms AuditFixtures
