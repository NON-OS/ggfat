/-
  There is always a slot to give away. The engine stops with "no MoE cache
  victim" when it finds none, and refuses a pass that picks more experts than
  there are slots. These theorems say the second check makes the first one
  unreachable.
-/
import NonosFormal.Cache

namespace Nonos.Cache

theorem length_le_of_subset {α : Type} [DecidableEq α] : ∀ {a b : List α}, a.Nodup → (∀ x ∈ a, x ∈ b) → a.length ≤ b.length
  | [], _, _, _ => by simp
  | x :: xs, b, hn, hs => by
    have hx : x ∈ b := hs x (by simp)
    have hn' := List.nodup_cons.mp hn
    have := length_le_of_subset (b := b.erase x) hn'.2 (by
      intro y hy
      have ne : y ≠ x := fun e => hn'.1 (e ▸ hy)
      exact (List.mem_erase_of_ne ne).mpr (hs y (by simp [hy])))
    have pos : 0 < b.length := List.length_pos_of_mem hx
    rw [List.length_erase_of_mem hx] at this
    simp only [List.length_cons]; omega

/-- While a picked expert has no slot, and the picks are no more than the slots, some slot is free to give away. -/
theorem a_slot_is_free {n : Nat} {t : Tables} {picks : List Key} (h : Good n t) (room : picks.length ≤ n)
    {k : Key} (hk : k ∈ picks) (missing : t.slotOf k = none) : ∃ s, s < n ∧ free t picks s = true := by
  apply Classical.byContradiction
  intro no
  have full : ∀ s, s < n → ∃ p ∈ picks, t.keyOf s = some p := by
    intro s hs
    have hf : free t picks s ≠ true := fun hf => no ⟨s, hs, hf⟩
    cases e : t.keyOf s with
    | none => simp [free, e] at hf
    | some p => exact ⟨p, by simpa [free, e] using hf, rfl⟩
  have sub : ∀ s ∈ List.range n, s ∈ (picks.erase k).filterMap t.slotOf := by
    intro s hs
    obtain ⟨p, hp, e⟩ := full s (List.mem_range.mp hs)
    have b := h.back s p e
    have ne : p ≠ k := fun q => by rw [q, missing] at b; cases b
    exact List.mem_filterMap.mpr ⟨p, (List.mem_erase_of_ne ne).mpr hp, b⟩
  have l1 := length_le_of_subset List.nodup_range sub
  have l2 := List.length_filterMap_le t.slotOf (picks.erase k)
  have pos : 0 < picks.length := List.length_pos_of_mem hk
  rw [List.length_range] at l1
  rw [List.length_erase_of_mem hk] at l2
  omega

/-- Filling only ever puts the experts of this pass into slots: whoever has one after it was filled or had it before. -/
theorem fill_old {n : Nat} {picks : List Key} {t u : Tables} {fs : List (Key × Nat)} (hf : fill n picks t fs = some u) :
    ∀ k s, u.slotOf k = some s → (k, s) ∈ fs ∨ t.slotOf k = some s := by
  induction fs generalizing t with
  | nil => simp only [fill, Option.some.injEq] at hf; subst hf; exact fun _ _ h => Or.inr h
  | cons f rest ih =>
    obtain ⟨k0, s0⟩ := f
    simp only [fill] at hf
    split at hf
    · intro k s h
      rcases ih hf k s h with x | x
      · exact Or.inl (List.mem_cons_of_mem _ x)
      · simp only [put] at x
        by_cases e : k = k0
        · simp only [e, ite_true, Option.some.injEq] at x; simp [e, x]
        · simp only [e, ite_false] at x
          split at x
          · cases x
          · exact Or.inr x
    · cases hf

end Nonos.Cache
