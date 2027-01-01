# The 35B: more guesses do not reach 100 tok/s, a cheaper pass might come near

Goal: 100 tok/s in new text on a 24 GB M5. It writes 37.9 tok/s without guesses and about 47 with its draft heads 2 ahead.

**Result.** With 8 guesses in every pass only 2.2 to 2.8 tokens a pass are right, hardly more than the 2.1 to 2.5 with 2 guesses. Even a guesser
that knows which guesses are right stays below 100 in all four answers if a guess costs 2 ms or more on top of the 26.4 ms pass of today.
So what has to shrink is the time of a pass.

| | goes through | needs at 153 GB/s | measured on the M5 |
|---|---|---|---|
| a pass without guesses | 2,381 MB | 15.6 ms | 26.4 ms |
| a token more to check | at most 312 MB | 2.0 ms | about 4.5 ms |
| making a guess | 465 MB | 3.0 ms | about 5.1 ms |

- Without guesses this file cannot pass 64 tok/s on this Mac, however good the code is.
- For 100 tok/s in prose with 2 guesses (2.09 tokens a pass) a pass has to take 20.9 ms with everything in it. The bytes alone need about 22 even
  with the shorter list of words below. So prose does not reach 100 with this file and these heads. Code (2.41 tokens, 24.1 ms) could only at nearly full memory speed.
- Edits are another matter: text copied from the prompt came at 192 tok/s on the M5.

## What makes a pass long

**It was not the kernels.** An earlier version of this page said that Metal reads the weights three times for a pass of 3 tokens. That was wrong: it looked at kernels that are
not reached. llama.cpp reads them once. On the M5 (24 GB, on battery, macOS 26.6, 1 January 2027, two runs without a model) the 35B's Q6_K tables then go by at 97 to 103 GB/s with 3 tokens, and
Q5_K at 57 to 71. Two kernels written for this, which read the weights once and multiply only the real tokens, were no faster (209.7 and 201.3 us for 2048 x 12288, where llama.cpp takes
208.6 and 202.9), and are not in the engine. The tables that are always in memory take 15.5 ms of a pass there, and no kernel for them brought that below 15.2. A small step that waits for the one before it costs
1 to 4 us, so the 1,800 of a pass cost a few ms.

So a pass is long because of what it moves, 3,935 MB with 2 guesses, and at 105 GB/s that is 37 of its 47 ms. Moving less is what is left.

**A guess looks at 248,320 words.** That table is 417 of the 465 MB. With `LLAMA_DRAFT_VOCAB=98304` a guess looks at the first 98,304 only, 165 MB. On the real 35B, 300 tokens,
2 ahead, that kept 168 of 168 right guesses in code and 151 of 152 in prose. With 65,536 words it was 168 and 147. The text was the same each time.

It is off by default. One run on the M5 showed no gain from it (53.3 tok/s, and 55.5 without), and it has to be measured with more.

## What did not work: stopping guesses by what they cost

The plan was to time the passes and to stop where a guess costs more than it brings. A guess that is dropped has been made, and paid for. With that counted, the best
fixed chance to stop at brings at most 2% over always making 2 guesses, and a wrong one costs up to 9%. Not built. `LLAMA_SPEC_JOINT`, which does this
for the DFlash helper, does nothing with draft heads.

The heads are honest about the first guess. About later ones they are too sure: where they say 0.80, the second is right 72% of the time and the fourth 44%.

## How it was counted

At temperature 0 a guess does not decide what is written. So the engine wrote down 8 guesses from every position and threw them away (`probe.patch`, `collect.py`), and
`guesses.py` works out any way of guessing from that. What came after the first wrong guess is left out of `guesses.json`: it decides nothing. Four prompts of `ggfat speed`, thinking off, up to 1,000 tokens; the edit ended after 298 and the prose
after 384. Checked against real runs with 2 ahead and 300 tokens: code 2.27 counted and 2.27 run, prose 2.10 and 2.03.

The count came from a Linux processor, where only the number of right guesses says something, not the time.

**One thing there is not explained.** With guesses the text left the text without them after 150 and 93 characters. Most of that is how this 2-bit model reacts to
rounding: random noise of one part in a million on every product, and no guesses, moved the chances just as much on average (0.001 to 0.005, guessing 0.003). But in the edit the
guesses led to `join(rows)"` with a quote too many, which is not valid Python. That quote had a chance of 1 to 47% with guesses on Intel's matrix unit, in all five ways the prompt was
split, and at most 0.5% in every run without guesses, without that unit, or with noise. About 130,000 rows that the unit computed in such a run were
compared with the ordinary routine, and none was off by more than two parts in 100,000. So the products are right, and why the quote got likely is open. A Mac has no such unit. Whether guessing changes
words there has not been measured.

The M5 times come from bench/results.jsonl: 183 passes of 45.5 ms with 2 ahead, and 38 passes of 186 ms with about 36 copied tokens each. `bytes.py` reads the table above
from the header of the model file.

