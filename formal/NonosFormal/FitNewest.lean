/-
  Trimming a conversation never takes away the newest result. The definitions are in Fit.lean.
-/
import NonosFormal.Fit

namespace Nonos.Fit

theorem sweep_cases (l goal : Nat) :
    ∀ (ms : List Msg) (beside : Nat), ∃ out, (sweep l goal beside ms).1 = out ∧ out.length = ms.length
  | [], _ => ⟨[], rfl, rfl⟩
  | m :: ms, beside => by
    unfold sweep
    split
    · exact ⟨_, rfl, rfl⟩
    · obtain ⟨o, ho, hl⟩ := sweep_cases l goal ms (beside + (cut l m).size)
      exact ⟨_, rfl, by simp [ho, hl]⟩

theorem sweep_mem (l goal : Nat) (m : Msg) :
    ∀ (ms : List Msg) (beside : Nat), m ∈ ms → m ∈ (sweep l goal beside ms).1 ∨ cut l m ∈ (sweep l goal beside ms).1
  | [], _, h => by cases h
  | x :: ms, beside, h => by
    unfold sweep
    split
    · exact Or.inl h
    · rcases List.mem_cons.mp h with e | h
      · subst e; exact Or.inr (by simp)
      · rcases sweep_mem l goal m ms _ h with h | h
        · exact Or.inl (List.mem_cons_of_mem _ h)
        · exact Or.inr (List.mem_cons_of_mem _ h)

/-- The last message of a sweep is still a call. -/
theorem sweep_last (l goal : Nat) (c : Msg) :
    ∀ (p : List Msg) (beside : Nat), ∃ p' c', (sweep l goal beside (p ++ [c])).1 = p' ++ [c'] ∧ p'.length = p.length
      ∧ c'.role = c.role ∧ c'.gone = c.gone
  | [], beside => by
    simp only [List.nil_append]
    unfold sweep
    split
    · exact ⟨[], c, rfl, rfl, rfl, rfl⟩
    · refine ⟨[], cut l c, by simp [sweep], rfl, ?_, ?_⟩ <;> (unfold cut; split <;> rfl)
  | x :: p, beside => by
    rw [List.cons_append]
    unfold sweep
    split
    · exact ⟨x :: p, c, rfl, rfl, rfl, rfl⟩
    · obtain ⟨p', c', h, hl, hr⟩ := sweep_last l goal c p (beside + (cut l x).size)
      exact ⟨cut l x :: p', c', by simp [h], by simp [hl], hr⟩

/-- A conversation that ends with a call, its result and what came after, with `n` messages before them. -/
def Ends (n : Nat) (r : Msg) (post ms : List Msg) : Prop :=
  ∃ pre c, ms = pre ++ c :: r :: post ∧ pre.length = n ∧ c.role = .call ∧ c.gone = 0

