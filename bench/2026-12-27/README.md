# 27 December 2026: DeepSeek V4.1-Flash on 24 GB, and the eviction rule on the 180B

No speed of DeepSeek was measured. A Linux machine with 4 CPU cores and 15 GB of RAM ran the real weights of
`DeepSeek-V4.1-Flash-1214-GSQ-RCO-IQ2_XXS-Engram-Q3_K` (222.9 GB) once, fetched layer by layer with
[research/stream](../../research/stream), and wrote down which experts each token uses. The rest replays that.

The cache is 9.7 GB, what `server/catalog.json` gives a 24 GB Mac: 7.3% of the 132 GB of experts.

## The build works

It predicts the next token of the second half of `server/agent.py` right 82.0% of the time (perplexity 1.91), of
wikitext 70.7% (3.51), and of `docs/GUIDE.md` 76.6% (2.35). 256 tokens each, after 768 tokens of context.

## How often the expert is already in memory

The engine's own cache code, 1024 tokens per text, the first fifth not counted.

| Tokens per pass | code | wikitext | guide |
|---|---:|---:|---:|
| 1, llama.cpp's eviction rule | 67.5% | 68.7% | 66.0% |
| 1, ours | 66.8% | 69.2% | 65.9% |
| 2, llama.cpp's | 62.1% | 61.4% | 59.3% |
| 2, ours | 61.9% | 62.9% | 60.0% |
| 4, llama.cpp's | 55.2% | 53.4% | 51.4% |
| 4, ours | 55.7% | 55.5% | 53.2% |
| 1, a rule that knows the future | 79.8% | 79.7% | 79.5% |

One token at a time our rule is no better than llama.cpp's on this model. Every rule stops at 80%, so better eviction
alone can save at most four tenths of the reads. A token shares only 30 to 39% of its experts with the one before.

## Leaning toward experts already in memory

`LLAMA_MOE_ROUTE_BIAS` lifts the router's score of cached experts before it picks. Here with a simpler cache than the
engine's, 28 of 384 experts per layer. The first quarter of 700 tokens (`routing-text.txt`, wikitext and Python in
turn) is not counted for the hits; the second half is scored for quality.

| Bias | In memory | Read per token | Perplexity | Same top token as unbiased |
|---|---:|---:|---:|---:|
| none | 62.6% | 0.77 GB | 6.28 | |
| 0.25 | 73.8% | 0.54 GB | 6.59 | 90.3% |
| 0.5 | 79.4% | 0.43 GB | 6.80 | 85.7% |
| 1 | 85.0% | 0.31 GB | 8.79 | 77.1% |

350 tokens is a small sample: it shows that 1 is too much, not where between 0 and 0.5 to stop.

### Only the weak picks lean

A second run with the same text and cache. The router's strongest picks are read whatever they cost; only the rest of
the six prefer an expert that is in memory. Its unbiased perplexity, 6.30, differs from the 6.28 above by rounding.

| Never swapped | Bias of the rest | In memory | Read per token | Perplexity | Same top token as unbiased |
|---|---:|---:|---:|---:|---:|
| all six | none | 62.7% | 0.77 GB | 6.30 | |
| strongest 3 | 0.5 | 76.8% | 0.48 GB | 6.67 | 88.9% |
| strongest 3 | 1 | 79.8% | 0.42 GB | 7.79 | 85.7% |
| strongest 3 | 3 | 82.0% | 0.37 GB | 7.37 | 85.7% |
| strongest 4 | 3 | 76.4% | 0.49 GB | 6.70 | 87.4% |

It reads 37% less than the unbiased router, and is a little better than the plain bias of 0.25 at about the same
distance from the original. It still changes one answer token in eight, on 350 tokens of text, so the engine
does not use it.

## Why 20 tokens per second is out of reach on 24 GB

