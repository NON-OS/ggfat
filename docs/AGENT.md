# The agent, chat and council

**Chat.** Pick a model on the Machine page, type, Enter. The reasoning of thinking models folds away. History is saved encrypted on your Mac, with the key in your keychain.

**Council.** The drafter writes, the dashboard unloads it, loads the judge, and the judge writes the final answer from the request and the draft. The drafter answers straight away and the judge reasons first; both are shown as they work, and Stop ends either. Slow because of the swap, and better than either model alone on questions with a right answer.

**Agent.** Give it a task and a project folder. It maps the project, reads, edits with exact replacements, runs the tests and fixes what fails. For new work it plans first, then builds a real project: a package named after the task, a `tests/` folder, a CLI with clear errors and exit codes, a README with real output. Before it reports DONE it rereads everything it wrote against a senior engineer's checklist, fixes what it finds and tests again. Each step shows live: what it is doing, the diff, the command output. **no asking** lets it work alone; the moment it reads anything from the web, or text that looks like an instruction, it asks you again for every command and edit. **undo** puts the folder back as it was. **Stop** ends it mid-step. You can type a message to it while it works, and it reads it at its next step.

**A brain for big tasks.** On anything longer than a couple of steps the agent writes a checklist and ticks it off as it goes, with a notes block for anything it must not forget; both stay in view even when old output is trimmed, so it holds the thread over a long job. It is autonomous past the old step limit: it extends itself and only asks to go on after a long run. Turn on **deep (180B)** and the fast 35B stays the driver while the 180B is swapped in for the two moments that need real thought, a step it is stuck on and the final review, then back to the 35B. Every job is saved on your Mac, so a dashboard restart keeps the whole history, not just a reload. A task that was cut off by a restart, an error or Stop shows **Carry on with this task**: the next one gets its plan, the files it wrote, its last test run and its last steps. When the model itself ends in the middle of a task, it is started again, twice at most, and the task goes on from the same step.

**Big projects.** A goal too big for one sitting does not fit in 32K tokens of context, so do not make it. Turn on **big project** and the model first splits the goal into milestones. Each one runs as its own session with an empty conversation: it gets the goal, the list, a fresh map of the code and the last report, and nothing older. The next milestone starts only when your project's own tests pass; one that fails three times stops the project and says why. The board shows where it stands, and **carry on** picks up at the first unfinished milestone, also after a restart. Not proven on a big project yet: on 28 December 2026 the 35B, on a Linux server without a GPU, was asked for a small database. It passed 1 of 14 milestones, then stopped at the second with one of its 51 tests failing, after 145 minutes. What went wrong in that run and the ones before it has been changed since.

**Big codebases.** The agent starts from a map of the files that fit your task, and it can ask for files in plain words, like "retry failed upload", at any time. Names need not match: "after it was revoked" finds `revoke_token`. Checked on llama.cpp (2,511 source files, commit 1579b0254) with 100 tasks from its own history, on 28 December 2026: given only the first line of a commit, a file that commit changed was in the map for 81 of them, up from 23 before, and among its first five for 64. Up to 100,000 source files are read, where it used to stop at 6,000. A project with 64,000 took about 20 s to read once, then 4 to 5 s for a map. Try it on your own project: `python3 bench/code_map.py ~/code/my-project`.

**Every machine its own settings.** `ggfat speed` measures the big models on your computer: without drafting, as they are set up now, and with a DFlash2 helper model if you have one on the disk. `ggfat speed --use` keeps the fastest, but only when it is at least 5% faster over all and no kind of work, code edits included, gets more than 10% slower. `ggfat speed --reset` goes back. `ggfat speed --engine` compares the engine's own switches for the 180B, each alone and all together, and throws out any that changes an answer. The table also shows joules per token, on a laptop that reports its draw.

**Your data.** Tasks, chats and undo history stay until you delete them. Chats and the signed receipts of their answers are encrypted with the same key; tasks and their receipts are not, but only your user account can open them. Deleting a chat also deletes the receipts of its answers. Deleting a task also deletes its log, receipts, project memory and undo history; the files it made stay, unless you tick the box to delete a folder GGFAT created. GGFAT writes down which folders it makes, and offers the box for no other. **Machine** shows how much is kept and can delete all of it. Copies in your own backups are not touched.

**Skills.** The agent loads a method when a task calls for one: a security audit of source code that only reports what it proves with a test, code review, checking third-party code before it runs, finding the bug a patch fixed, static triage of a binary with the tools on your Mac, debugging to the root cause, tests that catch bugs, measured performance work, and evidence for every claim in a report. Only their names sit in its instructions, so a long method costs context only in the jobs that use it. Add your own as `~/local-ai/skills/<name>/SKILL.md`: a `name`, a one-line `description` of when to use it, then the method.

