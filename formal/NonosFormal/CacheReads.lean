/-
  Split-phase reads: the cached experts are computed while the missing ones
  are still being read from the SSD.

  A slot that is being read into holds nothing anyone may use. Reads finish in
  any order. Pass A uses the picks that were cached, pass B the filled ones
  after all reads are done.
-/
import NonosFormal.CacheRoom

namespace Nonos.Cache

/-- What the memory of each slot holds. None is rubbish: a read is under way or nothing was ever read. -/
abbrev Memory := Nat → Option Key

/-- Every expert in the table is in memory, in the slot the table says. -/
def Holds (t : Tables) (m : Memory) : Prop := ∀ k s, t.slotOf k = some s → m s = some k

/-- The reads of `fs` start: their slots hold rubbish from now on. -/
def begin (m : Memory) (fs : List (Key × Nat)) : Memory :=
  fun s => if s ∈ fs.map (·.2) then none else m s

/-- One read finishes. -/
def land (m : Memory) (f : Key × Nat) : Memory := fun s => if s = f.2 then some f.1 else m s

/-- The reads in `done` have finished, in that order. -/
def landed (m : Memory) (done : List (Key × Nat)) : Memory := done.foldl land m

theorem landed_other (m : Memory) (done : List (Key × Nat)) (s : Nat) (h : s ∉ done.map (·.2)) :
    landed m done s = m s := by
  induction done generalizing m with
  | nil => rfl
  | cons f rest ih =>
    simp only [List.map_cons, List.mem_cons, not_or] at h
    show landed (land m f) rest s = m s
    rw [ih _ h.2]; simp [land, h.1]

theorem landed_own (m : Memory) (done : List (Key × Nat)) (k : Key) (s : Nat) (hin : (k, s) ∈ done)
    (one : ∀ k', (k', s) ∈ done → k' = k) : landed m done s = some k := by
  induction done generalizing m with
  | nil => cases hin
  | cons f rest ih =>
    show landed (land m f) rest s = some k
    by_cases hr : (k, s) ∈ rest
    · exact ih _ hr fun k' h' => one k' (List.mem_cons_of_mem _ h')
    · have hf : f = (k, s) := ((List.mem_cons.mp hin).resolve_right hr).symm
      have no : s ∉ rest.map (·.2) := by
        intro h
        obtain ⟨⟨k', s'⟩, hm, rfl⟩ := List.mem_map.mp h
        have := one k' (List.mem_cons_of_mem _ hm)
        subst this; exact hr hm
      rw [landed_other _ _ _ no]; simp [land, hf]

/-- PASS A. While any of the reads have finished, in any order, an expert that was cached before the pass is whole
    in the slot the table gives it. -/
theorem pass_a_reads_right {n : Nat} {picks : List Key} {t u : Tables} {fs done : List (Key × Nat)} {m : Memory}
    (h : Good n t) (hm : Holds t m) (hf : fill n picks t fs = some u) (sub : ∀ f ∈ done, f ∈ fs)
    {p : Key} (hp : p ∈ picks) {s : Nat} (hs : t.slotOf p = some s) :
    u.slotOf p = some s ∧ landed (begin m fs) done s = some p := by
  obtain ⟨g, keep, all⟩ := fill_spec h hf
  have hu := keep p hp s hs
  have no : ∀ l : List (Key × Nat), (∀ f ∈ l, f ∈ fs) → s ∉ l.map (·.2) := by
    intro l hl hin
    obtain ⟨⟨k, s'⟩, hk, rfl⟩ := List.mem_map.mp hin
    have e : k = p := slots_differ g (all _ (hl _ hk)) hu
    subst e
    exact absurd hs (by rw [fill_missing hf _ (hl _ hk)]; simp)
  refine ⟨hu, ?_⟩
  rw [landed_other _ _ _ (no done sub)]
  simp only [begin, no fs (fun _ x => x), ite_false]
  exact hm p s hs
where
  /-- What is filled was not in the cache before. -/
  fill_missing {n : Nat} {picks : List Key} {t u : Tables} {fs : List (Key × Nat)}
      (hf : fill n picks t fs = some u) : ∀ f ∈ fs, t.slotOf f.1 = none := by
    induction fs generalizing t with
    | nil => simp
    | cons f rest ih =>
      simp only [fill] at hf
      split at hf
      · rename_i c
        intro f' hf'
        rcases List.mem_cons.mp hf' with rfl | h'
        · exact c.2.2.2
        · cases e : t.slotOf f'.1 with
          | none => rfl
          | some r =>
            have := ih hf f' h'
            have pick : f'.1 ∈ picks := fill_picked hf f' h'
            rw [put_keeps c.2.1 c.2.2.2 pick e] at this; cases this
      · cases hf
  fill_picked {n : Nat} {picks : List Key} {t u : Tables} {fs : List (Key × Nat)}
      (hf : fill n picks t fs = some u) : ∀ f ∈ fs, f.1 ∈ picks := by
    induction fs generalizing t with
    | nil => simp
    | cons f rest ih =>
      simp only [fill] at hf
      split at hf
      · rename_i c
        intro f' hf'
        rcases List.mem_cons.mp hf' with rfl | h'
        · exact c.2.2.1
        · exact ih hf f' h'
      · cases hf

/-- PASS B. Once all reads are done, in whatever order, every expert in the table is whole in its slot. This is
    what the next pass starts from. -/
theorem all_reads_done {n : Nat} {picks : List Key} {t u : Tables} {fs done : List (Key × Nat)} {m : Memory}
    (h : Good n t) (hm : Holds t m) (hf : fill n picks t fs = some u)
    (same : ∀ f, f ∈ done ↔ f ∈ fs) :
    Holds u (landed (begin m fs) done) := by
  obtain ⟨g, _, all⟩ := fill_spec h hf
  intro k s hk
  by_cases hin : s ∈ fs.map (·.2)
  · obtain ⟨⟨k', s'⟩, hk', rfl⟩ := List.mem_map.mp hin
    have e : k' = k := slots_differ g (all _ hk') hk
    subst e
    exact landed_own _ _ _ _ ((same _).mpr hk') fun k'' h'' => slots_differ g (all _ ((same _).mp h'')) hk
  · have hd : s ∉ done.map (·.2) := by
      intro x; obtain ⟨f, hfd, e⟩ := List.mem_map.mp x
      exact hin (List.mem_map.mpr ⟨f, (same f).mp hfd, e⟩)
    rw [landed_other _ _ _ hd]
    simp only [begin, hin, ite_false]
    rcases fill_old hf k s hk with x | x
    · exact absurd (List.mem_map.mpr ⟨_, x, rfl⟩) hin
    · exact hm k s x

end Nonos.Cache
