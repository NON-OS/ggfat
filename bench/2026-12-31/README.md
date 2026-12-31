# 31 December 2026: leaning toward the cache, longer copies, and a wait that was not where we thought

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
- **The SSD is half of what is left.** With lean 6.4, 95% of the experts were in memory. Per pass the GPU still stood still for about 62 ms,
  and for about 31 ms of it a missing expert was being read. These two are averages over all passes, the prompt's included.
- "Waiting for the router" is not comparable with earlier logs. The wait used to happen just before that timer started, now inside it.
- The new kernels take 7 to 8% off the experts' own time and compute right (`ggfat speed --gpu`: 41.0 ms before, 38.0 ms after).

The numbers are copied from the table the command printed; its raw logs are on that Mac.
