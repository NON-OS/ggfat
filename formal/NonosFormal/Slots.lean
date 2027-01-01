/-
  The slots of the expert cache fit in its budget.

  Models the sizing in the constructor of the cache (src/llama-moe-cache.cpp of the engine): the budget is shared among
  groups of layers by the size of their experts, and a group takes slots as long as they fit. `bytes n` is what `n` slots take.
-/
namespace Nonos.Slots

/-- One slot more as long as it fits, at most `more` of them. -/
def grow (bytes : Nat → Nat) (budget : Nat) : Nat → Nat → Nat
  | 0, n => n
  | more + 1, n => if bytes (n + 1) ≤ budget then grow bytes budget more (n + 1) else n

/-- A group that cannot hold the experts of one token gets no slots and no memory. -/
def slots (bytes : Nat → Nat) (budget most used : Nat) : Nat :=
  if grow bytes budget most 0 < used then 0 else grow bytes budget most 0

theorem grow_fits (bytes : Nat → Nat) (budget more n : Nat) :
    (grow bytes budget more n = n ∨ bytes (grow bytes budget more n) ≤ budget) ∧ grow bytes budget more n ≤ n + more := by
  induction more generalizing n with
  | zero => exact ⟨.inl rfl, Nat.le_refl _⟩
  | succ more ih =>
    unfold grow
    split
    · have := ih (n + 1)
      refine ⟨.inr ?_, by omega⟩
      rcases this.1 with h | h
      · rw [h]; assumption
      · exact h
    · exact ⟨.inl rfl, by omega⟩

/-- A group that has slots stays in its budget, and has no more slots than experts. -/
theorem slots_fit (bytes : Nat → Nat) (budget most used : Nat) :
    (slots bytes budget most used = 0 ∨ bytes (slots bytes budget most used) ≤ budget) ∧ slots bytes budget most used ≤ most := by
  have := grow_fits bytes budget most 0
  unfold slots
  split
  · exact ⟨.inl rfl, Nat.zero_le _⟩
  · exact ⟨this.1, by omega⟩

/-- The share of a group: by its part `host` of the experts of its device, and by the part of the device. -/
def share (size split splits host hosts : Nat) : Nat := size * split * host / (splits * hosts)

theorem sum_div (d : Nat) (l : List Nat) : (l.map (· / d)).sum ≤ l.sum / d := by
  rcases Nat.eq_zero_or_pos d with h | hd
  · subst h; induction l <;> simp_all
  · induction l with
    | nil => simp
    | cons a l ih =>
      simp only [List.map_cons, List.sum_cons]
      refine (Nat.le_div_iff_mul_le hd).mpr ?_
      have h1 := Nat.div_mul_le_self a d
      have h2 := (Nat.le_div_iff_mul_le hd).mp ih
      rw [Nat.add_mul]; omega

theorem sum_mul (c : Nat) (l : List Nat) : (l.map (c * ·)).sum = c * l.sum := by
  induction l with
  | nil => simp
  | cons a l ih => simp [ih, Nat.mul_add]

/-- The groups of one device together get no more than the share of the device. -/
theorem groups_fit (size split splits : Nat) (hosts : List Nat) (h : 0 < hosts.sum) :
    (hosts.map fun host => share size split splits host hosts.sum).sum ≤ size * split / splits := by
  have := sum_div (splits * hosts.sum) (hosts.map (size * split * ·))
  rw [sum_mul, Nat.mul_div_mul_right _ _ h, List.map_map] at this
  exact this

/-- The devices together get no more than the whole budget. -/
theorem devices_fit (size : Nat) (splits : List Nat) (h : 0 < splits.sum) :
    (splits.map fun split => size * split / splits.sum).sum ≤ size := by
  have := sum_div splits.sum (splits.map (size * ·))
  rw [sum_mul, Nat.mul_div_cancel _ h, List.map_map] at this
  exact this

end Nonos.Slots
