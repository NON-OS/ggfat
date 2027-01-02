# What a short prompt leaves behind

A model bigger than RAM reads the experts it misses from the SSD into a cache. A prompt of more than 32 tokens went around that cache: its
experts were read into memory of their own and forgotten after the pass, so that they would not push out the ones in use. The answer to
that prompt then needs many of the same experts, and reads them again.

`LLAMA_MOE_KEEP_PROMPT=256` sends prompts of up to 256 tokens through the cache instead. It is off by default.

## Result

Qwen4 35B-A3B at IQ2_XS, 12 texts of code, prose and its own answers, the picks replayed through the engine's own cache code with room for
29% of the experts, 2 January 2027. Experts read from the SSD for each layer. The answer has 200 tokens, in passes of 5.

| before the prompt | prompt | forgotten: prompt + first 20 tokens + the rest | kept | reads saved |
|---|---:|---:|---:|---:|
| another subject | 44 | 49.5 + 34.9 + 177.0 = 261.4 | 52.0 + 19.4 + 165.3 = 236.7 | 9% |
| another subject | 128 | 77.1 + 39.3 + 184.9 = 301.4 | 80.7 + 20.5 + 165.5 = 266.7 | 12% |
| another subject | 264 | 102.0 + 33.8 + 176.8 = 312.5 | 107.3 + 20.9 + 160.5 = 288.7 | 8% |
| the same talk | 44 | 30.8 + 21.5 + 163.9 = 216.3 | 32.3 + 17.8 + 161.6 = 211.6 | 2% |
| the same talk | 128 | 63.5 + 27.3 + 167.6 = 258.3 | 67.0 + 18.9 + 160.9 = 246.7 | 4% |

- The switch ends at 256 tokens. From there on the engine reads the next layers ahead while the GPU computes, which the cache cannot do, so
  the rows with 264 only show what is given up.
- The prompt itself does not get faster. It reads 3 to 5% more, because its later layers push out some of what it will need.
- The first 20 tokens of the answer read up to 48% less when the subject is new.
- Nothing useful is lost: what comes after the first 20 tokens reads less too.

## The engine itself

The real 35B on Linux with a software GPU and a cache of 480 MiB, 5% of the experts, prompts of 24, 44 and 128 tokens and 10 tokens of answer
each, 2 January 2027: the answers and the chances of the five likeliest words were the same with and without the switch. Passes of up to 8
tokens, which are the answers, missed 4,750 experts and not 5,783. Ten of the 40 layers had too little room for the longer prompts there
and kept the old way. That is the rule for every layer whose cache could not hold what the prompt may pick.

## Not measured

Speed. That needs a Mac: `ggfat speed --short`. The 180B picks 10 of 512 experts, not 8 of 256, so its numbers will differ.

## Again

`picks.cpp` writes down what a model picks for the texts of `research/lighter-tables`, one a line as token numbers. Link it with the
engine's libraries. Then `replay.sh picks.bin 256 0.29`.
