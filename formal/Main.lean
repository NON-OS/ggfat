/-
  `check`: runs the model on test cases.

  `lake exe check`        runs a few built-in cases and prints a summary.
  `lake exe check diff`   reads cases on stdin, one per line, and prints one
                          verdict line per case ("1" or "0", or a string of
                          them for a trace). Unparsable lines print "E".

  Every field is the hex of its UTF-8 bytes, so any string (spaces, tabs,
  unicode, newlines) passes through unchanged. An empty field is "-".

    P home protected fold root input resolved      path_allowed
        protected: newline-separated paths relative to home, e.g. ".ssh"
        fold:      lines "component<TAB>folded" for components whose case
                   folding is not plain ASCII lowercase (the caller supplies
                   them; everything else is ASCII-lowercased)
        resolved:  "-" means the model resolves nothing (resolve = id);
                   otherwise the absolute path the OS resolved input to.
    R home protected bans fold root                project_folder accepts root
    A tool auto tainted          auto, tainted: "0" or "1" (not hex)
    T auto call,call,... tainted   decisions along a trace, from untainted when the last field is left out;
                                 a call is hex(tool):ran:flagged with bits
    I tool                       is_tainting
    N mode host port             port in decimal (not hex)
    G way - before guesses       passes over guessed tokens, see NonosFormal/GuessCase.lean
    C layers experts slots passes   slots the cache gave away, see NonosFormal/CacheCase.lean
    S slots passes               the two passes of split work, see NonosFormal/SplitCase.lean
    D align piece part ranges    requests to the disk, see NonosFormal/ReadsCase.lean
    M ..., B ...                 memory of the expert cache, see NonosFormal/BudgetCase.lean
    K ..., U ...                 a saved reading, see NonosFormal/SavedCase.lean
    F ..., W ..., J ...          conversation, archive and log of a job, see NonosFormal/AgentCase.lean
    L speed bytes tokens         the highest speed, in thousandths of a token a second, see NonosFormal/Limits.lean
-/
import NonosFormal.Path
import NonosFormal.Approval
import NonosFormal.Network
import NonosFormal.GuessCase
import NonosFormal.CacheCase
import NonosFormal.SplitCase
import NonosFormal.ReadsCase
import NonosFormal.BudgetCase
import NonosFormal.SavedCase
import NonosFormal.AgentCase
import NonosFormal.Limits

open Nonos

def hexVal (c : Char) : Option Nat :=
  if '0' ≤ c ∧ c ≤ '9' then some (c.toNat - '0'.toNat)
  else if 'a' ≤ c ∧ c ≤ 'f' then some (c.toNat - 'a'.toNat + 10)
  else if 'A' ≤ c ∧ c ≤ 'F' then some (c.toNat - 'A'.toNat + 10)
  else none

def unhexBytes : List Char → Option (List UInt8)
  | [] => some []
  | a :: b :: rest => do
    let hi ← hexVal a
    let lo ← hexVal b
    let tl ← unhexBytes rest
    pure ((hi * 16 + lo).toUInt8 :: tl)
  | [_] => none

def unhex (s : String) : Option String :=
  if s = "-" then some ""
  else do
    let bs ← unhexBytes s.toList
    String.fromUTF8? (ByteArray.mk bs.toArray)

def parseBit : String → Option Bool
  | "0" => some false
  | "1" => some true
  | _ => none

def bit (b : Bool) : String := if b then "1" else "0"

def parseNat (s : String) : Option Nat :=
  if s.isEmpty || s.length > 9 then none
  else s.toList.foldlM (fun acc c =>
    if '0' ≤ c ∧ c ≤ '9' then some (acc * 10 + (c.toNat - '0'.toNat)) else none) 0

/-- Strict dotted quad: four decimal fields, 0..255, no leading zeros. -/
def parseOctet (s : String) : Option Nat := do
  let n ← parseNat s
  if n > 255 then none
  else if s.length > 1 && s.toList.head? = some '0' then none
  else some n