theorem stage_ends {l goal head k n : Nat} {r : Msg} {post : List Msg} {s : List Msg × Bool} (hk : k ≤ n + 1)
    (h : Ends n r post s.1) : Ends n r post (stage l goal head k s).1 := by
  unfold stage
  split
  · exact h
  · obtain ⟨pre, c, e, hn, hc, hg⟩ := h
    simp only
    by_cases hk' : k ≤ n
    · obtain ⟨o, ho, hl⟩ := sweep_cases l goal (s.1.take k) (head + total (s.1.drop k))
      refine ⟨o ++ pre.drop k, c, ?_, ?_, hc, hg⟩
      · rw [ho, e, List.drop_append_of_le_length (by omega)]; simp
      · rw [List.length_append, hl, e, List.length_take]; simp; omega
    · have ek : k = pre.length + 1 := by omega
      have h1 : s.1.take k = pre ++ [c] := by rw [e, ek]; simp [List.take_append, List.take_of_length_le]
      have h2 : s.1.drop k = r :: post := by rw [e, ek]; simp [List.drop_append]
      obtain ⟨p', c', h, hl, hr, hg'⟩ := sweep_last l goal c pre (head + total (s.1.drop k))
      refine ⟨p', c', ?_, by omega, by rw [hr, hc], by rw [hg', hg]⟩
      rw [h1, h, h2]; simp

theorem dropSteps_ends (goal : Nat) {c : Msg} {tail : List Msg} (hc : c.role = .call) (ht : (c :: tail).length ≤ 6) :
    ∀ (fuel room : Nat) (p : List Msg), ∃ q, (dropSteps goal fuel room (p ++ c :: tail)).2.2 = q ++ c :: tail
  | 0, _, p => ⟨p, rfl⟩
  | fuel + 1, room, [] => ⟨[], by simp only [List.nil_append]; unfold dropSteps; simp only [ht, true_or, ite_true]⟩
  | fuel + 1, room, x :: p => by
    have nc : isResult c = false := by simp [isResult, hc]
    have hd : ∀ p : List Msg, ∃ q, (p ++ c :: tail).dropWhile isResult = q ++ c :: tail := by
      intro p
      induction p with
      | nil => exact ⟨[], by simp [nc]⟩
      | cons y p ih =>
        by_cases hy : isResult y = true
        · simpa [hy] using ih
        · exact ⟨y :: p, by simp [hy]⟩
    obtain ⟨q, hq⟩ := hd p
    rw [List.cons_append]
    unfold dropSteps
    simp only
    split
    · exact ⟨x :: p, rfl⟩
    · split <;> (simp only [hq]; exact dropSteps_ends goal hc ht fuel _ q)

theorem dropOldest_ends {goal line n : Nat} {head post ms : List Msg} {r : Msg} (hp : post.length ≤ 4) (h : Ends n r post ms) :
    r ∈ dropOldest goal line head ms := by
  obtain ⟨pre, c, e, -, hc, hg⟩ := h
  have hr : r ∈ ms := by rw [e]; simp
  have ht : (c :: r :: post).length ≤ 6 := by simp; omega
  have key : ∀ room rest p, rest = p ++ c :: r :: post → r ∈ (dropSteps goal rest.length room rest).2.2 := by
    intro room rest p hrest
    obtain ⟨q, hq⟩ := dropSteps_ends goal hc ht rest.length room p
    rw [← hrest] at hq; rw [hq]; simp
  unfold dropOldest
  split
  · exact hr
  · match pre, e with
    | [], e =>
      subst e
      simp only [List.nil_append, hg, Nat.lt_irrefl, gt_iff_lt, ite_false]
      split
      · simp
      · exact List.mem_cons_of_mem _ (List.mem_append_right _ (key _ _ [] rfl))
    | x :: p, e =>
      subst e
      simp only [List.cons_append]
      by_cases hx : x.gone > 0
      · simp only [hx, ite_true]
        split
        · simp
        · exact List.mem_cons_of_mem _ (List.mem_append_right _ (key _ _ p rfl))
      · simp only [hx, ite_false]
        split
        · simp
        · exact List.mem_cons_of_mem _ (List.mem_append_right _ (key _ _ (x :: p) rfl))

theorem newest_eq {pre post : List Msg} {c r : Msg} (hr : r.role = .result) (hp : ∀ m ∈ post, m.role ≠ .result) :
    newest (pre ++ c :: r :: post) = pre.length + 1 := by
  have h1 : isResult r = true := by simp [isResult, hr]
  have h2 : (pre ++ c :: r :: post).reverse.takeWhile (!isResult ·) = post.reverse := by
    have : (pre ++ c :: r :: post).reverse = post.reverse ++ r :: c :: pre.reverse := by simp
    rw [this, List.takeWhile_append_of_pos (by intro m hm; simp [isResult, hp m (by simpa using hm)])]
    simp [h1]
  unfold newest
  rw [h2]
  simp [h1]; omega

/-- THE NEWEST RESULT STAYS. When a call and its result are followed by at most four other messages, the result is still there,
whole or cut to its head and tail. It is never a stub and never taken out. -/
theorem newest_stays {limit line keep : Nat} {ms pre post : List Msg} {c r : Msg}
    (he : ms.drop keep = pre ++ c :: r :: post) (hc : c.role = .call) (hg : c.gone = 0) (hr : r.role = .result)
    (hp : ∀ m ∈ post, m.role ≠ .result) (hl : post.length ≤ 4) :
    r ∈ fit limit line keep ms ∨ cut 1 r ∈ fit limit line keep ms := by
  have h0 : Ends pre.length r post (ms.drop keep) := ⟨pre, c, he, rfl, hc, hg⟩
  have hn : newest (ms.drop keep) ≤ pre.length + 1 := by rw [he, newest_eq hr hp]; exact Nat.le_refl _
  have h6 : (ms.drop keep).length - 6 ≤ pre.length + 1 := by rw [he]; simp; omega
  unfold fit
  split
  · exact Or.inl (List.mem_of_mem_drop (by rw [he]; simp : r ∈ ms.drop keep))
  · unfold trim
    have hs := fun goal head => stage_ends (l := 2) (goal := goal) (head := head) hn
      (stage_ends (l := 1) (goal := goal) (head := head) hn (stage_ends (l := 1) (goal := goal) (head := head) h6
        (s := (ms.drop keep, false)) h0))
    simp only [List.mem_append]
    split
    · obtain ⟨p, c', e, -⟩ := hs (tokens (total (ms.take keep)) + (limit - tokens (total (ms.take keep))) * 3 / 5) (total (ms.take keep))
      left; right; rw [e]; simp
    · rcases sweep_mem 1 limit r _ (total (ms.take keep)) (dropOldest_ends (line := line) (head := ms.take keep) hl (hs _ _)) with h | h
      · exact Or.inl (Or.inr h)
      · exact Or.inr (Or.inr h)

end Nonos.Fit
