# Which experts are worth a read

A model bigger than RAM reads the experts it misses from the SSD. The router can be made to prefer the ones in memory. That
changes what the model computes, so the question is what each way of doing it costs, and how many reads it saves.

**The rule we came to:** what costs time is an expert that has to be read for a pass, not which of the pass's tokens asked for it. So a
missing expert is read only when the shares of the weight that the tokens of the pass would give it add up to a limit. Otherwise those
tokens take their next best expert. `LLAMA_MOE_ROUTE_NEED=0.2` turns it on, off by default.

## Result

Qwen4 35B-A3B at IQ2_XS, 4,608 tokens of code and docs of this repository, 5 tokens a pass, 30% of the experts in memory, 31 December 2026.
The first 512 tokens fill the cache and do not count. Loss is the change in negative log-likelihood per token against the same model
with its own picks, with its standard error.

| rule | missing experts per layer and pass | loss | same top token |
|---|---:|---:|---:|
| the router's own picks | 4.46 | 0 | 100% |
| lean 6.4, the first 4 picks protected | 1.45 | 0.014 ± 0.007 | 89.7% |
| **need 0.15** | **1.03** | 0.022 ± 0.007 | 89.2% |
| **need 0.2** | **0.68** | 0.023 ± 0.008 | 87.1% |
| give up at most 10% of a token's weight | 0.53 | 0.031 ± 0.009 | 88.1% |
| need 0.4, the first pick protected | 0.32 | 0.058 ± 0.010 | 86.3% |
| need 0.3 | 0.27 | 0.065 ± 0.010 | 85.5% |

An earlier run on 2,560 tokens had the gentle lean of 0.25 at 1.63 missing experts, down from 4.22, with no loss we could see (-0.008 ± 0.009).

- Up to 0.2 every step saves many reads for little. Past that the price climbs.
- All of these cost something. Perplexity went from 3.85 to 3.94 with need 0.2.
- One model, one kind of text, a model of the cache and not the engine's own. The 180B picks 10 of 512 experts, not 8 of 256, so its
  numbers will differ. Whether an agent still finishes its work is another test: `scripts/bench_agent.py`.

`quality.cpp` lets llama.cpp compute the text on a processor, changes each layer's picks on the way as a cache would, and compares. Link it with
the engine's libraries: `quality model.gguf text.txt 4608 n l,6.4,4 w,0.2,0`.
