import BangParticle

/-! Printed axioms must be a subset of `propext`, `Classical.choice`, `Quot.sound`;
`tools/verify.sh` rejects anything else (in particular `sorryAx`). -/

#print axioms BangParticle.cell_index_adjacent
#print axioms BangParticle.pair_within_neighbour_cells
#print axioms BangParticle.skin_margin
#print axioms BangParticle.outside_skin_stays_outside
