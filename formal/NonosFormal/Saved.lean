/-
  A saved reading is used only where it fits.

  Models `_keep`, `_load` and `recall` of server/project_memory.py. After a model has read a project two files are kept:
  the state of the engine, and a description that says with which setup it was made and what was read.
-/
namespace Nonos.Saved

/-- What a state was made with and made from. -/
structure Reading (S T : Type) where
  setup : S
  text : T
  deriving DecidableEq

/-- A file that was cut off while it was written is there but does not open. -/
inductive File (R : Type) where
  | missing
  | cut
  | whole (r : R)
  deriving DecidableEq

structure Disk (R : Type) where
  what : File R
  state : Option R
  deriving DecidableEq

inductive Step (R : Type) where
  | dropWhat
  | putState (r : R)        -- in one go: it is written beside and then renamed
  | beginWhat
  | endWhat (r : R)

def Disk.step {R : Type} (d : Disk R) : Step R → Disk R
  | .dropWhat => { d with what := .missing }
  | .putState r => { d with state := some r }
  | .beginWhat => { d with what := .cut }
  | .endWhat r => { d with what := .whole r }

/-- Saving `r`. -/
def steps {R : Type} (r : R) : List (Step R) := [.dropWhat, .putState r, .beginWhat, .endWhat r]

/-- Saving `r` in a program that is killed after `k` steps. -/
def keep {R : Type} (d : Disk R) (r : R) (k : Nat) : Disk R := ((steps r).take k).foldl Disk.step d

def Agree {R : Type} (d : Disk R) : Prop := ∀ r, d.what = .whole r → d.state = some r

theorem keep_agree {R : Type} {d : Disk R} (h : Agree d) (r : R) (k : Nat) : Agree (keep d r k) := by
  match k with
  | 0 => exact h
  | 1 | 2 | 3 => intro x hx; simp [keep, steps, Disk.step] at hx
  | k + 4 =>
    intro x hx
    simp [keep, steps, Disk.step] at hx ⊢
    exact hx

/-- THE DESCRIPTION IS TRUE. After any number of savings, each killed at any step, a description that opens describes the
state beside it. -/
theorem description_is_true {R : Type} (saves : List (R × Nat)) :
    Agree (saves.foldl (fun d s => keep d s.1 s.2) ⟨.missing, none⟩) := by
  have h : Agree (⟨.missing, none⟩ : Disk R) := by intro r h; cases h
  revert h
  generalize (⟨.missing, none⟩ : Disk R) = d
  induction saves generalizing d with
  | nil => exact id
  | cons s ss ih => exact fun h => ih _ (keep_agree h s.1 s.2)

/-- What is used with the setup of now: the text that was read, or nothing. -/
def use {S T : Type} [DecidableEq S] (d : Disk (Reading S T)) (now : S) : Option T :=
  match d.what, d.state with
  | .whole r, some _ => if r.setup = now then some r.text else none
  | _, _ => none

/-- USED ONLY WHERE IT FITS. The state that is loaded was made with the setup of now, from the text that the task goes on with. -/
theorem used_fits {S T : Type} [DecidableEq S] (saves : List (Reading S T × Nat)) (now : S) (text : T)
    (h : use (saves.foldl (fun d s => keep d s.1 s.2) ⟨.missing, none⟩) now = some text) :
    (saves.foldl (fun d s => keep d s.1 s.2) ⟨.missing, none⟩).state = some ⟨now, text⟩ := by
  have a := description_is_true saves
  revert h a
  generalize List.foldl _ _ saves = d
  intro h a
  unfold use at h
  split at h
  · rename_i r _ hw _
    split at h
    · rename_i hs
      cases h
      rw [a r hw, ← hs]
    · cases h
  · cases h

/-- The same said of the computer. `seen` is what the program makes of the model, the engine and its settings. If two that
differ never look the same to it, the state is used only on the one it was made on. -/
theorem used_on_the_same {W S T : Type} [DecidableEq S] (seen : W → S) (tells : ∀ a b, seen a = seen b → a = b)
    (made now : W) (text : T) (h : use ⟨.whole ⟨seen made, text⟩, some ⟨seen made, text⟩⟩ (seen now) = some text) : made = now := by
  unfold use at h
  simp only at h
  split at h
  · exact tells _ _ (by assumption)
  · cases h

/-- The order of the steps matters. With the description left in place a kill leaves an old description beside a new state. -/
theorem order_matters : ¬ Agree ((⟨.whole 1, some 1⟩ : Disk Nat).step (.putState 2)) := by
  intro h; have := h 1 rfl; cases this

/-- What a task is told: the files it knows that are not as they were, with what is in them now (`none` when deleted). -/
def news {P H : Type} [DecidableEq H] (known : List (P × H)) (now : P → Option H) : List (P × Option H) :=
  known.filterMap fun k => if now k.1 = some k.2 then none else some (k.1, now k.1)

/-- NOTHING STALE. Every file the model knows is still as it read it, or the task is told what it is now. -/
theorem nothing_stale {P H : Type} [DecidableEq H] (known : List (P × H)) (now : P → Option H) (p : P) (h : H) (hk : (p, h) ∈ known) :
    now p = some h ∨ (p, now p) ∈ news known now := by
  by_cases e : now p = some h
  · exact .inl e
  · exact .inr (List.mem_filterMap.mpr ⟨(p, h), hk, by simp [e]⟩)

end Nonos.Saved