## All numbers

```
tokens a pass, answers of up to 300 tokens
                  1 ahead  2 ahead  3 ahead  4 ahead  6 ahead  8 ahead
code    300          1.88     2.27     2.40     2.42     2.42     2.42
tests   300          1.89     2.27     2.43     2.47     2.47     2.47
edit    298          1.97     2.54     2.75     2.78     2.80     2.83
prose   300          1.78     2.10     2.14     2.16     2.16     2.16

tokens a pass, answers of up to 1000 tokens
                  1 ahead  2 ahead  3 ahead  4 ahead  6 ahead  8 ahead
code    998          1.92     2.41     2.55     2.60     2.60     2.60
tests   998          1.93     2.44     2.65     2.73     2.75     2.76
edit    298          1.97     2.54     2.75     2.78     2.80     2.83
prose   384          1.78     2.09     2.13     2.16     2.16     2.16

passes with 0 to 8 right guesses when 8 are made
code       34  163  121   55   11    0    0    0    0
tests      28  144  116   49   17    4    3    1    0
edit        4   42   35   19    4    0    0    1    0
prose      43   82   38   13    1    1    0    0    0

chance the heads gave, how often it was right, and how many: first guess, second, fourth
0.00 to 0.30    0.24  0.26    27    0.24  0.20   257    0.23  0.08    98
0.30 to 0.50    0.41  0.46   142    0.40  0.27   514    0.39  0.14   132
0.50 to 0.70    0.60  0.59   227    0.60  0.46   494    0.59  0.24   108
0.70 to 0.90    0.81  0.85   279    0.80  0.72   497    0.80  0.44    82
0.90 to 0.99    0.96  0.97   359    0.96  0.86   459    0.95  0.58    33
0.99 to 1.00    1.00  1.00  1608    1.00  0.97   179                    

tok/s by what a guess costs in all
                  1 ahead  2 ahead  3 ahead  4 ahead  6 ahead  8 ahead  knows the future
 9.6 ms code         53.3     52.8     46.2     40.1     30.9     25.2        62.3
 9.6 ms tests        53.7     53.5     48.1     42.1     32.7     26.7        63.7
 9.6 ms edit         54.6     55.7     49.8     42.8     33.4     27.4        64.4
 9.6 ms prose        49.4     45.9     38.6     33.3     25.7     20.9        57.5
 5.0 ms code         61.1     66.2     61.7     56.0     46.1     39.1        75.6
 5.0 ms tests        61.5     67.0     64.1     58.8     48.7     41.5        78.4
 5.0 ms edit         62.6     69.7     66.4     59.8     49.7     42.6        79.6
 5.0 ms prose        56.6     57.5     51.5     46.5     38.3     32.5        67.0
 3.0 ms code         65.3     74.3     72.1     67.7     58.5     51.6        83.3
 3.0 ms tests        65.7     75.2     75.0     71.0     61.9     54.7        87.0
 3.0 ms edit         66.9     78.3     77.7     72.3     63.1     56.1        88.7
 3.0 ms prose        60.5     64.6     60.3     56.2     48.6     42.8        72.2
 2.0 ms code         67.6     79.2     78.8     75.6     67.7     61.3        87.8
 2.0 ms tests        68.0     80.2     81.9     79.3     71.6     65.0        92.2
 2.0 ms edit         69.3     83.5     84.9     80.7     73.0     66.7        94.1
 2.0 ms prose        62.6     68.8     65.8     62.7     56.2     50.9        75.1

tok/s with at most 2 guesses that stop below a chance: 0, 0.2, 0.3, 0.4, 0.5, 0.6
make 5.1 ms, check 4.5 ms code     52.8   53.0   53.4   53.0   52.7   52.4
make 5.1 ms, check 4.5 ms tests    53.5   53.8   53.9   53.9   53.6   53.2
make 5.1 ms, check 4.5 ms edit     55.7   55.8   56.1   56.0   56.7   56.6
make 5.1 ms, check 4.5 ms prose    45.9   46.2   44.9   45.0   45.3   45.0
make 1.5 ms, check 2.0 ms code     72.1   72.2   72.4   71.4   70.3   69.3
make 1.5 ms, check 2.0 ms tests    73.0   73.2   72.9   72.3   71.4   70.2
make 1.5 ms, check 2.0 ms edit     76.0   76.1   76.4   76.0   76.5   75.9
make 1.5 ms, check 2.0 ms prose    62.7   62.5   60.0   59.2   58.6   57.4

tokens a pass with 2 ahead when only the first words can be guessed: all, 65,536, 32,768, 16,384
code       2.41   2.36   2.31   2.26
tests      2.44   2.40   2.34   2.16
edit       2.54   2.52   2.44   2.42
prose      2.09   2.01   1.94   1.94
```
