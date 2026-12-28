# 28 December 2026: ways to draft for the 180B

Qwen3.8 Flash-Next 180B at IQ2_XS (68 GB) on the NØNOS engine, on a fanless MacBook Air M5 with 24 GB. Run by its owner with
`ggfat speed qwen38fn`: four prompts of up to 300 tokens at temperature 0, every setup twice, in order and then in reverse, each
run started when macOS no longer reported heat. Tokens per second:

| | code | tests | edit | prose | all | tokens per pass |
|---|---:|---:|---:|---:|---:|---:|
| no drafting | 12.2 | 12.8 | 11.4 | 12.0 | 12.1 | 1.00 |
| **as GGFAT runs it**, its own MTP head | 22.5 | 22.2 | 19.4 | 19.3 | **20.9** | 3.32 |
| DFlash2 helper, 3 ahead | 22.7 | 22.6 | 16.7 | 17.9 | 20.0 | 3.20 |
| DFlash2 helper, 5 ahead | 19.6 | 21.1 | 22.5 | 17.7 | 20.2 | 4.13 |
| DFlash2 helper, 7 ahead | 20.6 | 20.7 | **28.5** | 16.1 | 21.5 | 4.85 |

- The command also printed joules per token. They are left out: the power reading for the same setup at the same speed went
  from 27 to 31 W in one round to 10 to 17 W in the other.
- The helper is not switched on. Seven tokens ahead is 47% faster on edits and 17% slower on prose, 3% faster over all.
- The GPU works 51 to 64% of the time. The rest is waiting: 17 to 25% is spent reading the SSD, 4 to 9% waiting for the router.

Two shorter runs later that evening, at 20:05 and 20:17, had the present setup at 12.2 and 10.3 tok/s, with the same command and engine.
It ran first both times, within a minute or so of another model run. They are not in the table. In the chat page that evening
the speed swung between 8 and 22 tok/s from answer to answer, also for the same prompt, with as many drafted tokens right. In the slow
runs the GPU took 0.36 and 0.43 ms for a command buffer, against 0.26 and 0.27 in the fast ones, for the same number of buffers and
the same cache hits, while reading the experts took 12 to 14% longer. So it is mainly not the SSD. The cause is not known yet.

At 20:38 the present setup was back at 22.1 tok/s (one round), against 22.2 with the engine's four switches on
(`ggfat speed --engine --quick`: direct maps, spin, aligned and small reads). The answers were the same. The wait for the router
fell from 4% to 0% and the GPU was at work 61% of the time instead of 54%, yet no token came sooner. The switches stay off.

These are short answers. Over 1000 tokens the Mac gets warm and wrote 15.2 tok/s on [13 December](../2026-12-13). A chat samples
at temperature 0.6, where fewer guesses land: 12.9 tok/s over a 768-token answer the same day, while its screen was being recorded.
The numbers are copied from the table the command printed; its raw logs are on that Mac.
