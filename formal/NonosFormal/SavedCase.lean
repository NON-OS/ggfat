/-
  Runs the model of Saved.lean on the cases of tests/test_formal_saved.py.

    K now save save ...       a save is reading/description/state: what was to be saved, and what the killed program left on the
                              disk. A reading is setup.text, - is no file and ? one that does not open. The model looks for a
                              step at which a kill leaves just that, or says "refused". Then: the text that is used, or -.
    U known now               files as path:content. It prints the news, path:content, with - for a deleted file.
-/
import NonosFormal.Saved

namespace Nonos.SavedCase

open Nonos.Saved

abbrev R := Reading Nat Nat

def parseReading (s : String) : Option R :=
  match s.splitOn "." with
  | [a, b] => do pure ⟨← a.toNat?, ← b.toNat?⟩
  | _ => none

def parseSave (s : String) : Option (R × Disk R) :=
  match s.splitOn "/" with
  | [r, what, state] => do
    let w ← if what = "-" then pure File.missing else if what = "?" then pure File.cut else File.whole <$> parseReading what
    let st ← if state = "-" then pure none else some <$> parseReading state
    pure (← parseReading r, ⟨w, st⟩)
  | _ => none

def evalSaves (now : String) (saves : List String) : Option String := do
  let saves ← saves.mapM parseSave
  let now ← now.toNat?
  let last := saves.foldl (init := some (⟨.missing, none⟩ : Disk R)) fun d s => do
    let d ← d
    let k ← (List.range 5).find? fun k => keep d s.1 k = s.2
    pure (keep d s.1 k)
  pure (match last with
    | none => "refused"
    | some d => match use d now with
      | none => "-"
      | some t => toString t)

def parseFiles (s : String) : Option (List (String × Nat)) :=
  if s = "-" then some [] else (s.splitOn ",").mapM fun f =>
    match f.splitOn ":" with
    | [p, h] => do pure (p, ← h.toNat?)
    | _ => none

def evalNews (known now : String) : Option String := do
  let (known, now) := (← parseFiles known, ← parseFiles now)
  let out := (news known fun p => now.lookup p).map fun f => f.1 ++ ":" ++ (match f.2 with | none => "-" | some h => toString h)
  pure (if out.isEmpty then "-" else ",".intercalate out)

end Nonos.SavedCase
