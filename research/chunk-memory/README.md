# Chunks of 12,288 and 16,384 tokens at 128k of context: too big for 24 GB as it is

Every chunk of a prompt reads all experts from the SSD once, so only longer chunks can read 131,072 tokens in a minute.
Chunks of 8,192 spend 82 s on the SSD alone. `python3 research/chunk-memory/needs.py`:

```
at most 16296 MiB has run on 24 GB
context  32768 chunk  8192 cache 3072:  14922 MiB, fits
context  32768 chunk 12288 cache 2048:  16296 MiB, fits
context 131072 chunk  4096 cache 3072:  14039 MiB, fits; without the tables  12649, fits; SSD  164 s
context 131072 chunk  8192 cache 3072:  17823 MiB, too much; without the tables  15048, fits; SSD   82 s
context 131072 chunk  8192 cache 1024:  15775 MiB, fits; without the tables  13000, fits; SSD   82 s
context 131072 chunk 12288 cache 1024:  19558 MiB, too much; without the tables  15398, fits; SSD   55 s
context 131072 chunk 16384 cache 1024:  23341 MiB, too much; without the tables  17796, too much; SSD   41 s
```

Chunks of 12,288 need about 3 GB less to fit, and 16,384 about 7 GB. "SSD" is a lower limit at 6.9 GB/s; the GPU's work is not in it.

Most of what grows with the context is two tables with a row per token of the chunk. For each token and layer the engine scores
every block of four tokens before it (4 bytes a block) and then writes down for every earlier token whether it is looked at
(2 bytes a token): 1.0 and 2.0 GB for chunks of 8,192. But a token looks at 2,048 places at most, and a list of those takes 64 MB.
Scoring 1,024 tokens at a time and keeping only the lists would make the working memory nearly independent of the context. "Without the
tables" is what is left then, the most this can give:

- Chunks of 12,288 would fit, with an SSD limit of 55 s. That leaves the GPU almost no time of its own, so reading must overlap it.
- Chunks of 16,384 would still not fit. The next largest part is the experts' output, 800 MB a table at 8,192 tokens, two or three at once.
  Working through a layer's experts in two halves of the chunk would save about 2 to 2.5 GB more, and then they would.
- Chunks of 8,192 fit at 128k already if the expert cache shrinks to 1 GB. Today GGFAT uses 4,096 there. A cache that small was not tried.

## Where the sizes come from

The engine itself worked them out without loading weights (`no_alloc`), on Linux, from the header of the real model file and with
the extra room Metal asks for. Nothing was run on a Mac for this page. For chunks of 1,024 at 32k it gives 640 MiB of working
memory; the engine's log from the M5 (bench/2026-12-13) says 604. How that splits into a GPU and a CPU part differs, so only the sum is used.
What fits is judged by the largest setup that has run on the M5, once, with 0.55 GB of swap and normal memory pressure (bench/2026-12-31), not by
a limit that was looked for.
