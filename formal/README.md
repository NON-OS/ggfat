# Formal models of GGFAT's safety policy and of parts of its engine

This folder is a Lean 4 project. It states rules of the program as small
functions, proves properties of those functions, and builds an executable
that Python tests use to check the models against the real code: the agent's
safety policy in `server/sandbox.py` (`path_allowed`, `seatbelt_profile`) and
`server/safety.py` (`needs_approval`, `is_tainting`), what is kept of a project
in `server/project_memory.py`, how a repository is unpacked (`server/repo_fetch.py`), how a
long conversation is trimmed (`server/context.py`), the saved log of a job (`server/jobstore.py`), and two parts of the engine, the loop that checks guessed tokens (`common/sampling.cpp` of
llama.cpp) and the expert cache (`src/llama-moe-cache.cpp`).

The engine as a whole is not verified. Models of the parts named here are.

Plain Lean core only, no Mathlib. The toolchain is pinned in
`lean-toolchain` (Lean 4.36.0), so a machine with that toolchain builds
offline in a few seconds.

## How to check it

    cd formal && lake build && lake exe check

`lake build` compiles every proof. It fails if a proof is missing or wrong.
`NonosFormal/Check.lean` also runs an axiom audit on every main theorem: the
build stops if any of them depends on an axiom other than the three in Lean
core (`propext`, `Quot.sound`, `Classical.choice`). A `sorry` shows up there
as the axiom `sorryAx`, and `native_decide` as an extra axiom, so neither can
slip in. The build log also prints `#print axioms` for the headline theorems.

`lake exe check` runs the model on a few dozen fixed cases and says whether
each verdict is the expected one.

The differential tests, from the repository root:

    PYTHONPATH=tests python3 -m unittest test_formal_diff test_formal_agent test_formal_guess test_formal_cache test_formal_split test_formal_reads test_formal_budget test_formal_stops test_formal_saved test_formal_repo test_formal_fit test_formal_job test_formal_limits -v

The tests of the engine compile its real C++, so they need a C++ compiler and
the llama.cpp folder that `engine/build.sh` clones, or `LLAMA_SRC=folder` with
the same commit in it. Without them they are skipped and say so.

## What is proved

Paths (`NonosFormal/Path.lean`). A path is a list of components below `/`.
`normalize` drops empty and `.` pieces and lets `..` remove one component
(nothing happens at `/`). Symlink resolution is a function `resolve` that the
theorems take as an argument, so they hold for any resolution whatsoever.

- `allowed_inside_root`: if `path_allowed` says yes, the resolved path has
  the root as a component prefix.
- `allowed_not_protected` and `allowed_not_protected_folded`: an allowed
  path never has a protected location (`~/.ssh`, `~/.gnupg`,
  `~/Library/Keychains`, `~/.aws`, `~/.config/gh`, plus whatever else the
  code lists) as a component prefix, compared exactly or after folding case.
- `allowed_not_secret` and `allowed_file_name_not_secret`: no component
  below the root, the file name included, ends in `.key`, `.pem` or `.seed`.
- `allowed_inside_home`: with a root that `project_folder` accepts, an
  allowed path is inside home and the root is not home itself.
- `root_apart_from_protected`: a root that `project_folder` accepts is never
  a protected or banned folder (`~/Library`, `~/local-ai/models`), inside one
  or around one, compared after folding case.
- `dotdot_cannot_escape` and `dotdot_relative_allowed_prefix`: an allowed
  relative input never leaves the root lexically. With no symlinks, if the
  normalized join of root and input is allowed, the root is its prefix.
- `climb_bounded` and `dotdot_climbs_only_through_ancestors`: even without
  the policy, each `..` climbs at most one level, so a lexical walk can only
  leave the root by passing through one of its ancestors.
- `normalize_normalized` and `normalize_idem`: the output of `normalize`
  has no empty, `.` or `..` pieces, and normalizing twice changes nothing.
- `string_prefix_trick` and `string_prefix_trick_refused`: `/a/bc` starts
  with `/a/b` as a string, but not as a list of components, and the policy
  refuses `/h/a/bc/x` under the root `/h/a/b`. `real_child_accepted` shows
  the check is not vacuous.

Approval and taint (`NonosFormal/Approval.lean`). A job is a list of calls.
Each call records its tool, whether it ran (a refused call does not), and
whether its output was flagged as instruction-like. Taint becomes true when a
call that ran is a `web_fetch` or a `get_repo`, or was flagged, and is never cleared.

