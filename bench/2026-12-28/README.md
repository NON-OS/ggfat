# 28 December 2026: ways to draft for the 180B

Qwen3.8 Flash-Next 180B at IQ2_XS (68 GB) on the NØNOS engine, on a fanless MacBook Air M5 with 24 GB. Run by its owner with
`ggfat speed qwen38fn`: four prompts of up to 300 tokens at temperature 0, every setup twice, in order and then in reverse, each
run started when macOS no longer reported heat. Tokens per second:

| | code | tests | edit | prose | all | tokens per pass | J/token |
|---|---:|---:|---:|---:|---:|---:|---:|
| no drafting | 12.2 | 12.8 | 11.4 | 12.0 | 12.1 | 1.00 | 2.45 |
| **as GGFAT runs it**, its own MTP head | 22.5 | 22.2 | 19.4 | 19.3 | **20.9** | 3.32 | 1.35 |
| DFlash2 helper, 3 ahead | 22.7 | 22.6 | 16.7 | 17.9 | 20.0 | 3.20 | 1.12 |
| DFlash2 helper, 5 ahead | 19.6 | 21.1 | 22.5 | 17.7 | 20.2 | 4.13 | 1.27 |
| DFlash2 helper, 7 ahead | 20.6 | 20.7 | **28.5** | 16.1 | 21.5 | 4.85 | 1.28 |

- Drafting saves energy as well as time: 1.35 joules for a token against 2.45, for the whole computer.
- The helper is not switched on. Seven tokens ahead is 47% faster on edits and 17% slower on prose, 3% faster over all.
- The GPU works 51 to 64% of the time. The rest is waiting: 17 to 25% is spent reading the SSD, 4 to 9% waiting for the router.

These are short answers. Over 1000 tokens the Mac gets warm and wrote 15.2 tok/s on [13 December](../2026-12-13). A chat samples
at temperature 0.6, where fewer guesses land: 12.9 tok/s over a 768-token answer the same day, while its screen was being recorded.
The numbers are copied from the table the command printed; its raw logs are on that Mac.
