/-
  Guessing does not change the answer.

  The engine guesses several tokens, computes them in one pass and keeps the
  right ones. This models the loop of `common_sampler_sample_and_accept_n` in
  llama.cpp's common/sampling.cpp, and the server's second pass after a
  checkpoint (`server_accept_replay`).

  `next ctx` is the token written after `ctx` when tokens are computed one by
  one at temperature 0. It may depend on all of `ctx`, so it covers samplers
  that remember (repetition penalties, a grammar). `pick i` is the token the
  pass gives at position i.
-/
namespace Nonos.Guess

abbrev Tok := Nat

/-- Writing one by one: the next `n` tokens after `ctx`. -/
def greedy (next : List Tok → Tok) : List Tok → Nat → List Tok
  | _, 0 => []
  | ctx, n + 1 => next ctx :: greedy next (ctx ++ [next ctx]) n

/-- The loop of the code: keep guesses while they match, and stop at an end
    of answer unless it was the last guess. The first token that differs, or
    the one after the last guess, is the model's own. -/
def acceptFrom (pick : Nat → Tok) (eog : Tok → Bool) : Nat → List Tok → List Tok
  | i, [] => [pick i]
  | i, d :: ds =>
    if d ≠ pick i ∨ (eog (pick i) = true ∧ ds ≠ []) then [pick i]
    else pick i :: acceptFrom pick eog (i + 1) ds

def accept (pick : Nat → Tok) (eog : Tok → Bool) (draft : List Tok) : List Tok :=
  acceptFrom pick eog 0 draft

/-- The second pass after a checkpoint: the tokens were checked already, they
    are kept as they are and one more is added. -/
def replay (pick : Nat → Tok) (kept : List Tok) : List Tok := kept ++ [pick kept.length]

/-- THE ASSUMPTION. A pass over guesses picks at each position what it would
    pick if the tokens before it had been computed one at a time. -/
def PassAgrees (next : List Tok → Tok) (ctx draft : List Tok) (pick : Nat → Tok) : Prop :=
  ∀ i, i ≤ draft.length → pick i = next (ctx ++ draft.take i)

theorem greedy_length (next : List Tok → Tok) (ctx : List Tok) (n : Nat) :
    (greedy next ctx n).length = n := by
  induction n generalizing ctx with
  | zero => rfl
  | succ n ih => simp [greedy, ih]

theorem greedy_add (next : List Tok → Tok) (ctx : List Tok) (m n : Nat) :
    greedy next ctx (m + n) = greedy next ctx m ++ greedy next (ctx ++ greedy next ctx m) n := by
  induction m generalizing ctx with
  | zero => simp [greedy]
  | succ m ih =>
    rw [Nat.succ_add]
    simp [greedy, ih, List.append_assoc]

theorem acceptFrom_ne_nil (pick : Nat → Tok) (eog : Tok → Bool) (i : Nat) (draft : List Tok) :
    acceptFrom pick eog i draft ≠ [] := by
  cases draft with
  | nil => simp [acceptFrom]
  | cons d ds => simp only [acceptFrom]; split <;> simp

theorem acceptFrom_length_le (pick : Nat → Tok) (eog : Tok → Bool) (i : Nat) (draft : List Tok) :
    (acceptFrom pick eog i draft).length ≤ draft.length + 1 := by
  induction draft generalizing i with
  | nil => simp [acceptFrom]
  | cons d ds ih =>
    simp only [acceptFrom]; split
    · simp
    · have := ih (i + 1); simp; omega

theorem acceptFrom_greedy (next : List Tok → Tok) (eog : Tok → Bool) (pick : Nat → Tok) (ctx draft : List Tok)
    (i : Nat) (h : ∀ k, k ≤ draft.length → pick (i + k) = next (ctx ++ draft.take k)) :
    acceptFrom pick eog i draft = greedy next ctx (acceptFrom pick eog i draft).length := by
  induction draft generalizing i ctx with
  | nil => have := h 0 (by simp); simp at this; simp [acceptFrom, greedy, this]
  | cons d ds ih =>
    have h0 : pick i = next ctx := by have := h 0 (by simp); simpa using this
    simp only [acceptFrom]
    split
    · simp [greedy, h0]
    · rename_i hc
      have hd : d = pick i := Classical.byContradiction fun hne => hc (Or.inl hne)
      have step := ih (ctx ++ [next ctx]) (i + 1) (by
        intro k hk
        have := h (k + 1) (by simp; omega)
        rw [show i + 1 + k = i + (k + 1) by omega, this]
        simp [hd, h0, List.append_assoc])
      simp only [List.length_cons, greedy, h0]
      rw [← step]

/-- One pass writes exactly the tokens of writing one by one, for EVERY guess. -/
theorem accept_is_greedy (next : List Tok → Tok) (eog : Tok → Bool) (pick : Nat → Tok) (ctx draft : List Tok)
    (h : PassAgrees next ctx draft pick) :
    accept pick eog draft = greedy next ctx (accept pick eog draft).length :=
  acceptFrom_greedy next eog pick ctx draft 0 (by simpa [PassAgrees] using h)

/-- Every pass writes at least one token, however bad the guess. -/
theorem accept_progress (pick : Nat → Tok) (eog : Tok → Bool) (draft : List Tok) :
    0 < (accept pick eog draft).length :=
  List.length_pos_iff.mpr (acceptFrom_ne_nil pick eog 0 draft)

theorem accept_length_le (pick : Nat → Tok) (eog : Tok → Bool) (draft : List Tok) :
    (accept pick eog draft).length ≤ draft.length + 1 := acceptFrom_length_le pick eog 0 draft

/-- The second pass adds the model's own next token to what was kept. -/
theorem replay_is_greedy (next : List Tok → Tok) (pick : Nat → Tok) (ctx kept : List Tok)
    (hk : kept = greedy next ctx kept.length) (h : PassAgrees next ctx kept pick) :
    replay pick kept = greedy next ctx (kept.length + 1) := by
  have hp := h kept.length (Nat.le_refl _)
  rw [List.take_length] at hp
  rw [greedy_add, ← hk]
  simp [replay, greedy, hp]

end Nonos.Guess