- `taint_monotone` and `taint_monotone_index`: taint never goes from true
  back to false along any trace.
- `after_taint_mutating_needs_approval`: after any tainting call at
  position i, every mutating call at a later position needs approval, for
  both values of auto. `tainted_prefix_forces_approval` says the same for a
  trace split into a tainted prefix and the rest, and
  `tainted_start_forces_approval` for a job that continues a tainted one.
- `manual_mode_needs_approval`: with auto off, every tool in
  NEEDS_APPROVAL needs approval.
- `readonly_never_needs_approval`: `tree`, `search` and `read_file` never
  need approval. `other_never_needs_approval`: neither does an unknown name.
- `auto_untainted_no_approval`, `auto_web_fetch_no_approval` and
  `auto_get_repo_no_approval` state what
  auto mode skips, so nobody reads more into the guarantees than is there:
  with auto on and no taint nothing waits, and `web_fetch` and `get_repo`
  never wait in auto mode.

Network (`NonosFormal/Network.lean`). A destination is an IPv4 address and
a port.

- `off_empty` and `off_denies_all`: under `off` nothing is allowed.
- `tor_singleton` and `tor_allows_iff`: under `tor` the allowed set is
  exactly `127.0.0.1:9050`. `tor_only_9050`: other loopback ports are refused.
- `allowed_is_loopback` and `non_loopback_never_allowed`: no mode ever
  allows a destination outside 127.0.0.0/8.

Guessing (`NonosFormal/Guess.lean`, `GuessRun.lean`). The engine guesses
several tokens, computes them in one pass and keeps the right ones. At
temperature 0 this gives exactly the answer of writing one token at a time.
`next ctx` is the token written after `ctx`, for any function of the whole
text, so samplers that remember and grammars are covered.

- `accept_is_greedy`: the tokens one pass keeps are the next tokens of
  writing one by one, for every guess. `accept_progress`: there is at least
  one, however bad the guess.
- `replay_is_greedy`: the same when a partly wrong guess is computed a second
  time from a checkpoint.
- `guessing_keeps_the_answer`: for any guesser and any number of passes, the
  answer up to its first end-of-answer token is the same.
- `accept_stops_at_end`: an end of answer is the last token a pass keeps,
  unless it was the last guess. Then the loop writes one more token after it,
  and the reader of the tokens has to stop at the end of answer.
- The assumption is `PassAgrees`: a pass over several tokens gives each
  position the same choice as computing the tokens before it one at a time.
  `answer_can_change_without_the_assumption` shows it is needed.

The expert cache (`NonosFormal/Cache.lean`, `CacheRoom.lean`). The cache has
fewer slots than the model has experts, and a pass gives slots away to read in
what it is missing. The theorems take the choice of the slot as given and hold
for every rule of choice, so for the stock rule and the NØNOS rule.

- `fill_good` and `slots_differ`: after any number of passes the two tables
  agree. A slot holds the expert the table says, and no two experts share one.
- `fill` refuses a choice that would give away the slot of an expert this pass
  picked. `picks_are_there`: then every picked expert has its slot when the
  pass is planned, if each missing one was filled.
- `a_slot_is_free`: when a pass picks no more experts than there are slots,
  there is always a slot to give away.

Split work (`NonosFormal/CacheReads.lean`, `Split.lean`). While the missing
experts of a layer are read from the SSD, pass A computes with the cached ones.
Pass B computes the rest when the reads are done, and the two are added.

- `pass_a_reads_right`: while the reads of a pass finish in any order, every
  expert that was cached before it is whole in its slot.
- `all_reads_done`: when all have finished, every expert in the table is.
- `split_is_exactly_once`: every picked expert has a slot in one of the two
  passes and none in the other, and it is the slot the table gives it.
- `split_sum`: so the two passes add up to the result of one pass, for numbers
  where adding zero changes nothing.

Reads (`NonosFormal/Reads.lean`). A range of the model file is read in pieces,
several at a time, and each piece as whole blocks of the disk. For every size
of range and piece:

- `no_gap`: every byte of the range is in a piece. `no_overlap`: a piece ends
  before the next one begins, so no byte is written by two reads.
- `piece_inside` and `inside_the_file`: every piece has at least one byte and
  ends inside the range, and inside the file if the range does.
- `blocks_cover`: the blocks asked of the disk start and end at a block border,
  hold the whole piece and are less than two blocks longer than it. So the
  last request may reach past the end of the file, where the disk gives less.

