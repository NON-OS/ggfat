/-
  Whole answers written with guesses: many passes, each with any guess at all,
  and the cut at the end of the answer.
-/
import NonosFormal.Guess

namespace Nonos.Guess

/-- What the reader gets: everything up to and including the first end of answer. -/
def cut (eog : Tok → Bool) : List Tok → List Tok
  | [] => []
  | t :: ts => if eog t then [t] else t :: cut eog ts

/-- `n` passes. `draft ctx` is any guesser, `pick ctx i` is what the pass over its guess gives at position i. -/
def run (pick : List Tok → Nat → Tok) (eog : Tok → Bool) (draft : List Tok → List Tok) :
    Nat → List Tok → List Tok
  | 0, _ => []
  | n + 1, ctx =>
    let new := accept (pick ctx) eog (draft ctx)
    new ++ run pick eog draft n (ctx ++ new)

theorem run_is_greedy (next : List Tok → Tok) (eog : Tok → Bool) (pick : List Tok → Nat → Tok)
    (draft : List Tok → List Tok) (h : ∀ ctx, PassAgrees next ctx (draft ctx) (pick ctx)) (n : Nat) (ctx : List Tok) :
    run pick eog draft n ctx = greedy next ctx (run pick eog draft n ctx).length := by
  induction n generalizing ctx with
  | zero => rfl
  | succ n ih =>
    have h1 := accept_is_greedy next eog (pick ctx) ctx (draft ctx) (h ctx)
    have h2 := ih (ctx ++ accept (pick ctx) eog (draft ctx))
    simp only [run, List.length_append]
    rw [greedy_add, ← h1, ← h2]

theorem run_length_ge (pick : List Tok → Nat → Tok) (eog : Tok → Bool) (draft : List Tok → List Tok)
    (n : Nat) (ctx : List Tok) : n ≤ (run pick eog draft n ctx).length := by
  induction n generalizing ctx with
  | zero => simp
  | succ n ih =>
    have h1 := accept_progress (pick ctx) eog (draft ctx)
    have h2 := ih (ctx ++ accept (pick ctx) eog (draft ctx))
    simp only [run, List.length_append]; omega

theorem cut_append_of_mem (eog : Tok → Bool) (a b : List Tok) (h : ∃ t ∈ a, eog t = true) :
    cut eog (a ++ b) = cut eog a := by
  induction a with
  | nil => simp at h
  | cons x xs ih =>
    simp only [List.cons_append, cut]
    split
    · rfl
    · rename_i hx
      rw [ih]
      obtain ⟨t, ht, he⟩ := h
      rcases List.mem_cons.mp ht with rfl | h'
      · exact absurd he hx
      · exact ⟨t, h', he⟩

/-- THE RULE. If writing one by one ends its answer within `n` tokens, then `n` passes with any guesser at all
    give the reader exactly the same answer. What a pass writes after the end is never part of it. -/
theorem guessing_keeps_the_answer (next : List Tok → Tok) (eog : Tok → Bool) (pick : List Tok → Nat → Tok)
    (draft : List Tok → List Tok) (h : ∀ ctx, PassAgrees next ctx (draft ctx) (pick ctx)) (n : Nat) (ctx : List Tok)
    (hend : ∃ t ∈ greedy next ctx n, eog t = true) :
    cut eog (run pick eog draft n ctx) = cut eog (greedy next ctx n) := by
  have hlen := run_length_ge pick eog draft n ctx
  rw [run_is_greedy next eog pick draft h n ctx,
      show (run pick eog draft n ctx).length = n + ((run pick eog draft n ctx).length - n) by omega,
      greedy_add, cut_append_of_mem eog _ _ hend]

theorem acceptFrom_end (pick : Nat → Tok) (eog : Tok → Bool) (draft : List Tok) (i j : Nat)
    (hj : j < (acceptFrom pick eog i draft).length) (he : eog ((acceptFrom pick eog i draft)[j]) = true) :
    j + 1 = (acceptFrom pick eog i draft).length ∨ j + 1 = draft.length := by
  induction draft generalizing i j with
  | nil => simp [acceptFrom] at hj ⊢; omega
  | cons d ds ih =>
    by_cases hc : d ≠ pick i ∨ (eog (pick i) = true ∧ ds ≠ [])
    · simp [acceptFrom, ite_eq_left hc] at hj ⊢; omega
    · simp only [acceptFrom, ite_eq_right hc] at hj he ⊢
      cases j with
      | zero =>
        right
        have hds : ds = [] := Classical.byContradiction fun hne => hc (Or.inr ⟨by simpa using he, hne⟩)
        simp [hds]
      | succ j =>
        have := ih (i + 1) j (by simpa using hj) (by simpa using he)
        simp only [List.length_cons]; omega

/-- The end-of-answer rule of the loop: an end of answer is the last token a pass keeps, unless it was the
    last guess. Then one more token follows it, which `cut` drops. -/
theorem accept_stops_at_end (pick : Nat → Tok) (eog : Tok → Bool) (draft : List Tok) (j : Nat)
    (hj : j < (accept pick eog draft).length) (he : eog ((accept pick eog draft)[j]) = true) :
    j + 1 = (accept pick eog draft).length ∨ j + 1 = draft.length := acceptFrom_end pick eog draft 0 j hj he

/-- The assumption is needed. Here the pass picks 2 where one by one gives 1, as a rounding difference between a
    wide and a narrow pass can, and the answer changes although the guess was right. -/
theorem answer_can_change_without_the_assumption :
    ∃ (next : List Tok → Tok) (pick : Nat → Tok) (draft : List Tok),
      accept pick (fun _ => false) draft ≠ greedy next [] (accept pick (fun _ => false) draft).length :=
  ⟨fun _ => 1, fun _ => 2, [1], by decide⟩

end Nonos.Guess
