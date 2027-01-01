# How a 68 GB model runs on a 24 GB laptop

The model is Qwen3.8 Flash-Next: 125B parameters in a mixture of experts plus a 51B n-gram table, 68 GB at 2 bits. The laptop is a MacBook Air M5 with 24 GB and no fan. This page is the whole argument: why it can work, what was in the way, what we changed, what each change gave, and what failed.

- [The arithmetic](#the-arithmetic)
- [What was in the way](#what-was-in-the-way)
- [What the engine does](#what-the-engine-does)
- [Results](#results)
- [Six changes, one at a time](#six-changes-one-at-a-time)
- [Trading exactness for reads](#trading-exactness-for-reads)
- [What did not work](#what-did-not-work)
- [Next: 223 GB](#next-223-gb)
- [Build it, bring a model, measure your machine](#build-it-bring-a-model-measure-your-machine)

## The arithmetic

A mixture-of-experts model does not use all of itself for a token. In each of the 48 layers a small router picks 10 experts out of 512.

| | |
|---|---:|
| All experts together | 33,812 MiB |
| One expert: 33,812 / (48 × 512) | 1.38 MiB |
| What one token uses: 480 experts | 660 MiB, 2% |
| The cache that fits beside macOS on 24 GB | 10,238 MiB, 30% of the experts |
| Picks the cache already holds, measured | 90 to 93% |
| **Left to read from the SSD, per token** | **46 to 66 MiB** |

30% of the experts answer nine picks in ten, because the router keeps coming back to the same ones. The n-gram table is a lookup: it stays on the SSD and only the rows in use are read.

So the question is not whether 68 GB fits in 24. It is how long 46 to 66 MiB take to arrive:

| Reading at | Time per token | Speed that allows |
|---|---:|---:|
| 0.22 GB/s, one 16 KB page fault at a time | 0.22 to 0.31 s | about 3 to 5 tok/s |
| 4.2 GB/s, what the engine reaches while it writes | 11 to 16 ms | 60 to 87 tok/s |
| 6.9 GB/s, what the SSD can do | 7 to 10 ms | 100 to 143 tok/s |

Stock llama.cpp 1.1.1 measured 3.6 to 5.1 tok/s: the first row. In the second row the SSD stops being the limit, and the time goes to the GPU and to the waiting between the two.

The sizes are what the engine logs when it loads the model ([rec-nonos-1.log](../bench/2026-12-13/record/rec-nonos-1.log)); 10 of 512 is in [the file's header](../bench/2026-12-13/model-facts.txt). The last column is division, not a measurement.

## What was in the way

The model file is mapped into memory. When an expert is missing, llama.cpp copies it out of that map, and the kernel fetches it one 16 KB page at a time, each page waiting for the one before. An SSD is fast when it has several large requests to work on at once, and this gives it one tiny request. On the M5's SSD:

- 16 KB page faults, one at a time: **0.22 GB/s**
- large reads, four or more in flight: **6.9 GB/s**

It is the same drive, 31 times apart. The faults also fill the page cache with experts, which takes memory away from the expert cache.

## What the engine does

[engine/moe-fast-read.patch](../engine/moe-fast-read.patch) changes how llama.cpp gets a missing expert.

```mermaid
flowchart TD
    T([next token]) --> R[router picks 10 of 512 experts<br/>in each of 48 layers]
    R --> C{in the 10 GB<br/>GPU expert cache?}
    C -->|"hit, 90 to 93%"| G[GPU computes the cached experts]
    C -->|miss| P[parallel direct reads<br/>1 MiB pieces, no page cache]
    P --> S[(SSD<br/>68 GB of weights)]
    S -->|"up to 6.9 GB/s"| K[written straight into<br/>the cache slot]
    K --> G2[GPU computes the misses]
    G -. "split-phase: runs while<br/>the misses are read" .- P
    G --> O([token out])
    G2 --> O
    O -->|MTP head drafts<br/>3 to 6 tokens ahead| T
```

A prompt takes another path. A chunk of 1024 tokens uses nearly every expert of a layer, so the engine reads each needed expert once for the whole chunk, with the same parallel direct reads, instead of copying it out of the memory map one 16 KB page fault at a time.

```mermaid
sequenceDiagram
    participant P as prompt, 2053 tokens
    participant E as engine
    participant S as SSD
    participant G as GPU
    P->>E: chunk of 1024 tokens
    loop each of 48 layers
        E->>S: parallel direct reads of the experts the chunk uses
        S-->>E: about 0.7 GB at SSD speed
        E->>G: experts for 1024 tokens at once
    end
    Note over P,G: 80 s to the first word before, 30 s now
```

A fanless MacBook Air heats within a minute of writing, so the 1000-token answers and anything after the first minute run slower. After ten minutes of nonstop writing it holds 8.6 to 10.9 tok/s at 13 to 16 W. At the start it draws about 22 W, 2 joules per token for the whole Mac.

## Results

Every bar and point below comes from the raw logs in [bench/2026-12-13](../bench/2026-12-13): one M5 MacBook Air with 24 GB, the same model and the same command line for both engines. llama.cpp master ignores the draft settings a request asks for, so it drafts the same for every request. The 1000-token numbers are the average of two runs each, run in turn (master, NØNOS, master, NØNOS) from a cool start.

```mermaid
---
config:
  xyChart:
    width: 860
    height: 360
  themeVariables:
    xyChart:
      plotColorPalette: "#e0249a"
---
xychart-beta
    title "300-word answer, tokens per second (higher is better)"
    x-axis ["llama.cpp master, 13 Dec", "NØNOS engine"]
    y-axis "tok/s" 0 --> 20
    bar [14.8, 16.9]
```

```mermaid
---
config:
  xyChart:
    width: 860
    height: 360
  themeVariables:
    xyChart:
      plotColorPalette: "#e0249a"
---
xychart-beta
    title "1000-token answer, tokens per second, two runs each: +48%"
    x-axis ["llama.cpp master, 13 Dec", "NØNOS engine"]
    y-axis "tok/s" 0 --> 16
    bar [10.2, 15.2]
```

```mermaid
---
config:
  xyChart:
    width: 860
    height: 360
  themeVariables:
    xyChart:
      plotColorPalette: "#e0249a, #8e8e93"
---
xychart-beta
    title "Speed through one 1000-token answer, per 100 tokens (pink: NØNOS, grey: llama.cpp master)"
    x-axis "tokens written" [100, 200, 300, 400, 500, 600, 700, 800, 900]
    y-axis "tok/s" 0 --> 22
    line [11.3, 12.6, 16.0, 15.2, 20.4, 16.6, 17.7, 18.8, 17.3]
    line [11.2, 10.4, 9.9, 10.7, 12.6, 14.2, 11.3, 11.5, 10.6]
```

```mermaid
---
config:
  xyChart:
    width: 860
    height: 360
  themeVariables:
    xyChart:
      plotColorPalette: "#e0249a"
---
xychart-beta
    title "Seconds to the first word of a 2000-token prompt (lower is better)"
    x-axis ["llama.cpp master", "NØNOS, 8-token chunks", "NØNOS, 1024-token chunks"]
    y-axis "seconds" 0 --> 90
    bar [79.5, 79.4, 30.2]
```

| Same model, same Mac, same command line | 300-word answer | 1000-token answer | Reading the prompt |
|---|---:|---:|---:|
| llama.cpp 1.1.1 release | 3.6 to 5.1 tok/s | | 2.5 tok/s |
| llama.cpp master, 13 December 2026 (its own expert cache) | 14.8 tok/s (13.2 to 16.0) | 10.2 tok/s (9.2 to 11.2) | 24 tok/s |
| NØNOS engine | **16.9 tok/s** (15.9 to 17.8), best **19.3** | **15.2 tok/s** (14.6 to 15.7) | **68 to 73 tok/s**, 30 s to the first token of 2053 |

The master and NØNOS rows come from rounds run in turn on one Mac, each started cool, with a 10 GB cache and the same MTP drafts. The 1000-token column is from a second session on full power; the first ran on a charger that gave only 17 W, under what the Mac draws, and measured 8.5 against 10.2. The best 300-word run and the prompt column are the current engine's one-command benchmark. In that benchmark the 1000-token answer came last, on a Mac already hot, and ran at 8.4 tok/s.

**Energy.** In those 1000-token runs the whole Mac used 1.51 and 1.61 joules per token with the engine, 1.80 and 2.39 with llama.cpp master.

## Six changes, one at a time

Six things took it from 3.6 to 16 to 18 on prose, 19 on code edits, and from 2.5 to 73 on prompt reading, each measured on its own:

1. **Parallel direct reads.** The fill reads missed experts at about 4.2 GB/s instead of 0.22, which took writing to 10.5 to 11.8 tok/s.
2. **A bigger expert cache, without Metal residency sets.** Going from a 6 GB to a 9 to 10 GB cache lifts the hit rate from 87% to 93%. With the same 9 GB cache, turning residency sets off took writing from 10.7 to 11.0 tok/s to 12.9 to 13.4. At 12 GB it drops back to 12 tok/s and at 14 GB the Mac swaps, so on 24 GB the cache is 10 GB; other Macs get theirs from their own RAM.
3. **The model's own MTP head drafts two tokens ahead**, and the 180B checks both in one pass: 16.1 to 16.4 tok/s, four runs out of four on the charger, temperature 0. With the chat's normal sampling (temperature 0.6) fewer drafts land and it writes at 13 to 15 tok/s.
4. **Split-phase experts.** When a layer's router picks its experts, the GPU computes the ones already in the cache while the SSD reads the missing ones, then computes those. Before, the GPU sat idle for every read. Each part reads the other's experts as zero, so the answers are bit-identical (checked by hash on every run): 16.8 to 18.3 tok/s on the same prompt. `LLAMA_MOE_SPLIT=0` turns it off.
5. **Draft settings per request.** Upstream llama.cpp ignores the draft length a request asks for, so one server drafted the same for chat and for code. The patch turns per-request length and confidence cutoff back on. Chat drafts three tokens ahead. The agent drafts six with a 0.7 cutoff, because an edited file repeats the file it just read and 99% of its drafts land: code edits went from 14.4 to **19.2 tok/s**, with the same answers, in three rounds run in turn on one server on a hot Mac. A cutoff does not help prose: it dropped a quarter of the drafts without making the answer faster.
6. **Big prompt chunks, read straight from the SSD.** A chunk of many tokens uses nearly every expert of a layer, so llama.cpp copies them all to the GPU, out of the memory-mapped model: on a model bigger than RAM that is a chain of 16 KB page faults at 0.2 GB/s. With 64-token chunks a prompt read at 3.9 tok/s. The engine had worked around it by reading prompts 8 tokens at a time through the expert cache, 26 tok/s. Now the copy for a big chunk is a set of parallel direct reads from the model file, the same reads the cache uses, so every expert is read once per 1024-token chunk at SSD speed: a 2052-token prompt went from 80 s to the first token to **28 s**, 26 to **73 tok/s**, measured on a hot Mac; generation speed did not change.

## Trading exactness for reads

**Cache-aware routing, off by default.** The router picks 10 of 512 experts per token ([from the model file](../bench/2026-12-13/model-facts.txt)), and many picks are close calls. With `LLAMA_MOE_ROUTE_BIAS=0.25` the engine scores experts already in the cache 25% higher before the pick, so a close call goes to an expert it already holds. The weights the chosen experts get stay unbiased. Measured on 4,096 tokens of text against the unbiased model, and in sessions run in turn on one Mac:

| Bias | Cache hits | Reads from the SSD | Perplexity | Same top token as unbiased | Speed on a hot Mac |
|---|---:|---:|---:|---:|---:|
| none | 90.0% | | 5.43 | | 10.0 tok/s |
| 0.25 | 93.3% | a third fewer | 5.40 | 91.6% | **10.6 tok/s (+7%)** |
| 0.5 | 94.6% | 46% fewer | 5.36 | 91.1% | no faster |

The text it predicts is as good, but about one token in twelve differs from the unbiased model's, so it stays off unless you ask for it: `ggfat speed --use --lean` keeps it when the last `--record` found it fastest, and `LLAMA_MOE_ROUTE_BIAS=0.25` in the environment switches it on by hand. On 30 December, with the helper model, the engine waited for the SSD 3% of the time with it and 15 to 19% without. Which one writes faster is still open: the chip slowed down during that run.

**Leaning harder, with the first choices kept.** `LLAMA_MOE_ROUTE_PROTECT=4` picks the four experts the router wants most as without the cache, so that a much stronger lean only moves the weaker ones. The idea and the strength come from [splash-24gb](https://github.com/dlync/splash-24gb), which reports 29 to 30 tok/s without it and about 42 with it, on a 24 GB M5 with the Q2_0 file of this model. With its own way to compute the experts in memory while the others are read, it reports about 49, and 45 in an agent session of ten turns (its README, read on 1 January 2027: code, tool calls and explanations, temperature 0.7, a cool MacBook Air). That is faster than our 38.2, which is the IQ2_XS file at temperature 0. The two have not been run side by side. Its bonus of 2 on the raw score is a factor of 7.4 here: `LLAMA_MOE_ROUTE_BIAS=6.4`. With this engine it gave [35 to 38 tok/s](../bench/2026-12-31/README.md); what it does to long answers is not measured. Only passes of up to 32 tokens lean, so a long prompt is read exactly.

**Using fewer experts: tried, not built.** On the 35B, 6 experts per token instead of 8 raised the perplexity from 3.19 to 3.45, 4 to 4.15 and 2 to 14.07. Leaving out only the experts with a small share of the weight did no better ([30 December 2026](../bench/2026-12-30/README.md)).

**Which expert to drop.** The engine scores every cached expert by its chance of being needed next, instead of llama.cpp's age rule. The answers are the same and there are fewer reads. Replaying routing recorded from two small models (OLMoE 7B and Granite 1B MoE) through the engine's own code, the cache finds 3 to 7 points more of the experts at one token per pass, and 14 to 33 points more when four drafted tokens are checked at once with a quarter of the experts cached. The gain shrinks as the cache holds more. On the 180B it changes nothing you would notice: 89.83% of experts found against 89.65%, and a speed difference of 1.7%, less than two runs of the same rule differ (M5 with 24 GB, 10 GB cache, [27 December 2026](../bench/2026-12-27/README.md#the-eviction-rule-on-the-180b)). [research/eviction](../research/eviction/README.md) has the replays and the script.

## Being tried: reading ahead of the next layer

**Off by default.** With `LLAMA_MOE_EARLY=8` the engine runs the next layer's router on what the current layer starts from, and reads up to eight of the experts it names that are not in the cache. The next layer picks its experts as always. The ones already read are copied in, the others are read as before, and a wrong guess costs one read. The guesses land in memory of their own and never push an expert out of the cache.

On the 180B and a 24 GB M5 (29 December, one round, temperature 0) the answers were identical and the time spent waiting for the
SSD fell from 22.0 to 10.3 seconds, with the DFlash2 helper drafting. Whether tokens come sooner is open: the same setup swung
between 15 and 21 tok/s that morning. The [numbers](../bench/2026-12-29/README.md) are from the first version, which also asked the GPU
for the guess in a trip of its own. That trip is gone.

`ggfat speed --engine` compares 4, 8 and 12 experts read ahead with the engine as it is, and `--record` tries 8 with the helper and cache-aware routing.

## Being tried: in the patch, off by default

Together with the helper and leaning toward the cache they took the 180B from 23.9 to 38.2 tok/s on 31 December, with other words in the answers: [the numbers](../bench/2026-12-31/README.md). The Q2_0 file is not measured on a Mac.

- **`LLAMA_MOE_PROMPT_AHEAD=3`** reads the next layers' weights while the GPU computes this one, when a prompt is read in big chunks. On a 35B, the answer and the odds of the 20 likeliest words were the same with and without it.
- **`LLAMA_MOE_READ=1024,3072`: a long prompt gets the room it needs.** A chunk reads every expert from the SSD once however long it is. With chunks of 8,192 tokens and not 1,024 the M5 read a prompt of 11,917 tokens in 88 seconds and not 173, with the same answer. But such chunks need gigabytes to work in. So the engine starts with `-ub 8192`, and only for prompts of more than 2,048 tokens it shrinks the expert cache to 3,072 MiB and takes the room. Before the model writes, the whole cache is back and everything runs in chunks of 1,024. On the M5 changing over took 0.4 and 0.9 seconds and the answer stayed the same. Start it with `--spec-draft-n-ubatch 1024` too: without that the MTP head takes working memory for chunks of 8,192 and never gives it back. The first run on the M5 was without it and wrote 1.6 tok/s after the prompt. With it, the M5 read 11,898 tokens in 87 seconds and not 163 to 170, and then wrote 6.4 tok/s where the small chunks wrote 7.0 and 8.6. So the whole answer comes much sooner, but the first words after a long prompt are a little slower. GGFAT switches this on by itself on a Mac with a context of 32k, an expert cache of at least 9 GB and an engine that can do it. `LLAMA_MOE_READ=0` switches it off.
- **Tried and taken out again: filling the cache before the answer.** After a long prompt the engine read the experts the prompt had used most, up to 10 GB in 1.6 seconds, before it wrote. On the M5 with 24 GB, 32k context, 10,872 tokens read and 200 written on 31 December 2026, it wrote 16.2 tok/s with half the cache filled and with all of it, and 17.0 and 16.5 without. The text was the same. The graphics chip was busy about 70% of the time in all four runs, so reading the experts is not what costs most.
- **`LLAMA_SPEC_JOINT=0.3`: guess ahead only while it pays.** The helper guesses 7 tokens every time, and a guess only counts when every one before it was right too. In prose fewer than a third were. Now the guess stops where the chance that all of it is right falls below 30%. It changes how far ahead the model looks, not what it writes. On the M5 prose went from 21.4 to 25.3 tok/s with it.
- **Early reads know about leaning.** With `LLAMA_MOE_ROUTE_PROTECT=4` only the first four choices of a token are certain to be used when they are not in memory, so only those are read early.
- **`LLAMA_GPU_TIMING=1` says when the GPU stood still**, sorted by the length of the pause: the hand-over of work, a trip to the CPU or the SSD, or the time between two passes.
- **`LLAMA_MOE_ROUTE_NEED=0.2`: read an expert only when the pass as a whole needs it.** Leaning looked at one token at a time. What costs time is a read, and a read serves every token of the pass. So a missing expert is read when the shares of the weight its tokens would give it add up to 0.2, else they take their next best. On the 35B, predicting 4,608 tokens with 30% of the experts in memory, it left 0.68 missing experts per layer where leaning by 6.4 left 1.45 and no leaning 4.46. The loss was 0.023 per token against 0.014 ([how it was measured](../research/routing/README.md)). It changes answers. On the M5 the 180B wrote 38.6 tok/s with it and 38.2 with leaning by 6.4, which is no real difference, and it misspelt a word. So nothing uses it.
- **Copies of up to 12 tokens.** Text that repeats the prompt can be taken over and checked up to 16 tokens at a time, with the early reads and split-phase that shorter passes have. The text was the same on a 35B. `--record` starts the server with it.
- **`LLAMA_SPEC_COPY=1`: copying goes on after a change, and stops where it does not pay.** An edited file is its old text with a few changes. llama.cpp forgets its place at every change, waits for 12 equal tokens (8 in the setups above) and then always sends the whole length. With this switch the engine remembers the place, goes on after four equal tokens, starts with 12 tokens and doubles while all of them are right. After a copy that was of little use it asks for twice as many equal tokens. It also keeps what it needs to take a wrong copy of 48 back without computing the right part again, which is cheap with Qwen's models. Played through with the engine's own code on files from this repository's history (1 January 2027, Linux, no model): 242 edits in 192 and not 177 tok/s, and 212 new files in 48.0 and not 46.8. New text gets next to nothing from copies, they must only not slow it down. That is for the 35B on a 24 GB M5: 26.4 ms a pass and 47.1 tok/s with its own draft heads are measured there, 3 ms for every token more in a pass is our estimate. With 2 or 5 ms the gain is about the same. With a small model on Linux the text was the same with and without it. Not run on a Mac yet.
- **`LLAMA_DRAFT_VOCAB=98304`: a guess looks at fewer words.** The model's own draft heads score all 248,044 words of the vocabulary for every token they guess. On the 35B that is one matrix of 3.1 ms, twice in a pass of about 47 ms (M5, IQ2_XS, 1 January 2027, `ggfat speed --where`). With this switch a guess reads only the first rows of it. A tokenizer numbers the words it merged first lowest, so those are the most used ones: the first 98,304 hold 99.5% to 100% of the tokens in this repository's Python, JavaScript, Lean and English and in llama.cpp's C++, counted with the tokenizer of Qwen3.5 35B. A word outside is never guessed, it only comes from the model itself, so the answer is still the model's own choice. When more than one word in 8 of the last 256 tokens is outside, as in some other languages, every word is scored again. With a small model on Linux the text was the same with and without it. Two single runs on the M5 (1 January 2027, 35B IQ2_XS) wrote 53.3 tok/s with it and 55.5 without, which is inside the noise: no gain is shown yet.
- **`--shard lighter.gguf`: lighter copies of the tables that stay in memory.** A pass of the 35B that checks two guesses moves about 3.9 GB through the GPU, and the M5 moves the big tables at 97 to 103 GB/s (1 January 2027, measured without a model). So fewer bytes are the way to a shorter pass. Most of what is always in memory is Q6_K, next to experts in 2 bits. `engine/build.sh` also builds `lighter`, which writes chosen tables once more in another format into a small file, and the engine uses them in place of the model's own: `lighter lighter.gguf q5_K 'q6_K$' model-00001-of-00002.gguf model-00002-of-00002.gguf`. Nothing is downloaded, the model file stays as it is, and a file made from another model is refused. Unlike the other switches it changes what the model computes. Checked with a tiny model on Linux; its quality on the 35B and its speed on a Mac are not measured yet.
- **`LLAMA_MOE_QUEUE=1`: the GPU does not wait for the CPU between the router and the experts.** Until now the GPU stood still in every layer: the CPU read which experts the router had picked, looked up their slots, and only then sent the next piece of work. But the first half of split-phase only needs to know which experts are in memory, and that is known before the router picks. So it is queued right behind the router. While the GPU works on it, the CPU reads the picks at a mark in the queue and fetches the missing experts for the second half. On a 24 GB M5 it gained 1% on 31 December, 31.4 to 31.8 tok/s with the same text. We expected much more: the GPU did wait for something else, half of it the SSD ([numbers](../bench/2026-12-31/README.md)). The answer and the odds of the likeliest words are the same with and without it on a 35B, on a software GPU that has to take the slower way around the mark.
- **Leaning no longer stops the GPU.** Cache-aware routing hands every layer a small list, and the scheduler waited for the GPU to finish before copying it. It is copied in the queue now.
- **`LLAMA_METAL_CHUNK=32`** hands work to the GPU every 32 operations instead of 256, so it starts on a layer sooner.
- **`LLAMA_METAL_PROFILE=1`** times every operation on its own and prints at exit where the GPU spent its time. Much slower: use `ggfat speed --where`.
- **`LLAMA_METAL_IQ=1`, `2` or `3`: unpacking experts without idle lanes.** Most experts of the 180B are in IQ2_S and IQ2_XXS. A row of 2,560 weights is 80 groups of 32, and the kernels shared it over 32 lanes: in the third round half of them had nothing to do, so a fifth more rounds than needed. With `1` it is 16 lanes a row and two rows at a time, and no lane idles. With `2` the grid is read four weights at a time and a sign flips the weight itself, which saves a conversion and a multiplication per weight. `3` is both. The kernels' own source, run lane by lane on a processor, gives the right sums for IQ2_S, IQ2_XXS and IQ1_M. `ggfat speed --gpu` times all four on your GPU in less than a minute, without a model, and `--record` uses the fastest. On an M5 MacBook Air, at about 1,450 MHz on 31 December, every expert of one pass took 41.0 ms before, 39.0 ms with `1`, 40.4 ms with `2` and 38.2 ms with `3`, and all four computed right. So it is 7% off the experts' own time, much less than the fifth that idle lanes suggested.
- **The Q2_0 file.** In the IQ2_XS file two of the three parts of every expert are in formats a GPU unpacks through lookup tables. In the Q2_0 file of the same model all three are plain 2-bit. `scripts/get-models.sh qwen38q2` gets it, then `ggfat speed qwen38q2 --record`.
- **Memory goes to the experts, not to old chats.** llama-server keeps finished conversations in memory, up to 8 GB of them, and up to 32 points to go back to in the open one, 131 MiB each for the 180B. On a 24 GB M5 that pushed 1,286 MB into swap after one prompt of 10,413 tokens; without the first and with two points it was about 130 MB. The 180B now runs with `--cache-ram 0 --ctx-checkpoints 3`. The price: going back to another long chat reads that chat again.
- **Stop between two layers.** A chunk of 8,192 tokens takes about a minute, and llama-server looks for a cancelled request only between chunks: Stop took 64 seconds on the M5. The engine now asks before each piece of the graph, and only while it reads a long prompt for one request. After such a stop the conversation is read again from the start.

## What did not work

These are not in the patch:

- **Reading experts by the word.** Drafting knows the next tokens before a pass starts, so if a token always needed the same experts, all layers could be read ahead at once. On 4,096 tokens of code and docs with the 35B, 30% of the experts in memory and 5 tokens a pass, what a token had used before named 26% of the missing experts, and only 26% of those reads were of use. Asking the next layer's router early finds 50% and 57% on the 180B.
- **Asking macOS to read the next layer's experts early** (`madvise`), guessed from co-occurrence counts and from running the next layer's router ahead. The guesses were right 5 to 28% of the time and the wasted reads slowed the real ones. A second try, with direct reads, is below.
- **Long n-gram drafts.** On a dense model they make edits fly; here they sank an edit to 3.9 tok/s although every draft was accepted. Checking 64 drafted tokens at once touches hundreds of different experts per layer, and each miss is an SSD read. Capped at 6 they tie MTP on edits and cost prose a little. On a model bigger than memory, drafts must stay short. That was measured when the engine still read through the page cache; copies of up to 12 tokens are being tried again.
- **Turning off the CPU's busy-waiting** for the GPU, and fewer CPU threads: 15.6 and 14.8 tok/s against 16.0.

## Next: 223 GB

**DeepSeek V4.1-Flash, 223 GB, on 24 GB.** `scripts/setup.sh --only deepseek41` downloads and checks it. It has not been timed on a Mac yet. We ran its real weights once on a small Linux machine, layer by layer, to see what it asks for: a 24 GB Mac finds 66 to 69% of its experts in memory, which allows about 4 to 7 tok/s. [The numbers](../bench/2026-12-27/README.md), and [the tool that runs a model bigger than your disk](../research/stream/README.md).

The ceiling is known before the download. One token uses 7.7 GB of DeepSeek's weights; the M5 moves 153 GB/s, so 20 tok/s is the most this Mac could do if the SSD cost nothing. It does cost something: 0.77 GB per token in the replay, against about 0.06 GB for the 180B.

Reading less is the open problem. Letting only the router's weakest picks lean toward experts already in memory cuts the reads by 37%, and changes about one token in eight. That is too many, so the engine does not do it.

Others are on the same road: the [DeepInfer-Mac](https://arxiv.org/pdf/2610.36564) paper runs a larger DeepSeek build on a 24 GB MacBook Air at 1.2 to 1.4 tok/s.

## Build it, bring a model, measure your machine

`engine/build.sh` builds it (about five minutes, needs `brew install cmake ninja`). The expert cache is sized from your RAM, so bigger Macs keep more experts in memory and miss less.

**Linux and Windows.** The same script builds the engine on Linux, for NVIDIA cards (CUDA) and others (Vulkan), and on Windows inside WSL2. So far it is only tested on Linux with a software GPU: the answers are identical to stock, the speed on a real card is unmeasured.

**Will it fit?** Ask before you download. This reads only the file's header, a few MB:

```bash
ggfat fit AtomicChat/DeepSeek-V4.1-Flash-1214-Uncensored-GSQ-RCO-GGUF
```

It lists the builds; add a file name to see how much stays in RAM, how much streams from your SSD, and the speed nobody can beat on your machine. `--ram 64 --ssd 7` plans for another one.

**Your own models.** Nothing in the engine is specific to Qwen3.8: it serves any GGUF mixture-of-experts model whose experts do not fit in memory. Run it directly:

```bash
~/local-ai/engine/bin/llama-server -m your-moe-model.gguf --cpu-moe --moe-cache-mib 10240 -ub 1024 -b 1024 -c 8192
```

`--cpu-moe` leaves the experts on the SSD, `--moe-cache-mib` sets the expert cache in GPU memory (about three quarters of your RAM minus 8 GB is a good start), and `-ub 1024` reads prompts in big chunks straight from the SSD. To list it in the dashboard, copy the `qwen38fn` entry of `server/models.json` into `~/local-ai/models.json` under a new name and change the path and file; `moe_cache` then sizes the cache from each Mac's RAM by itself.

**Measure your own Mac.** Every number above is from one 24 GB Apple M5. To measure yours, with the 180B and the engine installed:

```bash
~/local-ai/venv/bin/python scripts/bench_engine.py            # about 5 minutes
~/local-ai/venv/bin/python scripts/bench_engine.py --heat 10  # plus 10 minutes of nonstop writing
~/local-ai/venv/bin/python scripts/bench_eviction.py          # llama.cpp's eviction rule against ours
```

It starts the engine the way the dashboard does, then prints a table: the same 300-word answer three times, prompt reading and time to the first token at 128, 512 and 2048 tokens, a 1000-token answer with its slowest stretch, the whole Mac's watts and joules per token, and with `--heat`, the speed every half minute while the Mac warms up. It saves the result to `bench/`, naming your chip, RAM and macOS version and nothing else about the machine. If you run it on another Mac, [open an issue](https://github.com/NON-OS/ggfat/issues) with the table: 16 GB, 32 GB, 64 GB, M1 to M4 and Macs with fans are all unmeasured.
