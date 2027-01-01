# 31 December 2026: 38 tok/s when leaning toward the cache, and prompts read twice as fast

Qwen3.8 Flash-Next 180B at IQ2_XS (68 GB) on the NØNOS engine built from 09ef7d1, on a fanless MacBook Air M5 with 24 GB, on wall
power. `ggfat speed --record`: four short prompts, answers of up to 300 tokens at temperature 0, two minutes of rest before each setup.
The present setup ran first and last, the others once. The GPU ran at 1,330 to 1,540 MHz and 97 to 103 °C throughout. Tokens per second:

| | code | tests | edit | prose | all | tokens per pass |
|---|---:|---:|---:|---:|---:|---:|
| **as GGFAT runs it**, its own MTP head, two rounds | 24.2 | 24.0 | 24.4 | 23.0 | **23.9** | 3.32 |
| helper, 8 experts read early | 26.7 | 25.2 | 36.1 | 18.7 | 26.7 | 5.64 |
| helper, lean 0.25, the GPU waits for the CPU | 30.7 | 26.3 | 49.2 | 19.5 | 31.4 | 5.64 |
| helper, lean 0.25 | 31.2 | 26.9 | 49.1 | 20.1 | 31.8 | 5.64 |
| helper, lean 6.4 after the first 4 | 35.1 | 29.6 | 54.5 | 21.1 | **35.1** | 5.74 |

Helper: DFlash2, 7 tokens ahead. All four setups with it also copy text of the prompt 12 tokens at a time, unpack experts the new way
and hand the GPU its work in smaller pieces. **None of them is on by default.**

- **Leaning changes the answer.** The router prefers experts that are in memory. With 6.4, its first four picks are left alone. The
  answers were read and nothing in them was wrong, but they stop at 300 tokens, some in the middle of a function. That is too short to
  say that the quality holds. Without leaning, all four answers were the same as with the present setup.
- **Prose gets slower.** The helper guesses 7 tokens every time, and in prose fewer than a third of them were right.
- **Not waiting for the CPU gained 1%** (31.4 to 31.8, the same text). We expected far more. The GPU did stand still a third of the
  time, but mostly for other reasons: with the queue, the reads that pass A used to hide are waited for in pass B instead
  (2.0 s hidden before, 0.03 s after).
- **The SSD is at most half of what is left.** With lean 6.4, 95% of the experts were in memory. Per pass the GPU still stood still for
  about 62 ms. The processor waited about 31 ms for missing experts, and the GPU may have been computing the cached ones during a part of
  that, so how much of the 62 ms the SSD costs is not known. Both are averages over all passes, the prompt's included.
- "Waiting for the router" is not comparable with earlier logs. The wait used to happen just before that timer started, now inside it.
- The new kernels take 7 to 8% off the experts' own time and compute right (`ggfat speed --gpu`: 41.0 ms before, 38.0 ms after).

## Later that day: stop guessing in time

The engine from f0f6bc4, the same Mac and the same four prompts. New: the helper stops guessing where the chance that all of its guess
is right falls below 30% (`LLAMA_SPEC_JOINT=0.3`).

| | code | tests | edit | prose | all |
|---|---:|---:|---:|---:|---:|
| as GGFAT runs it, two rounds | 23.8 | 23.6 | 23.2 | 20.0 | 22.7 |
| helper, lean 6.4 after the first 4 | 35.5 | 30.0 | 55.5 | 21.4 | 35.6 |
| the same, stops guessing below 30% | 36.4 | 35.8 | 55.2 | 25.3 | **38.2** |
| the same, 8 experts read early | 34.9 | 34.0 | 53.0 | 23.7 | 36.4 |

- In prose it guessed 354 tokens and not 660, and as many were right (199 and 203).
- Reading early no longer pays when leaning: there is little left to read, and it slows the rest down.
- The first round of the present setup got hot and slowed down in prose (1,126 MHz, 18.9 tok/s). The morning's 23.9 is the fairer number to compare with.
- The answers are other ones than without leaning, and are too short to judge the quality by. That is still open, so it stays off by default.

### Reading only what the whole pass needs: no gain

The engine from 6c6e825, the same prompts, one round, this time on the battery. `LLAMA_MOE_ROUTE_NEED=0.2` instead of lean 6.4:

| | code | tests | edit | prose | all |
|---|---:|---:|---:|---:|---:|
| as GGFAT runs it, two rounds | 24.2 | 23.6 | 22.1 | 19.6 | 22.3 |
| helper, lean 6.4 after the first 4 | 35.2 | 29.6 | 54.6 | 20.8 | 35.1 |
| helper, reads what the pass needs, stops guessing below 30% | 34.8 | 34.3 | 58.2 | 26.9 | 38.6 |
| the same, 8 experts read early | 33.6 | 32.2 | 55.0 | 24.5 | 36.3 |

38.6 against 38.2 is no difference for one round. It read less from the SSD (96.3% of the experts were in memory, 95.2% with lean 6.4), but its
code answer said "evets" for "evicts", the first plain mistake in any of these answers. We dropped it: `ggfat speed --use --lean` never picks it.

