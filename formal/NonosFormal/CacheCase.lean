/-
  Runs the model of Cache.lean on the cases of tests/test_formal_cache.py.

    C layers experts slots pass;pass;...     a pass is layer/picks/fills, picks are 3,5,3 and fills 3:0,5:1

  The fills are the slots the engine chose. The model checks that each choice was allowed and follows it. For each pass it
  prints what each slot holds (layer*experts + expert, -1 for nothing) and the slot of each expert of each layer (-1 for none).
  "refused" means that the engine gave away a slot it must not.
-/
import NonosFormal.Cache

namespace Nonos.CacheCase

open Nonos.Cache

def numbers (s : String) : Option (List Nat) :=
  if s = "-" then some [] else (s.splitOn ",").mapM String.toNat?

def parseFills (s : String) : Option (List (Nat × Nat)) :=
  if s = "-" then some [] else (s.splitOn ",").mapM fun f =>
    match f.splitOn ":" with
    | [e, s] => do pure (← e.toNat?, ← s.toNat?)
    | _ => none

def showOpt : Option Nat → String
  | none => "-1"
  | some v => toString v

def showTables (layers experts slots : Nat) (t : Tables) : String :=
  let held := (List.range slots).map fun s => showOpt ((t.keyOf s).map fun k => k.1 * experts + k.2)
  let where_ := (List.range layers).flatMap fun l => (List.range experts).map fun e => showOpt (t.slotOf (l, e))
  ",".intercalate held ++ "/" ++ ",".intercalate where_

/-- The same tables as lists, so that a long run of passes stays quick to ask. -/
def settle (layers experts slots : Nat) (t : Tables) : Tables :=
  let held := ((List.range slots).map t.keyOf).toArray
  let slot := ((List.range (layers * experts)).map fun i => t.slotOf (i / experts, i % experts)).toArray
  { keyOf := fun s => (held[s]?).join
    slotOf := fun k => if k.1 < layers ∧ k.2 < experts then (slot[k.1 * experts + k.2]?).join else none }

def run (layers experts slots : Nat) : Tables → List String → Option (List String)
  | _, [] => some []
  | t, p :: ps =>
    match p.splitOn "/" with
    | [l, picks, fills] => do
      let l ← l.toNat?
      let picks := (← numbers picks).map (l, ·)
      let fills := (← parseFills fills).map fun f => ((l, f.1), f.2)
      match fill slots picks t fills with
      | none => pure ["refused"]
      | some u =>
        let u := settle layers experts slots u
        pure (showTables layers experts slots u :: (← run layers experts slots u ps))
    | _ => none

def eval (layers experts slots passes : String) : Option String := do
  let (l, e, s) := (← layers.toNat?, ← experts.toNat?, ← slots.toNat?)
  pure (";".intercalate (← run l e s start (passes.splitOn ";")))

end Nonos.CacheCase