def parseIPv4 (s : String) : Option (Nat × Nat × Nat × Nat) :=
  match s.splitOn "." with
  | [a, b, c, d] => do
    pure (← parseOctet a, ← parseOctet b, ← parseOctet c, ← parseOctet d)
  | _ => none

def absPath (s : String) : Path.Path := Path.normalize (Path.rawComps s)

def relPaths (s : String) : List Path.Path :=
  (s.splitOn "\n").filter (· ≠ "") |>.map (fun p => Path.normalize (Path.rawComps p))

def asciiLower (s : String) : String := String.ofList (s.toList.map Char.toLower)

def foldWith (table : String) : Path.Comp → Path.Comp :=
  let pairs := (table.splitOn "\n").filterMap fun l =>
    match l.splitOn "\t" with
    | [a, b] => some (a, b)
    | _ => none
  fun c => match pairs.lookup c with
    | some f => f
    | none => asciiLower c

def evalLine (line : String) : Option String :=
  match line.splitOn " " with
  | ["P", home, prot, fold, root, input, resolved] => do
    let home ← unhex home
    let prot ← unhex prot
    let fold ← unhex fold
    let root ← unhex root
    let input ← unhex input
    let resolved ← unhex resolved
    let P : Path.Policy := { home := absPath home, protectedRel := relPaths prot, fold := foldWith fold }
    let resolve : Path.Path → Path.Path :=
      if resolved = "" then id else fun _ => absPath resolved
    pure (bit (Path.pathAllowed P resolve (absPath root) input))
  | ["R", home, prot, bans, fold, root] => do
    let home ← unhex home
    let prot ← unhex prot
    let bans ← unhex bans
    let fold ← unhex fold
    let root ← unhex root
    let P : Path.Policy := { home := absPath home, protectedRel := relPaths prot, rootBansRel := relPaths bans,
                             fold := foldWith fold }
    pure (bit (Path.rootOk P (absPath root)))
  | ["A", tool, auto, tainted] => do
    let tool ← unhex tool
    let auto ← parseBit auto
    let tainted ← parseBit tainted
    pure (bit (Approval.needsApproval (Approval.Tool.ofString tool) auto tainted))
  | "T" :: auto :: calls :: start => do
    let auto ← parseBit auto
    let tainted ← match start with
      | [] => some false
      | [t] => parseBit t
      | _ => none
    let cs ← (calls.splitOn ",").filter (· ≠ "") |>.mapM fun c =>
      match c.splitOn ":" with
      | [t, r, f] => do
        pure ({ tool := Approval.Tool.ofString (← unhex t), ran := ← parseBit r,
                flagged := ← parseBit f } : Approval.Call)
      | _ => none
    let ds := Approval.decisions auto tainted cs
    pure (String.join (ds.map bit))
  | ["I", tool] => do
    let tool ← unhex tool
    pure (bit (Approval.isTainting (Approval.Tool.ofString tool)))
  | ["N", mode, host, port] => do
    let mode ← unhex mode
    let host ← unhex host
    let port ← parseNat port
    match Network.NetMode.ofString mode, parseIPv4 host with
    | some m, some (a, b, c, d) => pure (bit (Network.netAllowed m ⟨a, b, c, d, port⟩))
    | _, _ => pure "0"   -- unknown mode or not an address: closed
  | ["G", way, _, before, guesses] => GuessCase.eval way before guesses
  | ["C", layers, experts, slots, passes] => CacheCase.eval layers experts slots passes
  | ["S", slots, passes] => SplitCase.eval slots passes
  | ["D", align, piece, part, ranges] => ReadsCase.eval align piece part ranges
  | ["M", chunk, mib, ubatch, size, usual, big, calls] => BudgetCase.evalCalls chunk mib ubatch size usual big calls
  | ["B", size, split, splits, align, used, zero, groups] => BudgetCase.evalSlots size split splits align used zero groups
  | "K" :: now :: saves => SavedCase.evalSaves now saves
  | ["U", known, now] => SavedCase.evalNews known now
  | ["F", limit, line, keep, msgs] => AgentCase.evalFit limit line keep msgs
  | ["W", home, prot, fold, base, name, member, resolved] => do
    let P : Path.Policy := { home := absPath (← unhex home), protectedRel := relPaths (← unhex prot), fold := foldWith (← unhex fold) }
    let resolved ← unhex resolved
    pure (AgentCase.evalFate P (absPath (← unhex base)) (absPath (← unhex name)) (← unhex member)
      (if resolved = "" then none else some (absPath resolved)))
  | ["L", speed, bytes, tokens] => Limits.eval speed bytes tokens
  | ["J", events] => AgentCase.evalLog unhex events
  | _ => none

