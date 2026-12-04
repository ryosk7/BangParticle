/-
Abstract (real-number) correctness of the neighbour search in `src/particles.rs` and
`src/verlet_list.rs`.

Scope: these are statements over ℝ. They do not cover floating-point rounding (the
`CELL_MARGIN` and `SKIN_SAFETY` slack is a separate pen-and-paper argument checked by tests)
and they are not proofs about the GPU implementation.
-/
module

public import Mathlib

public section

namespace BangParticle

/-- Cell-grid completeness, one axis: coordinates closer than the cell width `w` land in the
same or an adjacent cell, so searching the 27 neighbouring cells misses no pair. -/
theorem cell_index_adjacent {x y w : ℝ} (hw : 0 < w) (h : |x - y| < w) :
    |⌊x / w⌋ - ⌊y / w⌋| ≤ 1 := by
  have h' : |x / w - y / w| < 1 := by
    rw [← sub_div, abs_div, abs_of_pos hw, div_lt_one hw]
    exact h
  obtain ⟨h1, h2⟩ := abs_lt.mp h'
  have hx1 := Int.floor_le (x / w)
  have hx2 := Int.lt_floor_add_one (x / w)
  have hy1 := Int.floor_le (y / w)
  have hy2 := Int.lt_floor_add_one (y / w)
  have a : ((⌊y / w⌋ : ℤ) : ℝ) < ((⌊x / w⌋ + 2 : ℤ) : ℝ) := by push_cast; linarith
  have b : ((⌊x / w⌋ : ℤ) : ℝ) < ((⌊y / w⌋ + 2 : ℤ) : ℝ) := by push_cast; linarith
  have a' := Int.cast_lt.mp a
  have b' := Int.cast_lt.mp b
  rw [abs_le]
  constructor <;> omega

/-- Cell-grid completeness in 3D, matching the code's predicate `dist2(p, q) < c²` with cell
width `w ≥ c`: every axis' cell index differs by at most one. -/
theorem pair_within_neighbour_cells {p q : Fin 3 → ℝ} {c w : ℝ} (hc : 0 < c) (hcw : c ≤ w)
    (hpair : ∑ k, (p k - q k) ^ 2 < c ^ 2) (k : Fin 3) :
    |⌊p k / w⌋ - ⌊q k / w⌋| ≤ 1 := by
  have hk : (p k - q k) ^ 2 ≤ ∑ j, (p j - q j) ^ 2 :=
    Finset.single_le_sum (f := fun j => (p j - q j) ^ 2) (fun j _ => sq_nonneg _)
      (Finset.mem_univ k)
  have habs : |p k - q k| < c := abs_lt_of_sq_lt_sq (lt_of_le_of_lt hk hpair) hc.le
  exact cell_index_adjacent (lt_of_lt_of_le hc hcw) (lt_of_lt_of_le habs hcw)

/-- Verlet-skin margin: if both particles moved less than `s/2` since the candidate list was
built (positions `rᵢ`, `rⱼ`) and are now closer than `c`, they were closer than `c + s` at
the build, so the pair is in the candidate list. -/
theorem skin_margin {E : Type*} [SeminormedAddCommGroup E] {pᵢ pⱼ rᵢ rⱼ : E} {c s : ℝ}
    (hi : ‖pᵢ - rᵢ‖ < s / 2) (hj : ‖pⱼ - rⱼ‖ < s / 2) (hnow : ‖pᵢ - pⱼ‖ < c) :
    ‖rᵢ - rⱼ‖ < c + s := by
  have hsplit : rᵢ - rⱼ = (rᵢ - pᵢ) + (pᵢ - pⱼ) + (pⱼ - rⱼ) := by abel
  have hrev : ‖rᵢ - pᵢ‖ = ‖pᵢ - rᵢ‖ := norm_sub_rev _ _
  calc ‖rᵢ - rⱼ‖ = ‖(rᵢ - pᵢ) + (pᵢ - pⱼ) + (pⱼ - rⱼ)‖ := by rw [hsplit]
    _ ≤ ‖rᵢ - pᵢ‖ + ‖pᵢ - pⱼ‖ + ‖pⱼ - rⱼ‖ := norm_add₃_le
    _ < c + s := by linarith

/-- Contrapositive used by the cache: a pair outside `c + s` at the build stays outside `c`
until some particle has moved at least `s/2`, so reusing the list misses no interaction. -/
theorem outside_skin_stays_outside {E : Type*} [SeminormedAddCommGroup E]
    {pᵢ pⱼ rᵢ rⱼ : E} {c s : ℝ} (hbuild : c + s ≤ ‖rᵢ - rⱼ‖)
    (hi : ‖pᵢ - rᵢ‖ < s / 2) (hj : ‖pⱼ - rⱼ‖ < s / 2) : c ≤ ‖pᵢ - pⱼ‖ := by
  by_contra hlt
  exact absurd (skin_margin hi hj (lt_of_not_ge hlt)) (not_lt.mpr hbuild)

end BangParticle

end
