/-
  The log of a job on disk says what the log in memory said.

  Models `_coalesce` of server/jobstore.py. A reply arrives in hundreds of pieces, and pieces in a row that belong to the
  same part of it (the text, the thinking) are saved as one.
-/
namespace Nonos.Job

inductive Event where
  | piece (part : Nat) (text : List Char)
  | other (n : Nat)
  deriving DecidableEq, Repr

/-- The log is built from its start, `done` has its newest event first. -/
def add (done : List Event) (e : Event) : List Event :=
  match done, e with
  | .piece p a :: rest, .piece q b => if p = q then .piece p (a ++ b) :: rest else .piece q b :: .piece p a :: rest
  | done, e => e :: done

def coalesce (log : List Event) : List Event := (log.foldl add []).reverse

/-- What a reader of the log gets to see, in order: each letter with the part it belongs to, and every other event. -/
def seen : Event → List (Nat ⊕ Nat × Char)
  | .piece p text => text.map fun c => .inr (p, c)
  | .other n => [.inl n]

theorem add_seen (done : List Event) (e : Event) :
    (add done e).reverse.flatMap seen = done.reverse.flatMap seen ++ seen e := by
  unfold add
  split
  · split
    · rename_i h; subst h; simp [seen]
    · simp
  · simp

/-- NOTHING IS LOST AND NOTHING CHANGES PLACES. A reader of the saved log sees the same letters and events in the same order. -/
theorem same_log (log : List Event) : (coalesce log).flatMap seen = log.flatMap seen := by
  have h : ∀ (log done : List Event), (log.foldl add done).reverse.flatMap seen = done.reverse.flatMap seen ++ log.flatMap seen := by
    intro log
    induction log with
    | nil => simp
    | cons e log ih => intro done; simp only [List.foldl_cons, ih, add_seen, List.flatMap_cons, List.append_assoc]
  simpa [coalesce] using h log []

/-- Saving a log again after it was read back leaves it at most as long. -/
theorem not_longer (log : List Event) : (coalesce log).length ≤ log.length := by
  have h : ∀ (log done : List Event), (log.foldl add done).length ≤ done.length + log.length := by
    intro log
    induction log with
    | nil => simp
    | cons e log ih =>
      intro done
      have := ih (add done e)
      have : (add done e).length ≤ done.length + 1 := by
        unfold add; split
        · split <;> simp
        · simp
      simp only [List.foldl_cons, List.length_cons]; omega
  simpa [coalesce] using h log []

end Nonos.Job
