/-
  The highest speed a computer can write at.

  A pass has to bring every weight it computes with out of the memory, and every missing expert from the SSD. So it takes at
  least those bytes divided by the speed of the memory or the SSD, whatever the engine does. Numbers are whole: bytes, bytes a
  second, microseconds, and speeds in thousandths of a token a second.
-/
import NonosFormal.Guess

namespace Nonos.Limits

structure Pass where
  time : Nat      -- microseconds
  bytes : Nat     -- what it moved, out of the memory or from the SSD
  kept : Nat      -- tokens of the answer that came out of it

/-- THE ASSUMPTION. Nothing moves faster than `speed` bytes a second. -/
def Possible (speed : Nat) (p : Pass) : Prop := p.bytes * 1000000 ≤ speed * p.time

def time (ps : List Pass) : Nat := (ps.map (·.time)).sum
def moved (ps : List Pass) : Nat := (ps.map (·.bytes)).sum
def kept (ps : List Pass) : Nat := (ps.map (·.kept)).sum

/-- What a stopwatch says, in thousandths of a token a second. -/
def measured (ps : List Pass) : Nat := kept ps * (1000 * 1000000) / time ps

/-- The limit for `tokens` that took `bytes` in all. -/
def limit (speed bytes tokens : Nat) : Nat := 1000 * tokens * speed / bytes

theorem moved_possible {speed : Nat} {ps : List Pass} (h : ∀ p ∈ ps, Possible speed p) :
    moved ps * 1000000 ≤ speed * time ps := by
  induction ps with
  | nil => exact Nat.le_of_eq (Nat.zero_mul _)
  | cons p ps ih =>
    have h1 : p.bytes * 1000000 ≤ speed * p.time := h p List.mem_cons_self
    have h2 := ih fun q hq => h q (List.mem_cons_of_mem _ hq)
    calc moved (p :: ps) * 1000000 = p.bytes * 1000000 + moved ps * 1000000 := Nat.add_mul _ _ _
      _ ≤ speed * p.time + speed * time ps := Nat.add_le_add h1 h2
      _ = speed * time (p :: ps) := (Nat.mul_add _ _ _).symm

/-- NO ANSWER IS FASTER THAN ITS BYTES. `least` is anything the answer moved at the very least. -/
theorem never_faster {speed least : Nat} {ps : List Pass} (h : ∀ p ∈ ps, Possible speed p) (hl : least ≤ moved ps)
    (pos : 0 < least) : measured ps ≤ limit speed least (kept ps) := by
  unfold limit
  rw [Nat.le_div_iff_mul_le pos]
  have a : measured ps * time ps ≤ kept ps * (1000 * 1000000) := Nat.div_mul_le_self _ _
  have b : least * 1000000 ≤ speed * time ps := Nat.le_trans (Nat.mul_le_mul_right _ hl) (moved_possible h)
  have c := Nat.mul_le_mul_left (measured ps) b
  have d := Nat.mul_le_mul_left speed a
  have e : measured ps * (speed * time ps) = speed * (measured ps * time ps) := by ac_rfl
  have f : measured ps * (least * 1000000) = measured ps * least * 1000000 := by ac_rfl
  have g : speed * (kept ps * (1000 * 1000000)) = 1000 * kept ps * speed * 1000000 := by ac_rfl
  omega

theorem moved_least {least : Nat} {ps : List Pass} (h : ∀ p ∈ ps, least ≤ p.bytes) : ps.length * least ≤ moved ps := by
  induction ps with
  | nil => simp
  | cons p ps ih =>
    have h1 := h p (by simp)
    have h2 := ih fun q hq => h q (by simp [hq])
    simp only [moved, List.map_cons, List.sum_cons, List.length_cons, Nat.add_mul] at *
    omega

/-- WITH GUESSES: every pass moves the weights once, however many tokens come out of it. -/
theorem passes_limit {speed weights : Nat} {ps : List Pass} (h : ∀ p ∈ ps, Possible speed p) (hw : ∀ p ∈ ps, weights ≤ p.bytes)
    (pos : 0 < ps.length * weights) : measured ps ≤ limit speed (ps.length * weights) (kept ps) :=
  never_faster h (moved_least hw) pos

/-- Before anything is measured: with at most `n` guesses a pass, `n + 1` tokens a pass are the most (`accept_length_le`). -/
theorem guesses_limit {speed weights n : Nat} {ps : List Pass} (h : ∀ p ∈ ps, Possible speed p) (hw : ∀ p ∈ ps, weights ≤ p.bytes)
    (hk : ∀ p ∈ ps, ∃ pick eog draft, draft.length ≤ n ∧ p.kept = (Guess.accept pick eog draft).length)
    (pos : 0 < weights) : measured ps ≤ limit speed weights (n + 1) := by
  cases ps with
  | nil => simp [measured, kept]
  | cons p ps =>
    have len : 0 < (p :: ps).length := by simp
    refine Nat.le_trans (passes_limit h hw (Nat.mul_pos len pos)) ?_
    have hn : kept (p :: ps) ≤ (p :: ps).length * (n + 1) := by
      generalize p :: ps = qs at hk
      induction qs with
      | nil => simp [kept]
      | cons q qs ih =>
        obtain ⟨pick, eog, draft, hd, e⟩ := hk q (by simp)
        have h1 := Guess.accept_length_le pick eog draft
        have h2 := ih fun r hr => hk r (by simp [hr])
        have e3 : (qs.length + 1) * (n + 1) = qs.length * (n + 1) + (n + 1) := Nat.succ_mul _ _
        simp only [kept, List.map_cons, List.sum_cons, List.length_cons] at *
        omega
    unfold limit
    generalize (p :: ps).length = k at *
    rw [Nat.div_le_iff_le_mul_add_pred (Nat.mul_pos len pos)]
    have b := Nat.lt_div_mul_add pos (a := 1000 * (n + 1) * speed)
    have c : 1000 * kept (p :: ps) * speed ≤ k * (1000 * (n + 1) * speed) := by
      have := Nat.mul_le_mul_left 1000 (Nat.mul_le_mul_right speed hn)
      calc _ = 1000 * (kept (p :: ps) * speed) := by ac_rfl
        _ ≤ _ := this
        _ = _ := by ac_rfl
    have d : 1000 * (n + 1) * speed ≤ 1000 * (n + 1) * speed / weights * weights + (weights - 1) := by omega
    have e := Nat.mul_le_mul_left k d
    have f : k * (weights - 1) ≤ k * weights - 1 := by rw [Nat.mul_sub]; omega
    have g : k * (1000 * (n + 1) * speed / weights * weights + (weights - 1))
        = k * weights * (1000 * (n + 1) * speed / weights) + k * (weights - 1) := by rw [Nat.mul_add]; congr 1; ac_rfl
    omega

/-- The limit for the case line `L speed bytes tokens`. -/
def eval (speed bytes tokens : String) : Option String := do
  pure (toString (limit (← speed.toNat?) (← bytes.toNat?) (← tokens.toNat?)))

end Nonos.Limits
