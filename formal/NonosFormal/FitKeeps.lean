/-
  What trimming a conversation never takes away. The definitions are in Fit.lean.
-/
import NonosFormal.Fit

namespace Nonos.Fit

/-- THE RULES AND THE TASK STAY. The first `keep` messages are the system prompt, what is known of the project, and the task. -/
theorem start_stays {limit line keep : Nat} {ms : List Msg} (h : keep ≤ ms.length) :
    (fit limit line keep ms).take keep = ms.take keep := by
  unfold fit
  split
  · rfl
  · rw [List.take_append_of_le_length (by rw [List.length_take]; omega), List.take_take, Nat.min_self]

theorem cut_user {l : Nat} {m : Msg} (h : m.role = .user) : cut l m = m := by simp [cut, h]

theorem sweep_user {m : Msg} (hu : m.role = .user) (l goal : Nat) :
    ∀ (ms : List Msg) (beside : Nat), m ∈ ms → m ∈ (sweep l goal beside ms).1
  | [], _, h => by cases h
  | x :: ms, beside, h => by
    unfold sweep
    split
    · exact h
    · rcases List.mem_cons.mp h with e | h
      · subst e; simp [cut_user hu]
      · exact List.mem_cons_of_mem _ (sweep_user hu l goal ms _ h)

theorem stage_user {m : Msg} (hu : m.role = .user) {l goal head k : Nat} {s : List Msg × Bool} (h : m ∈ s.1) :
    m ∈ (stage l goal head k s).1 := by
  unfold stage
  split
  · exact h
  · rw [← List.take_append_drop k s.1] at h
    rcases List.mem_append.mp h with h | h
    · exact List.mem_append_left _ (sweep_user hu _ _ _ _ h)
    · exact List.mem_append_right _ h

theorem dropSteps_user {m : Msg} (hu : m.role = .user) (goal : Nat) :
    ∀ (fuel room : Nat) (ms : List Msg), m ∈ ms → m ∈ (dropSteps goal fuel room ms).1 ++ (dropSteps goal fuel room ms).2.2
  | 0, _, _, h => by simpa [dropSteps] using h
  | _ + 1, _, [], h => by cases h
  | fuel + 1, room, x :: ms, h => by
    have cases_of : m = x ∨ m ∈ ms.dropWhile isResult := by
      rcases List.mem_cons.mp h with e | h
      · exact Or.inl e
      · rw [← List.takeWhile_append_dropWhile (p := isResult) (l := ms)] at h
        rcases List.mem_append.mp h with h | h
        · have := List.all_takeWhile (p := isResult) (l := ms)
          have := List.all_eq_true.mp this m h
          simp [isResult, hu] at this
        · exact Or.inr h
    unfold dropSteps
    simp only
    split
    · simpa using h
    · split
      · rcases cases_of with e | h
        · simp [e]
        · have := dropSteps_user hu goal fuel room _ h
          simp only [List.mem_append] at this ⊢
          rcases this with h | h
          · exact Or.inl (Or.inr h)
          · exact Or.inr h
      · rename_i nu
        rcases cases_of with e | h
        · exact absurd (e ▸ hu) nu
        · exact dropSteps_user hu goal fuel _ _ h

theorem dropOldest_user {m : Msg} (hu : m.role = .user) (h0 : m.gone = 0) {goal line : Nat} {head ms : List Msg} (h : m ∈ ms) :
    m ∈ dropOldest goal line head ms := by
  unfold dropOldest
  split
  · exact h
  · match ms, h with
    | x :: rest, h =>
      have key : ∀ room, m ∈ rest → m ∈ (dropSteps goal rest.length room rest).1 ++ (dropSteps goal rest.length room rest).2.2 :=
        fun room h => dropSteps_user hu goal _ room rest h
      by_cases hx : x.gone > 0
      · have hr : m ∈ rest := by
          rcases List.mem_cons.mp h with e | h
          · subst e; omega
          · exact h
        simp only [hx, ite_true]
        split
        · exact h
        · exact List.mem_cons_of_mem _ (key _ hr)
      · simp only [hx, ite_false]
        split
        · exact h
        · exact List.mem_cons_of_mem _ (dropSteps_user hu goal _ _ (x :: rest) h)

/-- WHAT THE USER WROTE STAYS, whole, however long the job gets. (`gone` is 0 for every message but the line about removed ones.) -/
theorem user_stays {limit line keep : Nat} {ms : List Msg} {m : Msg} (hu : m.role = .user) (h0 : m.gone = 0) (h : m ∈ ms) :
    m ∈ fit limit line keep ms := by
  unfold fit
  split
  · exact h
  · rw [← List.take_append_drop keep ms] at h
    rcases List.mem_append.mp h with h | h
    · exact List.mem_append_left _ h
    · refine List.mem_append_right _ ?_
      unfold trim
      have h1 := fun goal => stage_user hu (l := 1) (goal := goal) (head := total (ms.take keep)) (k := (ms.drop keep).length - 6)
        (s := (ms.drop keep, false)) h
      have h2 := fun goal => stage_user hu (l := 1) (goal := goal) (head := total (ms.take keep)) (k := newest (ms.drop keep)) (h1 goal)
      have hs := fun goal => stage_user hu (l := 2) (goal := goal) (head := total (ms.take keep)) (k := newest (ms.drop keep)) (h2 goal)
      simp only
      split
      · exact hs _
      · exact sweep_user hu _ _ _ _ (dropOldest_user hu h0 (hs _))

end Nonos.Fit
