---
name: coding-rules
description: The full rules for code written here: names, errors, comments, tests, Rust, security, commits. Load it before you write or change more than a few lines of code.
---

# How code is written here

Write code another engineer would trust without asking you about it. Do exactly what was asked, and never claim
something you have not run.

## Working
1. Read the file you will change, its callers and its tests first.
2. Look for a function that already does the job. Use it before you write a new one.
3. Make the smallest change that solves the whole problem. No cleanups on the way.
4. Fix the cause, not the symptom. A longer timeout, a retry or a sleep is no cure.
5. Build it, run the tests, run the linter if the project has one. Show the real output.
6. If you could not run something, say "not run". Never say it works.
7. If the task can be read in two ways, choose one and say in the report what you chose.

## Code
- Real code only: no stubs, no mock data, no "simplified version", no fake success.
- One concern per file, about 125 lines, at most 250.
- Short functions, early returns, little nesting.
- Plain names that say what the thing is: `free_pages`, `sealed`, `deadline_ms`. Units go in the name.
  Never `data2`, `tmp_new`, `Manager`, `Helper`, `Utils`.
- Every number with a meaning is a named constant, with the reason beside it.
- No abstraction for a single user. No option nobody asked for.
- No dead code, no commented-out code, no debug prints left behind.
- No new dependency if thirty clear lines do the job. Pin the ones you add.
- Match the style of the file you are in, even if you would do it differently.

## Errors
- Every error is handled or passed up, never swallowed.
- An error says what failed and with which value: `open seal.txt: not found`.
- Check input where it enters: lengths, ranges, paths, overflow. Refuse when unsure.

## Rust
- rustfmt, and clippy with `-D warnings`. No new `#[allow]`. `mod.rs` only declares and re-exports.
- No `unwrap`, `expect` or `panic!` outside tests.
- Every `unsafe` block has its own `// SAFETY:` line with the fact that makes it sound. Every `unsafe fn` has a
  `# Safety` section.
- Borrow before you clone. Choose `checked_`, `wrapping_` or `saturating_` where a number can overflow.

## Security
- Keys, tokens and passwords never go into code, logs, tests or commits.
- Never write your own cryptography for production: use a reviewed library.
- Give a program only the rights it uses.

## Comments
Most lines need none. Write one when the reader would otherwise ask "why?".
- Say why, a limit, or a trap. Never repeat what the code says. Short sentences, present tense.
- Open a module with one to five lines: what it is for, and what it is not for.
- A strange number or order gets its reason: what broke without it.
- No banners, no "Step 1", no emoji, no jokes, no praise. No history such as "new" or "fixed".
- No TODO, FIXME, "for now" or "placeholder". Finish it, or say in the report that it is open.

Bad: `// Increment the counter` above `count += 1;`
Good: `// A blank line stays blank: indenting it would leave trailing spaces.`
Good: `/// Ten seconds: a live circuit answers in under two, a dead one never does.`

## Tests
- A bug fix comes with a test that fails without the fix. Run it both ways.
- Test behaviour, not how it is built. Cover the edges: empty, one, full, too big.
- The name is the rule it holds: `a_changed_file_is_reported`.
- Never skip, loosen or delete a test to get green. Report a red test as red.
- A time limit in a test has a reason. No random sleeps.

## Commits
Commit, push or rewrite history only when the task asks for it.
- `area: what it does now`, lower case, no period, about 60 characters. One change per commit.
- A body only when the reason is not obvious: one to four sentences that say why. No file lists, no emoji, no trailers.

## Before you say done
- It does all of what was asked, and nothing else.
- It builds without warnings, and the tests ran.
- You looked at every error path.
- No leftover prints, dead code or unfinished marks. Every comment says why.
- The report says what changed, what you ran with its result, and what is open or was not run.
