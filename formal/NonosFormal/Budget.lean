/-
  The expert cache lends its memory to a long prompt and gets it back.

  Models `set_reading`, `new_moe_cache` and the switch in `decode` (src/llama-context.cpp of the engine). `W n` is the
  working memory that chunks of `n` tokens need. It is any function here: what it is for a model is measured, not proved.
-/
namespace Nonos.Budget

/-- `chunk` 0: nothing is ever lent. Else passes run in chunks of `chunk`, and a long prompt in chunks of `ubatch`
with a cache of `lent` bytes. -/
structure Plan where
  chunk : Nat
  ubatch : Nat
  size : Nat
  lent : Nat

/-- What the engine makes of LLAMA_MOE_READ=chunk,mib. -/
def Plan.make (chunk mib ubatch size : Nat) : Plan :=
  if 0 < chunk ∧ 0 < mib ∧ chunk < ubatch then ⟨chunk, ubatch, size, min (mib * 1048576) size⟩ else ⟨0, ubatch, size, size⟩

def Plan.chunkOf (p : Plan) (on : Bool) : Nat := if on ∨ p.chunk = 0 then p.ubatch else p.chunk
def Plan.cacheOf (p : Plan) (on : Bool) : Nat := if on then p.lent else p.size

/-- What is held now, and the most that was ever held. -/
structure Mem where
  cache : Nat
  work : Nat
  peak : Nat

inductive Step where
  | giveBack
  | takeCache (n : Nat)
  | takeWork (n : Nat)

def Mem.note (m : Mem) : Mem := { m with peak := max m.peak (m.cache + m.work) }

/-- What is taken comes on top of what is still held. -/
def Mem.step (m : Mem) : Step → Mem
  | .giveBack => { m with cache := 0, work := 0 }
  | .takeCache n => { m with cache := m.cache + n }.note
  | .takeWork n => { m with work := m.work + n }.note

/-- `made` counts how often the cache was made, each time empty. -/
structure State where
  on : Bool
  mem : Mem
  made : Nat

def change (p : Plan) (W : Nat → Nat) (on : Bool) (s : State) : State :=
  ⟨on, [.giveBack, .takeCache (p.cacheOf on), .takeWork (W (p.chunkOf on))].foldl Mem.step s.mem, s.made + 1⟩

def start (p : Plan) (W : Nat → Nat) : State := change p W false ⟨false, ⟨0, 0, 0⟩, 0⟩

/-- One call with `n` tokens. When it is stopped the cache is made anew. -/
def pass (p : Plan) (W : Nat → Nat) (s : State) (n : Nat) (stopped : Bool) : State :=
  let s := if p.chunk = 0 then s
    else if 2 * p.chunk < n then (if s.on then s else change p W true s)
    else if n ≤ 32 then (if s.on then change p W false s else s)
    else s
  if stopped then change p W false s else s

def run (p : Plan) (W : Nat → Nat) (calls : List (Nat × Bool)) : State :=
  calls.foldl (fun s c => pass p W s c.1 c.2) (start p W)

/-- The bigger one of the two ways to use the memory. -/
def limit (p : Plan) (W : Nat → Nat) : Nat := max (p.size + W (p.chunkOf false)) (p.lent + W p.ubatch)

def Good (p : Plan) (W : Nat → Nat) (s : State) : Prop :=
  s.mem.cache = p.cacheOf s.on ∧ s.mem.work = W (p.chunkOf s.on) ∧ s.mem.peak ≤ limit p W

theorem change_good (p : Plan) (W : Nat → Nat) (on : Bool) (s : State) (h : s.mem.peak ≤ limit p W) : Good p W (change p W on s) := by
  cases on <;> simp [Good, change, Mem.step, Mem.note, limit, Plan.cacheOf, Plan.chunkOf] at * <;> omega

theorem pass_good {p : Plan} {W : Nat → Nat} {s : State} (h : Good p W s) (n : Nat) (stopped : Bool) :
    Good p W (pass p W s n stopped) := by
  unfold pass
  have c := fun on => change_good p W on s h.2.2
  extract_lets t
  have ht : Good p W t := by
    show Good p W (if p.chunk = 0 then s else _)
    repeat' split
    all_goals first | exact h | exact c _
  split
  · exact change_good p W _ _ ht.2.2
  · exact ht