Memory (`NonosFormal/Budget.lean`, `Slots.lean`). A long prompt is read in big
chunks, which need much working memory. The expert cache shrinks for it and
comes back. `W n` is the working memory for chunks of `n` tokens, and the
theorems hold for any `W`.

- `never_over`: whatever is asked in whatever order, and in the middle of a
  change too, no more is held than the whole cache with the usual working
  memory, or the small cache with the big one. Never both big ones.
- `nothing_on_top`: if the cache lends at least what the big chunks need more,
  a long prompt takes no memory on top. Whether it lends enough is measured.
- `comes_back`: after any history, a call of at most 32 tokens (and at most
  twice the usual chunk) or a stopped one leaves the whole cache.
  `cache_stays`: a call that needs the memory as it is makes no new cache.
- `long_prompt_has_room`: a long prompt runs with the big working memory.
- `slots_fit`, `groups_fit`, `devices_fit`: the slots of a group of layers fit
  in its share, and all shares together in the budget of the cache.

Saved reading (`NonosFormal/Saved.lean`). After a model has read a project, the
state of the engine is kept beside a description of how it was made.

- `description_is_true`: after any number of savings, each killed at any step,
  a description that opens describes the state beside it. `order_matters`: with
  the steps in another order that is false.
- `used_fits`: a state is used only with the setup it was made with, and the
  task goes on from the text it was made from.
- `used_on_the_same`: so it is used only on the same model, engine and settings,
  if the setup tells them apart. That is an assumption, see 14 below.
- `nothing_stale`: every file the model knows is as it read it, or the task is
  told what it is now.

Downloads (`NonosFormal/Repo.lean`). The names in an archive are whatever its
author wrote.

- `writes_inside`: a file of an archive lands below the folder of its
  repository, with no `..` left in the path, or is left out.
- `written_is_allowed`: what is written passed the rule for the agent's own
  files, so the path theorems above hold for it, and it is no git hook and no
  git setting.

Trimming (`NonosFormal/Fit.lean`, `FitKeeps.lean`, `FitNewest.lean`). When a
conversation gets too long for the model, old text is cut or taken out.

- `start_stays`: the rules, what is known of the project and the task stay as
  they are.
- `user_stays`: so does everything the user wrote in between.
- `newest_stays`: the newest result is there, whole or cut to its head and
  tail, if at most four other messages follow it.

Saved jobs (`NonosFormal/Job.lean`). Pieces of a reply are joined when saved.

- `same_log`: the saved log has the same letters and events in the same order.
  `not_longer`: it is at most as long.

Limits (`NonosFormal/Limits.lean`). A pass has to bring every weight it uses
out of the memory, so it takes at least those bytes divided by the speed of the
memory.

- `never_faster`: no answer is written faster than its bytes allow.
  `passes_limit`: the same from the weights a pass uses and the tokens that came
  out of each pass.
- `guesses_limit`: with at most `n` guesses a pass, the limit is `n + 1` times
  that of writing one token a pass.

## What is modeled and what is trusted

The proofs are about the Lean functions. They say something about the
running program only through the differential test and the assumptions
below. These are the gaps, stated plainly.

1. Python's `os.path.realpath` is trusted. The model treats resolution as
   an opaque function and checks the policy on its output. If realpath
   returned a path that does not name the file the OS will open, the proofs
   would not notice. Time-of-check to time-of-use races are outside the
   model: a symlink swapped between `path_allowed` and the `open` call is
   not covered.
2. Case folding is trusted. The code lowercases with Python's
   `str.lower()` before the protected and key-name checks, because APFS is
   case-insensitive by default. The model takes the fold as a parameter. The
   test passes Python's own lowercase forms to Lean for any component where
   they differ from ASCII lowercase, so non-ASCII folding (for example the
   Kelvin sign) is taken from Python, not checked. Whether `str.lower()`
   agrees with APFS's own folding, including Unicode normalization, is not
   checked.
3. The seatbelt profile is trusted to be enforced. The network model is the
   intended policy. The code writes it as a sandbox profile
   (`(deny network-outbound)` plus, for tor, one
   `(allow network-outbound (remote ip "localhost:PORT"))`), and macOS
   `sandbox-exec` enforces it. The test reads that profile text with a small
   interpreter and compares it to the model. It does not run anything under
   the sandbox, and it reads seatbelt's `localhost` as `127.0.0.1`. Seatbelt
   may also match `::1` for `localhost`, which the IPv4 model does not
   describe. The port comes from `NONOS_LOCAL_TOR`; the model fixes 9050,
   which is the default.
