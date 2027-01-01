/-
  Trimming a long conversation keeps the rules, the task, what the user wrote and the newest result.

  Models `fit` and `_drop_oldest` of server/context.py: which messages are shortened, and which go. What a shortened text looks
  like is not modeled, only how long it is.
-/
namespace Nonos.Fit

inductive Role where
  | call | result | user | other
  deriving DecidableEq, Repr

/-- A message with its length whole, cut to head and tail, and cut to a stub. `gone` stands for the line that says how many
messages were taken out. -/
structure Msg where
  id : Nat
  role : Role
  whole : Nat
  short : Nat
  stub : Nat
  level : Nat := 0
  gone : Nat := 0
  deriving DecidableEq, Repr

def Msg.size (m : Msg) : Nat := if m.level = 0 then m.whole else if m.level = 1 then m.short else m.stub

/-- Only calls and results are ever shortened, and only when that makes them shorter. -/
def cut (l : Nat) (m : Msg) : Msg :=
  if (m.role = .call ∨ m.role = .result) ∧ ({ m with level := l } : Msg).size < m.size then { m with level := l } else m

def total (ms : List Msg) : Nat := (ms.map Msg.size).sum
/-- 3.2 characters to a token. -/
def tokens (chars : Nat) : Nat := 5 * chars / 16 + 1

/-- Shortens one message after the other. Before each one it looks whether `goal` is reached: then it is done. `beside` is
the length of all other messages. -/
def sweep (l goal : Nat) : Nat → List Msg → List Msg × Bool
  | _, [] => ([], false)
  | beside, m :: ms =>
    if tokens (beside + total (m :: ms)) ≤ goal then (m :: ms, true)
    else ((cut l m) :: (sweep l goal (beside + (cut l m).size) ms).1, (sweep l goal (beside + (cut l m).size) ms).2)

/-- The same for the first `k` messages, unless an earlier stage was enough. -/
def stage (l goal head k : Nat) (s : List Msg × Bool) : List Msg × Bool :=
  if s.2 then s else
    let w := sweep l goal (head + total (s.1.drop k)) (s.1.take k)
    (w.1 ++ s.1.drop k, w.2)

def isResult (m : Msg) : Bool := m.role == .result

/-- Takes out the oldest steps, a call with its results, until `room` is enough. Returns what the user wrote among them, the
number of messages that went, and what is left. The last six messages and the newest step stay. -/
def dropSteps (goal : Nat) : Nat → Nat → List Msg → List Msg × Nat × List Msg
  | 0, _, ms => ([], 0, ms)
  | _ + 1, _, [] => ([], 0, [])
  | fuel + 1, room, m :: ms =>
    let step := m :: ms.takeWhile isResult
    let left := ms.dropWhile isResult
    if (m :: ms).length ≤ 6 ∨ room ≤ goal ∨ left.length < 2 then ([], 0, m :: ms)
    else if m.role = .user then
      let r := dropSteps goal fuel room left
      (step ++ r.1, r.2)
    else
      let r := dropSteps goal fuel (room - tokens (total step)) left
      (r.1, step.length + r.2.1, r.2.2)

/-- `line` is the length of the line about the messages that went, without their number. -/
def dropOldest (goal line : Nat) (head ms : List Msg) : List Msg :=
  if tokens (total head + total ms) ≤ goal then ms else
    let (before, rest) := match ms with
      | m :: rest => if m.gone > 0 then (m.gone, rest) else (0, m :: rest)
      | [] => (0, [])
    let r := dropSteps goal rest.length (tokens (total head) + tokens (total rest)) rest
    if r.2.1 = 0 then ms else
      let n := before + r.2.1
      let size := line + (toString n).length
      { id := 0, role := .other, whole := size, short := size, stub := size, gone := n } :: (r.1 ++ r.2.2)

/-- How many messages come before the newest result. -/
def newest (ms : List Msg) : Nat :=
  if ms.any isResult then ms.length - 1 - (ms.reverse.takeWhile (!isResult ·)).length else ms.length - 1

/-- The messages after the first `keep`, once the request is too long. -/
def trim (limit line : Nat) (head rest : List Msg) : List Msg :=
  let start := tokens (total head)
  let goal := start + (limit - start) * 3 / 5
  let s := stage 2 goal (total head) (newest rest)
    (stage 1 goal (total head) (newest rest) (stage 1 goal (total head) (rest.length - 6) (rest, false)))
  if s.2 then s.1 else (sweep 1 limit (total head) (dropOldest goal line head s.1)).1

def fit (limit line keep : Nat) (ms : List Msg) : List Msg :=
  if tokens (total ms) ≤ limit then ms else ms.take keep ++ trim limit line (ms.take keep) (ms.drop keep)

end Nonos.Fit
