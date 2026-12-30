# 30 December 2026: can a model do with fewer experts?

Every expert that is not used is one that need not be read from the SSD. Two ways to use fewer, on the Qwen4 35B-A3B at IQ2_XS, which
picks 8 of 256 experts per layer for each token. `llama-perplexity --kl-divergence` on one text of 4,096 tokens, half of it these docs
and half C++, compared with the same model using all 8. Four processor cores, no expert cache: this measures quality, not speed.

## Fewer for every token

`--override-kv qwen4exp.expert_used_count=int:N`

| Experts | Left out | Perplexity | Same top token as with 8 |
|---:|---:|---:|---:|
| 8 | 0% | 3.19 | |
| 6 | 25% | 3.45 | 89.1% |
| 4 | 50% | 4.15 | 81.7% |
| 3 | 62.5% | 5.86 | 74.2% |
| 2 | 75% | 14.07 | 54.6% |

## Only those with a small share

An expert is left out when its share of the token's weight is under a limit, and the others are scaled up to make good for it.

| Limit | Left out | Perplexity | Same top token as with 8 |
|---:|---:|---:|---:|
| 0 (check) | 0% | 3.19 | 100% |
| 5% | 0.5% | 3.19 | 94.0% |
| 8% | 9.5% | 3.33 | 92.0% |
| 10% | 30.9% | 3.68 | 86.5% |

## What it says

Neither is worth building. An even share would be 12.5%, and almost no expert has less than 5%: they all count. Choosing by share is no
better than leaving out the last two of every token. Leaning toward experts already in memory (`LLAMA_MOE_ROUTE_BIAS`,
[ENGINE.md](../../docs/ENGINE.md#trading-exactness-for-reads)) gives up less: on the 180B it saved a third of the reads with no loss
of perplexity on 4,096 tokens.

One model, one text. A model trained to use fewer experts could do far better than one that is cut down afterwards.