4. Symlinks are not modeled concretely. The test builds real symlinks in a
   temp folder (pointing inside, outside, at protected folders, at key
   files, dangling, looping, relative) and feeds Lean the path Python's
   realpath produced. For inputs with no symlink on the way, it feeds the
   raw input and lets the Lean `normalize` do the work.
5. Approval is tested in the real agent loop (`Agent._run`) with every tool
   the server offers: each question to the user and each tool that runs is
   compared with the model. Made up are the language model, the user and what
   the tools return. The loop also runs the tests and the compiler of a project
   by itself, after an edit and at the end. The test checks that it does so
   only when a `run` of the model would not need the user either. So in auto
   mode, in a job that read nothing suspicious, code the model wrote runs
   without a question, and the sandbox alone holds what it may do.
6. The root rule is checked against `project_folder()`. The default
   sandbox from `NONOS_LOCAL_SANDBOX` does not go through `project_folder`,
   so the theorem `allowed_inside_home` covers project folders the user
   picks, not a sandbox set through that environment variable.
7. Guessing rests on `PassAgrees`, and nothing here shows that a GPU keeps
   it. Floating point sums depend on their order, and a pass over several
   tokens may use other kernels than a pass over one. When two tokens are
   nearly equally likely, the rounding can pick the other one, and the answer
   with guesses then differs from the answer without.
8. The test of guessing compiles llama.cpp's `sampling.cpp`, samplers and
   grammar whole, and copies `server_accept_replay` word for word out of the
   server. The model that gives the numbers is made up and keeps `PassAgrees`
   by construction. The loop around the passes is the test's own: how the
   server builds a pass, goes back to a checkpoint and stops at the end of an
   answer is not run here. Temperatures above 0 use another function
   (`common_sampler_sample_and_accept_n_rejection`), which is not covered.
9. The test of the cache copies `moe_cache_lru` word for word out of the
   engine. Lean is given the slots it chose and checks them. Which choice is
   good for speed is not modeled. That its lists hold every slot exactly once
   is tested after each pass, not proved. The experts left to the processor
   are tested, not modeled.
10. The test of split work compiles the cache code word for word, except for
    its constructor, which needs a loaded model. The reads are the real ones,
    from a small file. The GPU is made up: it does its work in order and as
    late as it may, and checks every byte it uses. So this tests the order of
    the engine's own steps. Whether Metal, CUDA or Vulkan keep the order they
    promise is trusted, and so is the GPU code that does the computing. That
    two passes give the same bits as one on a real GPU is not tested here.
11. The test of split work also stops answers between the two passes and throws the cache
    away, as the engine does then, and finds no read that still writes into
    it. The Lean model has no stops.
12. The test of reads runs the engine's prompt reads
    (`llama_moe_fast_upload`, `moe_prompt_reader::read`) word for word on Linux
    and compares every request to the disk with the model. The theorems say
    which bytes are asked for. That they arrive at the right place is tested, by
    looking at every byte. The same loop for single experts (`fetch`) is tested
    by its bytes in the test of split work, and its requests are not compared.
    Not covered: reads on a Mac, which take another path, a disk that returns an
    error, and the thread and the hand-over (`take`) of the read-ahead.

13. The test of memory runs the engine's switch before a pass, `set_reading`,
    `new_moe_cache` and the sizing of the cache word for word. The cache and
    the scheduler around them only count bytes. What big chunks really need on a
    computer, and that a graphics driver gives memory back at once, is trusted.
    So is that a buffer is as big as the sum the engine expects. The engine
    shares out the budget with `double`, the model with whole numbers.
    The memory of the read-ahead, up to 3 weights as GGFAT starts it, comes on
    top and is not in the model. Nor is a cache that cannot be made because
    there is no memory: the test shows that the next call makes one, and that a
    long prompt is then read in the usual chunks, but not how a graphics driver
    reports that its memory is full. `reserve_gb`, what the server leaves for
    everything else, is a measured number, and a computer with less than that
    still gets a cache of 1 GB.
14. The test of saved readings runs the real `_keep`, `learn` and `recall`, and
    kills the program at lines of it. The engine is made up. That a file renamed
    or written before a power cut is on the disk is trusted. The setup is made
    from the command, the switches, and the size and time of the model file and
    the engine, so a file that was replaced and given the same size and time
    looks the same to it, and so does another later part of a model in several
    files. The conversations kept while two models take turns (`parking.py`)
    have no description at all and are not covered.