theorem run_good (p : Plan) (W : Nat → Nat) (calls : List (Nat × Bool)) : Good p W (run p W calls) := by
  unfold run
  have h : Good p W (start p W) := change_good p W _ _ (Nat.zero_le _)
  revert h
  generalize start p W = s
  induction calls generalizing s with
  | nil => exact id
  | cons c cs ih => exact fun h => ih _ (pass_good h c.1 c.2)

/-- NEVER OVER THE BUDGET. Whatever is asked in whatever order, and also in the middle of a change, no more is held than
the whole cache with the usual working memory, or the small cache with the big one. Never both. -/
theorem never_over (p : Plan) (W : Nat → Nat) (calls : List (Nat × Bool)) : (run p W calls).mem.peak ≤ limit p W :=
  (run_good p W calls).2.2

/-- When the cache lends at least what the bigger chunks need, a long prompt takes no memory at all on top. -/
theorem nothing_on_top (p : Plan) (W : Nat → Nat) (calls : List (Nat × Bool))
    (h : p.lent + W p.ubatch ≤ p.size + W (p.chunkOf false)) : (run p W calls).mem.peak ≤ p.size + W (p.chunkOf false) := by
  have := never_over p W calls
  unfold limit at this; omega

/-- IT COMES BACK. After any history, a call of 32 tokens or fewer, or one that is stopped, leaves the whole cache. -/
theorem comes_back (p : Plan) (W : Nat → Nat) (calls : List (Nat × Bool)) (n : Nat) (stopped : Bool)
    (hc : 0 < p.chunk) (h : (n ≤ 32 ∧ n ≤ 2 * p.chunk) ∨ stopped = true) :
    (run p W (calls ++ [(n, stopped)])).on = false ∧ (run p W (calls ++ [(n, stopped)])).mem.cache = p.size := by
  have g := run_good p W (calls ++ [(n, stopped)])
  have on : (run p W (calls ++ [(n, stopped)])).on = false := by
    simp only [run, List.foldl_append, List.foldl_cons, List.foldl_nil]
    generalize List.foldl _ _ calls = s
    cases stopped
    · simp only [Bool.false_eq_true, or_false] at h
      simp only [pass, Nat.ne_of_gt hc, Nat.not_lt.mpr h.2, h.1, ite_true, ite_false, Bool.false_eq_true]
      split
      · rfl
      · simpa using ‹¬ s.on = true›
    · rfl
  exact ⟨on, by rw [g.1, on]; rfl⟩

/-- A long prompt gets its room: it runs in the big chunks, and the memory they need is there. -/
theorem long_prompt_has_room (p : Plan) (W : Nat → Nat) (calls : List (Nat × Bool)) (n : Nat) (hc : 0 < p.chunk) (h : 2 * p.chunk < n) :
    (run p W (calls ++ [(n, false)])).on = true ∧ (run p W (calls ++ [(n, false)])).mem.work = W p.ubatch := by
  have g := run_good p W (calls ++ [(n, false)])
  have on : (run p W (calls ++ [(n, false)])).on = true := by
    simp only [run, List.foldl_append, List.foldl_cons, List.foldl_nil]
    generalize List.foldl _ _ calls = s
    simp only [pass, Nat.ne_of_gt hc, h, ite_true, ite_false, Bool.false_eq_true]
    split
    · assumption
    · rfl
  exact ⟨on, by rw [g.2.1, on]; rfl⟩

/-- THE CACHE STAYS WARM. After any history, a call that is not stopped makes no new cache when the last one left the
memory as this one needs it: a short call after the whole cache is back, or a long one while it is lent. -/
theorem cache_stays (p : Plan) (W : Nat → Nat) (s : State) (n : Nat) (h : s.on = decide (2 * p.chunk < n)) :
    pass p W s n false = s := by
  unfold pass
  by_cases hn : 2 * p.chunk < n <;> simp [hn] at h <;> simp [hn, h]

end Nonos.Budget
