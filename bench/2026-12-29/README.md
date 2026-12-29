# 29 December 2026

## The 180B with experts read early

Qwen3.8 Flash-Next 180B at IQ2_XS on a fanless MacBook Air M5 with 24 GB, `python3 scripts/speed.py --record` at commit 18e453a: up to 300
tokens at temperature 0, one round of each setup, two browsers open. Tokens per second, in the order they ran:

| | code | tests | edit | prose | waiting for the SSD | GPU, ms a step |
|---|---:|---:|---:|---:|---:|---:|
| as it is | 16.1 | 17.3 | 14.2 | 16.2 | 19.8 s | 0.365 |
| DFlash2 helper, 7 ahead | 16.5 | 15.9 | 22.3 | 12.6 | 22.0 s | 0.444 |
| helper, 4 experts early | 16.3 | 14.7 | 25.2 | 11.6 | 13.2 s | 0.450 |
| helper, 8 experts early | 19.0 | 17.5 | **28.2** | 11.6 | **10.3 s** | 0.407 |
| as it is | 22.4 | 22.2 | 18.0 | 20.2 | 19.1 s | 0.277 |
| as it is | 15.1 | 11.1 | 10.4 | 22.1 | 20.4 s | 0.391 |

**These speeds cannot be compared.** The same setup gave 16, 21 and 15 tok/s, with the GPU taking up to 40% longer for the same work.
macOS reported no or little heat in the slow runs and in the fast one, so the cause is still not known.

What does hold: every setup wrote the same four answers, and reading 8 experts early halved the wait for the SSD, for the same missing
experts. 51% of them were read early, and 57% of what was read early was needed. This first version also sent the GPU one more command
per layer (158,608 against 144,390) to fetch the guess.

## The 35B at a 128k context

Qwen4 35B-A3B at IQ2_XS with `-c 131072 -ctk q8_0 -ctv q8_0`, on four processor cores of a Linux machine with 16 GB, without drafting.

One prompt of 45,140 tokens: source files of llama.cpp, with four made-up facts hidden 3%, 35%, 65% and 96% of the way in. Asked for
all four at temperature 0 without thinking, it gave **4 of 4 right**. Before, a prompt that long was refused at 32,768 tokens.

| | |
|---|---:|
| Context memory | 1,700 MiB |
| Compute buffer | 311 MiB |
| Reading the prompt | 28.8 tok/s, 26 minutes |

This is one prompt, and finding a fact is easier than reasoning over a whole project. Not measured: anything past 45,140 tokens, and
speed and memory on a Mac.