15. Stops are tested and not proved (`test_formal_stops.py`). The engine's whole
    cache, its read-ahead and its early reads, `sched_copy_experts`,
    `set_reading` and `new_moe_cache` run word for word, with a slow disk, and
    are stopped at random before a piece of the graph, where the engine looks
    for a stop. The address sanitizer and the thread sanitizer watch, and every
    byte the GPU uses is looked at. Made up are the model, the graph, the
    scheduler and the GPU. Such a test finds only what its random runs come
    across. Not covered: a stop inside a Metal command, a pass that fails
    instead of being stopped, and two models that read at the same time.
16. The test of downloads gives the real `unpack` archives with hostile names
    and compares where each file lands, and that nothing else appears around the
    work folder. Lean gets the path that Python's realpath found. Which folder name a
    link gives is tested with `get`, not modeled. Links inside an archive and the
    limits on size and number are tested in `test_repo_fetch.py` only. A link that
    another program makes in the work folder during the download is not covered.
17. The test of trimming compares the real `fit` with the model, message by
    message. Lengths are counted as the code does, 3.2 characters to a token:
    that this is enough for a model's own tokens is trusted. No theorem says that
    the result fits: rules and a task that are too long by themselves stay. That a
    result never stands without its call is tested, not proved.
18. Only the log of a job is modeled. That every field comes back, that a
    program killed at any line of a save leaves the old job or the new one, and
    that no job is saved without the mark for something from outside that its log
    shows, is tested. Not saved are a message of the user that waits for the next
    step, and the reason for the mark. Power cuts are not covered.
19. The test of limits holds the answers recorded in `bench/`, the speeds of the
    README's list, the speeds setup shows for each chip and the arithmetic of
    `ggfat fit` against the model. Trusted are the speed of a chip's memory as its
    maker gives it, and that a pass really moves the weights counted in
    `tests/model_sizes.py`: a chip that keeps a part of them in a cache of its own
    could pass the limit. The limit is far away: the fastest record reaches a
    third of it. So this finds a number that cannot be true, and not one that is a
    little too good. Speeds of reading a prompt, and those in running text, are not
    compared.

## Where the code goes beyond the brief

The model follows the code as it landed, which is stricter than the brief
in three places. The theorems hold either way.

- `path_allowed` refuses any input with a `..` piece, split on both `/`
  and `\`, even when the result would stay inside the root.
- The key-name check covers every component below the root and every
  piece of the raw input, not only the file name, and ignores case.
- The protected check ignores case, for paths and for the project folder.

## Files

- `NonosFormal/Path.lean`, `Approval.lean`, `Network.lean`: the model and
  the proofs.
- `NonosFormal/Guess.lean`, `GuessRun.lean`: one pass over guesses, and
  whole answers. `GuessCase.lean` runs the model on test cases.
- `NonosFormal/Cache.lean`, `CacheRoom.lean`, `CacheReads.lean`: the expert
  cache. `Split.lean`: the two passes. `CacheCase.lean` and `SplitCase.lean`
  run the models on test cases.
- `NonosFormal/Reads.lean`: the pieces of a read. `ReadsCase.lean` runs it.
- `NonosFormal/Budget.lean`, `Slots.lean`: the memory of the cache.
  `BudgetCase.lean` runs them.
- `NonosFormal/Saved.lean`: a saved reading. `SavedCase.lean` runs it.
- `NonosFormal/Repo.lean`, `Fit.lean`, `FitKeeps.lean`, `FitNewest.lean`,
  `Job.lean`: downloads, trimming and saved jobs. `AgentCase.lean` runs them.
- `NonosFormal/Limits.lean`: the highest speed. `../tests/model_sizes.py` reads
  the sizes of the published models into `model_sizes.json`.
- `NonosFormal/Check.lean`: the axiom audit.
- `Main.lean`: the `check` executable. `check diff` reads one case per line
  on stdin (fields are hex-encoded UTF-8) and prints one verdict per line.
- `real/`: small programs that run the engine's real functions on the same
  cases.
- `../tests/test_formal_diff.py`, `test_formal_agent.py`, `test_formal_guess.py`,
  `test_formal_cache.py`, `test_formal_split.py`, `test_formal_reads.py`,
  `test_formal_budget.py`, `test_formal_stops.py`, `test_formal_saved.py`,
  `test_formal_repo.py`, `test_formal_fit.py`, `test_formal_job.py`,
  `test_formal_limits.py`: the differential tests. `engine_code.py` takes the engine's code out of llama.cpp
  and the patch, `moe_cache_code.py` its expert cache, `lean_model.py` runs the
  model.