Computing one token moves 7.7 GB through memory, 0.05 s at 153 GB/s: 20 tok/s with no disk at all. The rule that knows
the future still reads 0.42 GB per token, 0.06 s at 6.9 GB/s: 16 tok/s even if reading and computing overlap fully.
Drafting shares the first cost between tokens but not the second. More memory, or smaller experts, would.

## The speed this allows

    seconds per token = GB read / SSD speed + GB computed / memory speed

A token uses 2.06 GB of experts and about 5.6 GB of other weights, 0.05 s at the M5's 153 GB/s. With 0.65 to 0.77 GB
read, that is 4 to 5 tok/s at the 4.2 GB/s the engine reached on the 180B, and 6 to 7 at the 6.9 GB/s the SSD can do.
This is arithmetic, not a measurement. It leaves out heat, and it does not count that the engine computes some experts
while it reads others. DeepInfer-Mac reports 1.2 to 1.4 tok/s for one 24 GB MacBook Air with a larger, 338 GiB build of
the model ([arXiv 2610.36564](https://arxiv.org/abs/2610.36564)).

`deepseek41/results.txt` has the raw output, `deepseek41/routing-hits.txt` hits and picks per layer and bias.

## The eviction rule on the 180B

Measured on a MacBook Air M5 with 24 GB, macOS 26.6: Qwen3.8 Flash-Next 180B at IQ2_XS, 10 GB cache, 32K context,
`scripts/bench_eviction.py`. Every run started from a Mac that reported cool, and every run wrote the same text.

| Run | Rule | Prose, tok/s | Code, tok/s | Experts found |
|---|---|---:|---:|---:|
| 1 | llama.cpp's | 17.05 | 21.91 | 89.65% |
| 2 | NØNOS | 19.66 | 20.15 | 89.83% |
| 3 | NØNOS | 14.61 | 17.89 | 89.83% |
| 4 | llama.cpp's | 16.52 | 18.10 | 89.65% |

No speed gain can be read from this: the two NØNOS runs differ by more than the two rules do.

`scripts/bench_engine.py` followed on the hot Mac: 11.0, 11.1 and 13.6 tok/s on the 300-word answer, 10.9 over 1000
tokens at 16.5 W and 1.52 joules per token, and 75.0 tok/s reading a prompt of 2052 tokens.

## The 35B on a processor alone

AMD Ryzen 9 7900 with 12 cores and DDR5 memory that reads at 52 GB/s, 93 GiB of RAM, Linux, no graphics card. Qwen4 35B-A3B Uncensored at IQ2_XS, stock llama.cpp 1.2.0-dev (build 13735), 12 threads on the 12 real cores, temperature 0. The machine was not idle: other programs kept eight busy workers running, so reading speed moves a lot between runs. Two runs each, in tokens per second.

Writing code from a 567-token prompt, 400 tokens out:

| Drafting | Reading | Writing |
|---|---:|---:|
| none | 101 / 109 | 14.9 / 14.4 |
| **MTP, 1 token ahead** | 102 / 79 | **18.7 / 18.5** |
| MTP, 2 ahead | 102 / 67 | 17.3 / 16.6 |
| MTP, 3 ahead | 89 / 86 | 14.4 / 15.3 |
| MTP, 6 ahead | 90 / 86 | 9.9 / 10.2 |

Writing a file back with one change, 16,384 tokens of context, at most 2,500 tokens out:

| Drafting | Reading | Writing |
|---|---:|---:|
| none | 76 / 116 | 14.2 / 14.7 |
| MTP, 1 token ahead | 91 / 100 | 17.7 / 19.6 |
| **n-gram** | 103 / 102 | **55.3 / 58.1** |

What did not help:

- **More threads than cores.** 24 threads write 3.0 and 2.8 tok/s, against 14.9 and 14.4 with 12.
- **Building without OpenMP.** The same speed without drafting (13.8 / 15.5), and 5.1 / 5.4 instead of 18.7 / 18.5 with MTP.
- **Four requests at once.** 22.8 / 23.4 tok/s for all four together, so about 6 for each.
