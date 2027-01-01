/-
  Runs the model of Split.lean on what the engine did in tests/test_formal_split.py.

    S slots pass;pass;...     a pass is layer/picks/fills, as in CacheCase.lean

  For each pass it prints the slot of each pick in pass A and in pass B (-1 for none), from its own tables and the slots
  the engine chose for the missing experts. "refused" when a choice was not allowed, "left out" when a pick is in no pass.
-/
import NonosFormal.Split
import NonosFormal.CacheCase

namespace Nonos.SplitCase

open Nonos.Cache Nonos.CacheCase

def run (slots : Nat) : Tables → List String → Option (List String)
  | _, [] => some []
  | t, p :: ps =>
    match p.splitOn "/" with
    | [l, picks, fills] => do
      let l ← l.toNat?
      let picks := (← numbers picks).map (l, ·)
      let fs := (← parseFills fills).map fun f => ((l, f.1), f.2)
      match fill slots picks t fs with
      | none => pure ["refused"]
      | some u =>
        if picks.any fun p => (passA t p).isNone && (passB fs p).isNone then pure ["left out"]
        else
          let row := fun (f : Key → Option Nat) => ",".intercalate (picks.map (showOpt ∘ f))
          pure ((row (passA t) ++ "/" ++ row (passB fs)) :: (← run slots (settle 8 64 slots u) ps))
    | _ => none

def eval (slots passes : String) : Option String := do
  pure (";".intercalate (← run (← slots.toNat?) start (passes.splitOn ";")))

end Nonos.SplitCase
