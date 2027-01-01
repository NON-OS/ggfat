/-
  Runs the model of Reads.lean on the cases of tests/test_formal_reads.py.

    D align piece part start:total,start:total,...

  For each range it prints what is asked of the disk, as offset:bytes. The range is cut into parts first (0 for no parts),
  because a GPU with its own memory gets a big range in several parts, and each part into pieces.
-/
import NonosFormal.Reads

namespace Nonos.ReadsCase

open Nonos.Reads

def requests (align piece part start total : Nat) : List (Nat × Nat) :=
  (pieces (if part = 0 then max total 1 else part) total).flatMap fun p =>
    (pieces piece p.2).map fun q => blocks align (start + p.1 + q.1) q.2

def eval (align piece part ranges : String) : Option String := do
  let (a, p, m) := (← align.toNat?, ← piece.toNat?, ← part.toNat?)
  let rs ← (ranges.splitOn ",").mapM fun r =>
    match r.splitOn ":" with
    | [s, t] => do pure (requests a p m (← s.toNat?) (← t.toNat?))
    | _ => none
  pure (",".intercalate (rs.flatten.map fun r => s!"{r.1}:{r.2}"))

end Nonos.ReadsCase