def stripEol (s : String) : String :=
  String.ofList ((s.toList.reverse.dropWhile (fun c => c = '\n' || c = '\r')).reverse)

partial def diffLoop (stdin : IO.FS.Stream) (stdout : IO.FS.Stream) : IO Unit := do
  let line ← stdin.getLine
  if line.isEmpty then return
  let l := stripEol line
  if l.isEmpty then
    diffLoop stdin stdout
  else
    stdout.putStrLn ((evalLine l).getD "E")
    diffLoop stdin stdout

def hex (s : String) : String :=
  if s.isEmpty then "-" else
  String.join (s.toUTF8.toList.map fun b =>
    let d := fun (n : Nat) => if n < 10 then Char.ofNat (48 + n) else Char.ofNat (87 + n)
    String.ofList [d (b.toNat / 16), d (b.toNat % 16)])

/-- Built-in cases: (description, line, expected verdict). -/
def selfCases : List (String × String × String) :=
  let prot := hex ".ssh\n.gnupg\nLibrary/Keychains\n.aws\n.config/gh"
  let p := fun (root input resolved : String) =>
    s!"P {hex "/h"} {prot} - {hex root} {hex input} {hex resolved}"
  let r := fun (root : String) =>
    s!"R {hex "/h"} {prot} {hex "Library\nlocal-ai/models"} - {hex root}"
  [ ("child of root", p "/h/a/b" "x/y.txt" "", "1"),
    ("dotdot escape", p "/h/a/b" "../../etc/passwd" "", "0"),
    ("string prefix sibling", p "/h/a/b" "/h/a/bc/x" "", "0"),
    ("dotdot refused even if inside", p "/h/a/b" "c/../d" "", "0"),
    ("backslash dotdot refused", p "/h/a/b" "c\\..\\d" "", "0"),
    ("protected under root", p "/h/.config" "gh/hosts.yml" "", "0"),
    ("protected, other case", p "/h/.config" "GH/hosts.yml" "", "0"),
    ("secret file name", p "/h/a" "id.pem" "", "0"),
    ("secret file name, upper", p "/h/a" "id.PEM" "", "0"),
    ("secret folder name", p "/h/a" "x.key/notes" "", "0"),
    ("root ok", r "/h/a", "1"),
    ("root is home", r "/h", "0"),
    ("root outside home", r "/etc", "0"),
    ("root in Library", r "/h/Library/x", "0"),
    ("root in Library, other case", r "/h/library/x", "0"),
    ("root is .ssh, other case", r "/h/.SSH", "0"),
    ("root contains .ssh", r "/h", "0"),
    ("symlink out", p "/h/a" "link/x" "/etc/x", "0"),
    ("symlink in", p "/h/a" "link/x" "/h/a/real/x", "1"),
    ("manual run", s!"A {hex "run"} 0 0", "1"),
    ("auto run clean", s!"A {hex "run"} 1 0", "0"),
    ("auto run tainted", s!"A {hex "run"} 1 1", "1"),
    ("read_file tainted", s!"A {hex "read_file"} 0 1", "0"),
    ("trace", s!"T 1 {hex "run"}:1:0,{hex "web_fetch"}:1:0,{hex "read_file"}:1:0,{hex "edit_file"}:1:0", "0001"),
    ("refused fetch does not taint", s!"T 1 {hex "web_fetch"}:0:0,{hex "run"}:1:0", "00"),
    ("flagged output taints", s!"T 1 {hex "read_file"}:1:1,{hex "write_file"}:1:0", "01"),
    ("tor ok", s!"N {hex "tor"} {hex "127.0.0.1"} 9050", "1"),
    ("tor other port", s!"N {hex "tor"} {hex "127.0.0.1"} 9051", "0"),
    ("off", s!"N {hex "off"} {hex "127.0.0.1"} 9050", "0"),
    ("tor remote", s!"N {hex "tor"} {hex "8.8.8.8"} 9050", "0"),
    ("one by one", "G one - 1,2,3 4", "2;5;2;0"),
    ("right, wrong and no guess", "G guess - 1,2,3 2,1;-;4,4", "2,5;2;0"),
    ("end of answer inside a guess", "G guess - 1,2,3,2,5,2,0,4,4,4 11,11,5", "11"),
    ("a slot is given away", "C 1 3 2 0/0,1/0:0,1:1;0/2,1/2:0", "0,1/0,1,-1;2,1/-1,1,0"),
    ("the slot of a picked expert is not", "C 1 3 2 0/0,1/0:0,1:1;0/2,1/2:1", "0,1/0,1,-1;refused"),
    ("cached in pass A, read in for pass B", "S 2 0/0/0:0;0/0,1/1:1", "-1/0;0,-1/-1,1"),
    ("a pick in no pass", "S 2 0/0,1/0:0", "left out"),
    ("two pieces in whole blocks", "D 8 10 0 3:15", "0:16,8:16"),
    ("a long prompt and back", "M 1024 1 8192 5000000 10 80 5000,1", "1:1048576:80:2,0:5000000:10:3,5000010"),
    ("slots for two groups", "B 1000 1 1 8 2 0 2/8/100/0/10/-;2/8/300/0/50/-", "16,13"),
    ("a saved reading for this setup", "K 1 1.5/1.5/1.5", "5"),
    ("an old description beside a new state", "K 1 1.5/1.5/1.5 1.6/1.5/1.6", "refused"),
    ("one file changed and one deleted", "U a:1,b:2,c:3 a:1,b:4", "b:4,c:-"),
    ("the old result is cut, the newest is not", "F 590 90 1 o:100:100:100,c:20:20:20,r:900:100:50,c:20:20:20,r:900:100:50", "0:0,1:0,2:1,3:0,4:0"),
    ("a file of a repository", s!"W {hex "/h"} {prot} - {hex "/h/p"} {hex "tool"} {hex "t-1/src/a.py"} -", "/h/p/tool/src/a.py"),
    ("a file that wants out", s!"W {hex "/h"} {prot} - {hex "/h/p"} {hex "tool"} {hex "t-1/../../a.py"} -", "left out"),
    ("a git hook", s!"W {hex "/h"} {prot} - {hex "/h/p"} {hex "tool"} {hex "t/.Git/hooks/x"} -", "left out"),
    ("pieces of a reply", s!"J 0:{hex "ab"},0:{hex "c"},1:{hex "d"},7,1:{hex "e"}", "0:abc,1:d,7,1:e"),
    ("7.7 GB for a token at 153 GB a second", "L 153000000000 7700000000 1", "19870") ]

def main (args : List String) : IO UInt32 := do
  match args with
  | ["diff"] =>
    diffLoop (← IO.getStdin) (← IO.getStdout)
    return 0
  | [] =>
    let mut bad := 0
    for (name, line, want) in selfCases do
      let got := (evalLine line).getD "E"
      if got != want then
        IO.println s!"FAIL {name}: got {got}, want {want}"
        bad := bad + 1
    IO.println s!"model self-check: {selfCases.length - bad}/{selfCases.length} cases as expected"
    IO.println "theorems: checked by `lake build` (see NonosFormal/Check.lean for the axiom audit)"
    return (if bad = 0 then 0 else 1)
  | _ =>
    IO.eprintln "usage: check        run the built-in cases\n       check diff   read cases on stdin"
    return 2
