/-
  Runs the model of Guess.lean on the cases of tests/test_formal_guess.py.

    G one - before count        the next `count` tokens, written one by one
    G guess - before guesses    one pass for each guess
    G again - before guesses    the same, and a guess that was partly wrong is computed a second time

  Tokens are split by commas, guesses by ';', and "-" is empty. The answer has the same form.
-/
import NonosFormal.Guess

namespace Nonos.GuessCase

open Nonos.Guess

/-- The number of token `t` after `ctx`, the same sum as `numbers_after` in formal/real/guess_model.h. -/
def number (ctx : List Tok) (t : Nat) : Nat :=
  let h := ctx.foldl (fun h x => (h * 131 + x + 7) % 1000003) 17
  (h * (t + 3) + t * t * 31) % 10007 * 12 + t

/-- Temperature 0: the token with the highest number. -/
def next (ctx : List Tok) : Tok :=
  (List.range 12).foldl (fun best t => if number ctx best < number ctx t then t else best) 0

def eog (t : Tok) : Bool := decide (10 ≤ t)

def parseTokens (s : String) : Option (List Tok) :=
  if s = "-" then some [] else (s.splitOn ",").mapM String.toNat?

def showTokens (ts : List Tok) : String := ",".intercalate (ts.map toString)

def pass (again : Bool) (ctx draft : List Tok) : List Tok :=
  let new := accept (fun i => next (ctx ++ draft.take i)) eog draft
  if again && new.length < draft.length + 1 then replay (fun i => next (ctx ++ new.take i)) new else new

def passes (again : Bool) : List Tok → List (List Tok) → List (List Tok)
  | _, [] => []
  | ctx, d :: ds => let new := pass again ctx d; new :: passes again (ctx ++ new) ds

def eval (way before guesses : String) : Option String := do
  let ctx ← parseTokens before
  let out ← match way with
    | "one" => do pure ((greedy next ctx (← guesses.toNat?)).map ([·]))
    | "guess" => do pure (passes false ctx (← (guesses.splitOn ";").mapM parseTokens))
    | "again" => do pure (passes true ctx (← (guesses.splitOn ";").mapM parseTokens))
    | _ => none
  pure (";".intercalate (out.map showTokens))

end Nonos.GuessCase
