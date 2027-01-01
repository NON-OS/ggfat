/-
  Split work is the same work: each picked expert is computed exactly once.

  Pass A looks up the experts that were cached when the pass began, pass B the
  ones that were read in for it. Each pass computes what it has no slot for as
  zero, and the results are added.
-/
import NonosFormal.CacheReads

namespace Nonos.Cache

/-- The slot pass A uses for a pick: where it was before the pass. -/
def passA (t : Tables) (p : Key) : Option Nat := t.slotOf p

/-- The slot pass B uses: where the pick was read into, and none for the ones pass A has. -/
def passB (fs : List (Key × Nat)) (p : Key) : Option Nat := (fs.find? (fun f => f.1 == p)).map (·.2)

theorem fill_missing {n : Nat} {picks : List Key} {t u : Tables} {fs : List (Key × Nat)}
    (hf : fill n picks t fs = some u) : ∀ f ∈ fs, t.slotOf f.1 = none := pass_a_reads_right.fill_missing hf

/-- EXACTLY ONCE. Every pick has a slot in one of the two passes and none in the other, and it is the slot the
    table gives it. So no expert is left out and none is added twice, for every choice of slots. -/
theorem split_is_exactly_once {n : Nat} {picks : List Key} {t u : Tables} {fs : List (Key × Nat)}
    (h : Good n t) (hf : fill n picks t fs = some u)
    (cover : ∀ p ∈ picks, t.slotOf p = none → ∃ s, (p, s) ∈ fs) {p : Key} (hp : p ∈ picks) :
    ∃ s, u.slotOf p = some s ∧
      ((passA t p = some s ∧ passB fs p = none) ∨ (passA t p = none ∧ passB fs p = some s)) := by
  obtain ⟨_, keep, all⟩ := fill_spec h hf
  cases e : t.slotOf p with
  | some s =>
    refine ⟨s, keep p hp s e, Or.inl ⟨e, ?_⟩⟩
    have : fs.find? (fun f => f.1 == p) = none := by
      rw [List.find?_eq_none]
      intro f hfm q
      have m := fill_missing hf f hfm
      rw [eq_of_beq q, e] at m; cases m
    simp [passB, this]
  | none =>
    obtain ⟨s, hs⟩ := cover p hp e
    cases q : fs.find? (fun f => f.1 == p) with
    | none => exact absurd (List.find?_eq_none.mp q _ hs) (by simp)
    | some f =>
      have hk : f.1 = p := by simpa using List.find?_some q
      have hu := all f (List.mem_of_find?_eq_some q)
      rw [hk] at hu
      exact ⟨f.2, hu, Or.inr ⟨e, by simp [passB, q]⟩⟩

/-- The same as a sum. With `out s` the result computed from slot `s` and zero for no slot, the two passes add up to
    the result of the whole cache. This is for numbers that add exactly; `zero` has to be neutral, nothing else. -/
theorem split_sum {α : Type} (add : α → α → α) (zero : α) (hr : ∀ a, add a zero = a) (hl : ∀ a, add zero a = a)
    (out : Nat → α) {n : Nat} {picks : List Key} {t u : Tables} {fs : List (Key × Nat)}
    (h : Good n t) (hf : fill n picks t fs = some u)
    (cover : ∀ p ∈ picks, t.slotOf p = none → ∃ s, (p, s) ∈ fs) {p : Key} (hp : p ∈ picks) :
    add (((passA t p).map out).getD zero) (((passB fs p).map out).getD zero) = ((u.slotOf p).map out).getD zero := by
  obtain ⟨s, hu, ⟨a, b⟩ | ⟨a, b⟩⟩ := split_is_exactly_once h hf cover hp
  · simp [a, b, hu, hr]
  · simp [a, b, hu, hl]

end Nonos.Cache
