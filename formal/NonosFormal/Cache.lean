/-
  The expert cache: which expert is in which slot.

  This models the tables of `moe_cache_lru` in the engine's
  src/llama-moe-cache.cpp: `slotOf` is `slot_map` (none is "not cached"),
  `keyOf` is `key_of` (none is an empty slot). A key is a layer and an expert.
  The code chooses a slot to give away by scores and ages. The model takes
  that choice as an argument, so the theorems hold for every rule of choice.
-/
namespace Nonos.Cache

abbrev Key := Nat × Nat

structure Tables where
  slotOf : Key → Option Nat
  keyOf : Nat → Option Key

def start : Tables := { slotOf := fun _ => none, keyOf := fun _ => none }

/-- The two tables say the same, and only about slots there are. -/
structure Good (n : Nat) (t : Tables) : Prop where
  there : ∀ k s, t.slotOf k = some s → t.keyOf s = some k ∧ s < n
  back : ∀ s k, t.keyOf s = some k → t.slotOf k = some s

/-- Give slot `s` to expert `k`: who was in it is no longer cached. -/
def put (t : Tables) (k : Key) (s : Nat) : Tables :=
  { slotOf := fun k' => if k' = k then some s else if t.keyOf s = some k' then none else t.slotOf k'
    keyOf := fun s' => if s' = s then some k else t.keyOf s' }

/-- A slot may be given away if it is empty or its expert is not one this pass picked. -/
def free (t : Tables) (picks : List Key) (s : Nat) : Bool :=
  match t.keyOf s with
  | none => true
  | some k => !picks.contains k

/-- Fill the missing experts one after the other with the chosen slots. None when a choice is not allowed. -/
def fill (n : Nat) (picks : List Key) : Tables → List (Key × Nat) → Option Tables
  | t, [] => some t
  | t, (k, s) :: rest =>
    if s < n ∧ free t picks s = true ∧ k ∈ picks ∧ t.slotOf k = none then fill n picks (put t k s) rest else none

theorem start_good (n : Nat) : Good n start := ⟨by simp [start], by simp [start]⟩

theorem put_good {n : Nat} {t : Tables} {k : Key} {s : Nat} (h : Good n t) (hs : s < n) (hk : t.slotOf k = none) :
    Good n (put t k s) := by
  constructor
  · intro k' s' h'
    simp only [put] at h' ⊢
    by_cases e : k' = k
    · simp only [e, ite_true, Option.some.injEq] at h' ⊢
      subst h'; simp [hs]
    · by_cases o : t.keyOf s = some k'
      · simp [e, o] at h'
      · simp only [e, o, ite_false] at h'
        have := h.there k' s' h'
        have ne : s' ≠ s := fun q => o (q ▸ this.1)
        simp [ne, this]
  · intro s' k' h'
    simp only [put] at h' ⊢
    by_cases e : s' = s
    · simp only [e, ite_true, Option.some.injEq] at h'
      simp [h', e]
    · simp only [e, ite_false] at h'
      have b := h.back s' k' h'
      have nk : k' ≠ k := fun q => by rw [q, hk] at b; cases b
      have no : t.keyOf s ≠ some k' := fun q => e (by
        have := h.back s k' q; rw [b] at this; exact Option.some.inj this)
      simp [nk, no, b]

/-- An expert this pass picked keeps its slot while the others are filled. -/
theorem put_keeps {t : Tables} {picks : List Key} {k p : Key} {s r : Nat}
    (hf : free t picks s = true) (hk : t.slotOf k = none) (hp : p ∈ picks) (hr : t.slotOf p = some r) :
    (put t k s).slotOf p = some r := by
  have nk : p ≠ k := fun q => by rw [q, hk] at hr; cases hr
  have no : t.keyOf s ≠ some p := fun q => by simp [free, q, hp] at hf
  simp [put, nk, no, hr]

/-- `fill` is the loop over the misses. What holds after it, for every choice of slots it allows. -/
theorem fill_spec {n : Nat} {picks : List Key} {t u : Tables} {fs : List (Key × Nat)}
    (h : Good n t) (hf : fill n picks t fs = some u) :
    Good n u ∧ (∀ p ∈ picks, ∀ r, t.slotOf p = some r → u.slotOf p = some r) ∧
      ∀ f ∈ fs, u.slotOf f.1 = some f.2 := by
  induction fs generalizing t with
  | nil => simp only [fill, Option.some.injEq] at hf; subst hf; exact ⟨h, fun _ _ _ x => x, by simp⟩
  | cons f rest ih =>
    obtain ⟨k, s⟩ := f
    simp only [fill] at hf
    split at hf
    · rename_i c
      obtain ⟨hs, hfree, hkp, hk⟩ := c
      obtain ⟨g, keep, all⟩ := ih (put_good h hs hk) hf
      refine ⟨g, fun p hp r hr => keep p hp r (put_keeps hfree hk hp hr), ?_⟩
      intro f' hf'
      rcases List.mem_cons.mp hf' with rfl | h'
      · exact keep k hkp s (by simp [put])
      · exact all f' h'
    · cases hf

/-- A slot holds the expert the table says, after any number of passes: `Good` is kept. -/
theorem fill_good {n : Nat} {picks : List Key} {t u : Tables} {fs : List (Key × Nat)}
    (h : Good n t) (hf : fill n picks t fs = some u) : Good n u := (fill_spec h hf).1

/-- Every expert a pass picked has a slot after it, if each one was there or was filled. -/
theorem picks_are_there {n : Nat} {picks : List Key} {t u : Tables} {fs : List (Key × Nat)}
    (h : Good n t) (hf : fill n picks t fs = some u)
    (cover : ∀ p ∈ picks, t.slotOf p = none → ∃ s, (p, s) ∈ fs) :
    ∀ p ∈ picks, ∃ s, s < n ∧ u.slotOf p = some s ∧ u.keyOf s = some p := by
  intro p hp
  obtain ⟨g, keep, all⟩ := fill_spec h hf
  have : ∃ s, u.slotOf p = some s := by
    cases e : t.slotOf p with
    | some r => exact ⟨r, keep p hp r e⟩
    | none => obtain ⟨s, hs⟩ := cover p hp e; exact ⟨s, all _ hs⟩
  obtain ⟨s, hs⟩ := this
  exact ⟨s, (g.there p s hs).2, hs, (g.there p s hs).1⟩

/-- No two experts share a slot. -/
theorem slots_differ {n : Nat} {t : Tables} (h : Good n t) {a b : Key} {s : Nat}
    (ha : t.slotOf a = some s) (hb : t.slotOf b = some s) : a = b :=
  Option.some.inj ((h.there a s ha).1.symm.trans (h.there b s hb).1)

end Nonos.Cache