## Reading a long prompt: 68 to 136 tok/s, the same answer

`ggfat speed --prompt`, one prompt of 11,917 tokens. A chunk reads every expert from the SSD once however long it is, so longer chunks read
it less often. The room they work in comes out of the expert cache.

| | seconds | tok/s | answer |
|---|---:|---:|---|
| as GGFAT runs it, chunks of 1,024, first and last | 175.0, 171.0 | 68.1, 69.7 | |
| the SSD reads ahead | 163.5 | 72.9 | the same |
| chunks of 4,096, 6 GB of cache | 108.3 | 110.1 | the same |
| chunks of 8,192, 3 GB of cache | 87.6 | **136.1** | the same |

With chunks of 8,192 the GPU was at work for 82 s, so nearly all that is left is its own work and not the SSD. These runs had the small
cache for the whole answer, which would make writing slower. The engine now changes over by itself for a long prompt and takes the cache
back before it writes (`LLAMA_MOE_READ`). Its first run on the Mac, 11,898 tokens, then an answer of up to 120:

| | seconds | tok/s | then writes, tok/s | answer |
|---|---:|---:|---:|---|
| as GGFAT runs it, first and last | 151.8, 149.5 | 78.4, 79.6 | 5.9, 7.6 | the same |
| chunks of 8,192, 3 GB of cache | 92.6 | 128.4 | **1.6** | the same |
| chunks of 12,288, 2 GB of cache | 71.8 | 165.7 | **1.8** | the same |

It reads faster and then writes far too slowly, and swap grew by more than 1 GB, so that setup was not used. The log shows the MTP head taking
2.2 and 3.4 GB of working memory for the big chunks, where it needs 0.4, and keeping it. The second run gave it small chunks:

| | seconds | tok/s | then writes, tok/s | answer |
|---|---:|---:|---:|---|
| chunks of 1,024, first and last | 163.2, 169.6 | 72.9, 70.2 | 8.6, 7.0 | the same |
| chunks of 8,192, 3 GB of cache | 86.9 | **136.9** | 6.4 | the same |
| chunks of 12,288, 2 GB of cache | 76.9 | 154.6 | 5.8 | the same |

Swap grew by 0.55 GB at most and the memory pressure stayed normal. Writing starts a little slower, but reading and 120 tokens of answer take about
106 s and not 177 to 187. So chunks of 8,192 are now the default on Macs with 24 GB and more, for contexts of 32k. One run each. Writing right
after a long prompt is slow in every setup, and that is still open.

### Why it writes slowly after a long prompt

`ggfat speed --after`: 120 tokens each, one engine, chunks of 1,024 for the prompt, 3 guesses ahead as in the chat page.

| | tok/s | ms a pass | guesses right | heat |
|---|---:|---:|---:|---|
| after a short prompt | 22.2 | 131 | 79 of 117 | 0 to 0 |
| right after reading 11,898 tokens | **6.3** | 337 | 64 of 163 | 0 to 2 |
| the same answer again, once the Mac was cool | 14.9 | 143 | 64 of 163 | 0 to 0 |
| the same, 6 guesses ahead | 9.7 | 226 | 66 of 312 | 0 to 0 |

A long context alone costs little: 143 ms a pass and not 131. The helper guesses worse there, which takes 22 down to 15. The rest, from 15 to 6,
comes from the hot chip and from experts that are not in memory yet. This run cannot tell these two apart, because the third row repeated an
answer whose experts had just been read.

### What a warm Mac does to the same three answers

The 180B was started seven times in a row, as the dashboard starts it and as `ggfat speed` does, and asked the same three things: 96 tokens,
the same 96 again, and 200 tokens of code. M5 MacBook Air 24 GB, fanless, IQ2_XS, context 32k, temperature 0.

| start | heat (0 to 4) | tok/s | chip W | GPU MHz |
|---|---:|---|---:|---:|
| 1, as the dashboard | 0 | 13.8, 16.6, **25.0** | 15 to 17 | 1,342 to 1,534 |
| 2, as `ggfat speed` | 0 | 14.4, 16.6, 25.1 | 17 to 18 | 1,445 to 1,538 |
| 4 | 1 | 14.4, 16.5, 24.8 | 17 to 18 | 1,461 to 1,512 |
| 5 | 2 | 11.3, 11.9, 18.8 | 11 | 1,172 to 1,252 |
| 6, as `ggfat speed` | 2 | 11.7, 11.9, 14.1 | 10 to 12 | 1,055 to 1,320 |
| 7, as the dashboard | 2 | 8.0, 7.4, **15.8** | 10 | 1,009 to 1,143 |

How it is started makes no difference. After a few minutes of work the chip gets 10 watts instead of 17, and that is the speed of a real day.
In start 7 macOS also unpacked 2 GB of compressed memory during one answer. The fast numbers in this file are from a cool Mac.
`ggfat speed --hot` measures the warm one, and compares ways to need less energy for a token.

The numbers are copied from the tables the commands printed; the raw logs are on that Mac.