**Two models, one conversation.** With **Deep (180B)** on, the fast model does the work and the 180B comes in when it is stuck or reviews. They do not fit in memory together, so before one leaves, the engine saves what it has read, and loads it when it returns instead of reading the conversation again. With two small models on a Linux machine, the second visit took 2.4 s instead of 16.9 s, for a conversation of 900 tokens; not timed with the 180B yet. The files sit in a folder only you can open, and are deleted when the job ends.

**Long jobs.** The 180B now has 32K tokens of context (only 12 of its 48 layers keep a KV cache, so the whole context costs 1.14 GiB, as the engine logs it at load: [context-32k.log](../bench/2026-12-13/context-32k.log)). Near the limit the agent asks the engine for the exact length of the next request and trims old tool output to fit; if the engine still refuses, it trims to what the engine counted and asks again. A long job no longer ends with "exceeds the available context size", and the model is never restarted for it.

```mermaid
flowchart TD
    U([task + project folder]) --> K{matches a skill?}
    K -->|yes| L[load the skill's method]
    K -->|no| PL[plan]
    L --> PL
    PL --> F[fit the conversation:<br/>exact token count from the engine,<br/>trim old tool output]
    F --> M[180B decides the next step]
    M -->|tool call| X[read, search, edit, run tests<br/>inside the locked folder]
    X -->|result| F
    M -->|engine says too long| F
    M -->|"DONE:"| RV[self-review against a checklist]
    RV -->|finds a problem| F
    RV -->|clean| D([report with proof, undo available])
```

Single runs that went well, from December 2026. They show what it can do, not how often: [the jobs with a hidden check](#does-it-finish-the-job) do that. "Build a CLI that converts CSV to JSON, with tests" on the 35B: a `csv2json` package with 27 tests, verified on a real file, and a self-review that fixed a broken build setting and a crash on non-UTF-8 input, in 7 minutes. "The tests fail, find and fix the bugs": Qwen4 35B fixed six bugs in 9 steps and 37 seconds. Qwen3.8 180B found the three bugs in a token-bucket rate limiter in 2 minutes without touching the tests. Every test passing in both.

```mermaid
sequenceDiagram
    participant You
    participant Agent
    participant Model
    participant Sandbox
    You->>Agent: task
    loop until done or 60 steps
        Agent->>Model: history + tool results
        Model-->>Agent: tool call or final report
        Agent->>You: approve? (unless auto)
        You-->>Agent: allow / refuse
        Agent->>Sandbox: run inside sandbox-exec
        Sandbox-->>Agent: output
    end
    Agent-->>You: report
```

**Reviews.** When the task asks for a review or an audit, GGFAT keeps which lines the model has really seen. If it wants to hand over with files unread, it gets the list and goes back. Then GGFAT looks up every `file:line` in the report and shows the model the code that stands there, so a finding named from memory can be corrected or taken out. Tests are not on the list, and a large project is not read whole: the report says what was left out.

## Does it finish the job?

`scripts/bench_agent.py` gives the agent eight jobs. Four are small: fix a bug, add a feature, change a function used across files, build a small tool. Four are larger: review code with six planted bugs, find the causes behind three complaints, turn a messy folder into a project, and build a key-value store that survives a crash. A hidden check the agent never sees decides whether each one is done.

| Model | Machine | Job | Hidden check | Time |
|---|---|---|---|---:|
| DeepSeek distill 4B, Q4_K_M | Linux, 4 CPU cores, no GPU, 27 December 2026 | fix a bug in two files | passed | 45 min, 58 steps |
| Qwen4 35B-A3B, IQ2_XS | Mac M5 24 GB, power saver, 27 December 2026 | fix a bug in two files | passed | 316 s, 40 steps |
| the same | the same | add a feature | passed | 1185 s, 92 steps, while a video was rendering |
| the same | the same | change a function used across files | passed | 419 s, 40 steps |
| the same | the same | build a small tool | not measured, stopped after about 10 min | |

**No run on a larger job has finished cleanly yet.** What was seen up to 1 January 2027, on the same Mac:

- **The review with six planted bugs, 35B.** One run found all six, but wrote 11 findings where 10 are allowed, so the hidden check failed it. Later runs repeated one failing script 11 times, or never wrote the report.
- **A real repository, 35B.** A review of [kvault](https://github.com/Kamino-Finance/kvault) failed after 69 steps, most of them spent fetching files one by one. Since then the agent takes a whole repository in one download and reads several files in one step. That is not measured again.
- **A command-line tool that turns CSV into JSON, with tests, 180B.** It finished once in four tries, in 43 minutes with all 49 tests passing. The other three were not done after 45 minutes. This job is not one of the eight, and the fixes made since are not measured.

So give it small jobs, and check the result.

On the 4B the bug was fixed by step 9; the rest went to checks the job did not ask for. Each row is one run.

The 35B does more than it is asked. All three of its runs added a README nobody wanted, and the bug fix came to 165 added lines over four files, with a new error type. Most of that comes from the review it does before it hands over, which started at step 20 of 92 on the feature and step 18 of 40 on the function. Read the diff before you keep it.

The eight jobs are not measured with the 180B, and the speed under a power limit is not measured at all.
