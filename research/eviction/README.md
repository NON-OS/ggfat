# Which expert to drop

A model bigger than RAM keeps its experts on the SSD and a few of them in a cache. Every miss is a read, and reads set
the speed. When the cache is full, something has to go. Stock llama.cpp compares how long ago an expert was used against
a coarse use class. The NØNOS engine scores every expert by its chance of being needed by the next token: how often it
was used in the last few dozen tokens, plus how often it followed the experts the last token used. The counts are kept
per layer and learned while the model runs.

**It never changes an answer.** It only decides what stays in memory. `LLAMA_MOE_FOLLOW=0` brings the stock rule back.

## Result

Share of experts found in the cache. Routing recorded from the real models on wikitext, replayed through the engine's
own cache code, tokens 5,000 to 14,336. The rule was designed on tokens 0 to 3,000; its weight (1 rather than 3) was
settled on the tokens shown here, a difference of under one point either way.

| model, cache | rule | 1 token per pass | 2 | 4 | 8 |
|---|---|---|---|---|---|
| OLMoE 7B, 25% of experts | stock | 53.3 | 45.4 | 29.5 | 22.7 |
| | NØNOS | **55.9** | **49.9** | **43.6** | **36.4** |
| OLMoE 7B, 10% | stock | 26.4 | 17.7 | 12.6 | 0.0 |
| | NØNOS | **30.7** | **24.2** | **17.7** | **11.7** |
| Granite 1B MoE, 25% | stock | 43.4 | 22.9 | 3.3 | 0.0 |
| | NØNOS | **50.0** | **43.5** | **36.1** | **29.3** |

## What does the work

With several tokens per pass, which is what drafting does, nearly all of the gain comes from the plain use rate: the
stock rule falls apart there. "What follows what" adds up to 4 points at one or two tokens per pass and little beyond.

With 50% of OLMoE's experts cached the gain shrinks to about 1 point (tested with weight 3). The more tokens' worth of
experts the cache holds, the less the rule matters.

## Not measured

On DeepSeek V4.1-Flash, with 7% of its experts cached, the two rules tie at one token per pass and ours is up to 2 points
ahead at four ([bench/2026-12-27](../../bench/2026-12-27/README.md)). Speed on a real GPU is not measured, nor is the 180B. To find out for the model you run, record a session
and replay it:

    LLAMA_MOE_CACHE_TRACE=/tmp/moe.trace ~/local-ai/engine/bin/llama-server ...
    research/eviction/replay.sh /tmp/moe.trace 0.3
