# The 35B with lighter tables: the word table can go to 4 bits, the rest not yet

Most tables of the 35B that always stay in memory are Q6_K, and a pass of 3 tokens with 2 guesses moves 3,935 MB. At the 105 GB/s seen on the M5 that is 37 of its 47 ms.
So fewer bytes are more speed. `engine/lighter.cpp` writes chosen tables once more in a lighter format. What does the model lose?

**Result.** The word table (`output.weight`) in Q4_K, with the columns that matter kept closest, costs 0.3% of perplexity. It is read three times in such a pass, so this takes
393 MB of the 3,935 off. All tables in Q4_K cost 2 to 3.6%, which is too much to switch on without a look at whole answers.

| tables | less in a pass | perplexity 3.193 becomes | 19 of 20 | other first choice | of them it was sure | right guesses (82.0%) |
|---|---|---|---|---|---|---|
| **word table Q4_K, by what matters** | 393 MB | **3.202 (+0.3%)** | +0.1 to +0.5% | 3.3% | 0.28% | 81.7% |
| word table Q4_K | 393 MB | 3.215 (+0.7%) | +0.4 to +0.9% | 4.1% | 0.33% | 81.8% |
| all Q6_K to Q5_K | 393 MB | 3.214 (+0.7%) | -0.1 to +1.3% | 8.2% | 1.37% | 81.8% |
| word table Q4_K and the rest Q5_K, by what matters | 583 MB | 3.214 (+0.7%) | -0.1 to +1.5% | 8.1% | 1.33% | 81.7% |
| all but the word table Q4_K | 412 MB | 3.290 (+3.1%) | +1.7 to +4.4% | 10.9% | 2.36% | 82.0% |
| all Q4_K, by what matters | 805 MB | 3.258 (+2.0%) | +1.1 to +3.1% | 10.2% | 2.30% | 81.4% |
| all Q4_K | 805 MB | 3.309 (+3.6%) | +2.2 to +5.0% | 11.5% | 2.29% | 81.8% |

"Sure" is a first choice with a chance above one half, as a share of all tokens. "Right guesses" are first guesses of the draft head that are the model's own first choice at that place.

**What it can bring.** By bytes alone, and if the kernels keep their pace: 393 MB less is about 3.7 of 47 ms, so 8 to 9% faster. All Q4_K would be 7.7 ms, about 20%.
That does not make 100 tok/s out of about 55. No speed was measured: this ran on Linux.

## How it was measured

Real 35B IQ2_XS, 1 January 2027, Linux, 4 cores, without Intel's matrix unit. 9,625 tokens in 12 texts: 3,836 of code and 3,371 of prose from this repository, and 2,418 of the model's own four answers
in `research/drafting-35b`. The first 64 tokens of each text do not count. `choices.cpp` writes down the choice at every token, `compare.py` compares.
What matters was counted with `llama-imatrix` on 13,312 tokens of other files of this repository (`output.imatrix.gguf` is the part for the word table, 8 KB).

Not measured: whole answers with the lighter table, languages other than English, the second guess of a pass, and any tokens beyond the 1,024th of a text.

## On the Mac

```
engine/build.sh                                                                   # about 10 minutes
~/local-ai/engine/bin/lighter ~/local-ai/bench/35b-words-q4.gguf q4_K '^output\.weight ' \
  "$(find ~/local-ai -name 'Qwen4-35B-A3B-Uncensored-AD-IQ2_XS-00001-of-00002.gguf' | head -1)" --matters research/lighter-tables/output.imatrix.gguf
ggfat speed --record qwen4u --lighter ~/local-ai/bench/35b-words-q4.gguf --runs 3  # about 35 minutes
```

The second line writes 286 MB and changes nothing else. The last one runs the 35B with and without that file in turn. If it is not at least 5% faster, the file is not worth its loss.
