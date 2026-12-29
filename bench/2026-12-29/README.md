# 29 December 2026: the 35B at a 128k context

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
