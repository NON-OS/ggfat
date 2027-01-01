/-
  Runs the models of Budget.lean and Slots.lean on the cases of tests/test_formal_budget.py.

    M chunk mib ubatch size usual big calls      usual and big: the working memory of the usual and of the big chunks. A call is
                                                 its number of tokens, with ! when it is stopped. After each call it prints
                                                 on:cache:work:how often the cache was made, and at the end the most that was ever held.
    B size split splits align used zero group;group...   a group is layers/experts/host bytes/single scales/bytes of an expert
                                                 of each tensor/rows of each scale. It prints the slots of each group.
-/
import NonosFormal.Budget
import NonosFormal.Slots

namespace Nonos.BudgetCase

open Nonos.Budget Nonos.Slots

def evalCalls (chunk mib ubatch size usual big calls : String) : Option String := do
  let p := Plan.make (← chunk.toNat?) (← mib.toNat?) (← ubatch.toNat?) (← size.toNat?)
  let (usual, big) := (← usual.toNat?, ← big.toNat?)
  let W := fun n => if n = p.ubatch then big else usual
  let cs ← (calls.splitOn ",").mapM fun c => do pure (← (c.replace "!" "").toNat?, c.endsWith "!")
  let (last, out) := cs.foldl (init := (start p W, #[])) fun (s, out) c =>
    let s := pass p W s c.1 c.2
    (s, out.push s!"{if s.on then 1 else 0}:{s.mem.cache}:{s.mem.work}:{s.made}")
  pure (",".intercalate out.toList ++ s!",{last.mem.peak}")

def pad (align n : Nat) : Nat := (n + align - 1) / align * align

def numbers (s : String) : Option (List Nat) := if s = "-" then some [] else (s.splitOn ",").mapM String.toNat?

def evalSlots (size split splits align used zero groups : String) : Option String := do
  let (size, split, splits) := (← size.toNat?, ← split.toNat?, ← splits.toNat?)
  let (align, used, zeros) := (← align.toNat?, ← used.toNat?, ← zero.toNat?)
  let gs ← (groups.splitOn ";").mapM fun g =>
    match g.splitOn "/" with
    | [l, e, h, n, ts, rs] => do pure (← l.toNat?, ← e.toNat?, ← h.toNat?, ← n.toNat?, ← numbers ts, ← numbers rs)
    | _ => none
  let hosts := (gs.map fun g => g.2.2.1).sum
  let one := fun (layers, experts, host, single, tensors, rows) =>
    let bytes := fun n => ((tensors ++ rows.map (· * 4)).map fun b => pad align (b * (n + zeros + 1))).sum + single * pad align 4
    slots bytes (share size split splits host hosts) (layers * experts) used
  pure (",".intercalate (gs.map fun g => toString (one g)))

end Nonos.BudgetCase
