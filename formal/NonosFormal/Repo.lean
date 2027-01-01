/-
  A downloaded repository is written only inside its folder.

  Models `unpack` of server/repo_fetch.py with the rule `write_refusal` of server/sandbox.py: where one file of the archive
  lands, or that it is left out. The names in an archive are whatever its author wrote.
-/
import NonosFormal.Path

namespace Nonos.Repo

open Nonos.Path

/-- What an archive calls a file, in pieces. A name that starts with "/" has that as its first piece. -/
def parts (member : String) : List Comp :=
  (if isAbsolute member then ["/"] else []) ++ (rawComps member).filter fun c => c ≠ "" ∧ c ≠ "."

/-- Programs that git runs, or reads the names of programs from. `below` is the path in the work folder. -/
def gitProgram (fold : Comp → Comp) (below : List Comp) : Bool :=
  match (below.map fold).dropWhile (· ≠ ".git") with
  | [] => false
  | _ :: inside => inside.isEmpty || inside.any fun c => c == "hooks" || c == "config"

inductive Fate where
  | nothing               -- only the archive's own folder
  | leftOut
  | written (p : Path)
  deriving DecidableEq, Repr

/-- The first folder is the archive's own and goes. The repository gets the folder `name` in `base`, or `base` itself for []. -/
def fate (P : Policy) (resolve : Path → Path) (base name : Path) (member : String) : Fate :=
  let inner := (parts member).drop 1
  let asked := "/".intercalate (name ++ inner)
  if inner = [] then .nothing
  else if ".." ∈ inner ∨ pathAllowed P resolve base asked = false
      ∨ gitProgram P.fold ((resolve (join base asked)).drop base.length) = true then .leftOut
  else .written (base ++ name ++ inner)

/-- INSIDE ITS FOLDER. Whatever a file of the archive is called, it lands below the folder of the repository or is left
out, and no ".." is left in the path that could lead out of it. -/
theorem writes_inside {P : Policy} {resolve : Path → Path} {base name p : Path} {member : String}
    (h : fate P resolve base name member = .written p) :
    ∃ inner, inner ≠ [] ∧ ".." ∉ inner ∧ p = base ++ name ++ inner := by
  simp only [fate] at h
  split at h
  · cases h
  · rename_i ne
    split at h
    · cases h
    · rename_i ok
      simp only [not_or] at ok
      exact ⟨_, ne, ok.1, by cases h; rfl⟩

/-- NOT ANYWHERE THE AGENT MAY NOT WRITE. Everything that is written passed the rule for the agent's own files, so what
Path.lean proves holds for it too: no protected folder and no key file. And git runs nothing that came with it. -/
theorem written_is_allowed {P : Policy} {resolve : Path → Path} {base name p : Path} {member : String}
    (h : fate P resolve base name member = .written p) :
    ∃ asked, pathAllowed P resolve base asked = true
      ∧ gitProgram P.fold ((resolve (join base asked)).drop base.length) = false := by
  simp only [fate] at h
  split at h
  · cases h
  · split at h
    · cases h
    · rename_i ok
      simp only [not_or, Bool.not_eq_false, Bool.not_eq_true] at ok
      exact ⟨_, ok.2⟩

end Nonos.Repo
