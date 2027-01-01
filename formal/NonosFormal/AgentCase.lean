/-
  Runs the models of Fit.lean, Repo.lean and Job.lean on the cases of tests/test_formal_keeps.py.

    F limit line keep messages   a message is role:whole:short:stub, its lengths as they are and after each way to shorten it.
                                 Role c is a call, r a result, u the user, o any other, and g:length:n:0 is the line that n
                                 messages are gone. Prints what is left as place:level, and +n for that line.
    W home protected fold base name member resolved     where a file of an archive lands: a path, "left out" or "nothing".
                                 Every field is in hex, as for P in Main.lean.
    J events                     p:text for a piece of part p, with the text in hex, and n for any other event.
-/
import NonosFormal.Fit
import NonosFormal.Repo
import NonosFormal.Job

namespace Nonos.AgentCase

def parseMsg (s : String) (id : Nat) : Option Fit.Msg := do
  let [role, whole, short, stub] := s.splitOn ":" | none
  if role = "g" then
    let size ← whole.toNat?
    return { id, role := .other, whole := size, short := size, stub := size, gone := ← short.toNat? }
  let role : Fit.Role ← match role with
    | "c" => some .call | "r" => some .result | "u" => some .user | "o" => some .other | _ => none
  pure { id, role, whole := ← whole.toNat?, short := ← short.toNat?, stub := ← stub.toNat? }

def evalFit (limit line keep msgs : String) : Option String := do
  let ms ← ((msgs.splitOn ",").zipIdx).mapM fun (s, i) => parseMsg s i
  let out := Fit.fit (← limit.toNat?) (← line.toNat?) (← keep.toNat?) ms
  pure (",".intercalate (out.map fun m => if m.gone > 0 then s!"+{m.gone}" else s!"{m.id}:{m.level}"))

def evalFate (P : Path.Policy) (base name : Path.Path) (member : String) (resolved : Option Path.Path) : String :=
  match Repo.fate P (fun p => resolved.getD p) base name member with
  | .nothing => "nothing"
  | .leftOut => "left out"
  | .written p => "/" ++ "/".intercalate p

def evalLog (unhex : String → Option String) (events : String) : Option String := do
  let log ← (events.splitOn ",").mapM fun e => match e.splitOn ":" with
    | [p, text] => do pure (Job.Event.piece (← p.toNat?) (← unhex text).toList)
    | [n] => Job.Event.other <$> n.toNat?
    | _ => none
  pure (",".intercalate ((Job.coalesce log).map fun
    | .piece p text => s!"{p}:{String.ofList text}"
    | .other n => toString n))

end Nonos.AgentCase
