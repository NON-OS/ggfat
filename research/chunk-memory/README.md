# Chunks of 12,288 tokens at 128k of context: they fit when sparse attention works in groups

Every chunk of a prompt reads all experts from the SSD once, so only longer chunks can read 131,072 tokens in a minute.
Chunks of 8,192 spend 82 s on the SSD alone. `python3 research/chunk-memory/needs.py`:

```
at most 16296 MiB has run on 24 GB
context  32768 chunk  8192 cache 3072:  14922 MiB, fits
context  32768 chunk 12288 cache 2048:  16296 MiB, fits
context 131072 chunk  4096 cache 3072:  14039 MiB, fits; in groups  13144, fits; SSD  164 s
context 131072 chunk  8192 cache 3072:  17823 MiB, too much; in groups  15457, fits; SSD   82 s
context 131072 chunk  8192 cache 1024:  15775 MiB, fits; in groups  13409, fits; SSD   82 s
context 131072 chunk 12288 cache 1024:  19558 MiB, too much; in groups  16011, fits; SSD   55 s
context 131072 chunk 16384 cache 1024:  23341 MiB, too much; in groups  18612, too much; SSD   41 s
```

"SSD" is a lower limit at 6.9 GB/s; the GPU's work is not in it.

Most of what grows with the context is two tables with a row per token of the chunk. For each token and layer the engine scores
every block of four tokens before it (4 bytes a block) and then writes down for every earlier token whether it is looked at
(2 bytes a token): 1.0 and 2.0 GB for chunks of 8,192. Only the rows of the tokens at work are needed, though, and no token needs
another's. With `LLAMA_QSA_GROUP=1024` the engine makes both tables for 1,024 tokens, lets those tokens read, and uses the same memory
for the next 1,024. Off by default. What that gives at 128k ("in groups" above):

- Chunks of 8,192 need 2.4 GB less and fit with the 3 GB expert cache. Without groups they only fit with 1 GB.
- Chunks of 12,288 need 3.5 GB less and fit with a 1 GB cache, by 0.3 GB. Their SSD limit is 55 s, which leaves the GPU almost no time
  of its own, so reading must overlap it. A cache that small was not tried with them.
- Chunks of 16,384 need 4.7 GB less and still do not fit. The next largest part is the experts' output, 800 MB a table at 8,192 tokens, two or
  three at once. Working through a layer's experts in two halves of the chunk would save about 2 to 2.5 GB more, and then they would.
- At 32k nothing is won: the experts' output is the largest part there. At 256k chunks of 8,192 need 4.9 GB less.

Groups of 512 save no more at 128k, and groups of 2,048 save less for short chunks.

## What did not work

The first version needed 2.3 GB more than before, whatever the size of the groups. It wrote the groups into a table made with
`ggml_new_tensor`. That has no operation behind it, and the allocator gives such tensors their place before anything runs, so the
tables of all twelve layers were there at once. Now the table takes its shape from the queries, and lives only as long as its layer.

A list of the 2,048 places a token looks at, in place of the table, would take 64 MB for 8,192 tokens, but needs a Metal kernel that reads lists.
Groups get nearly all of it without one: 7,808 MiB of working memory for chunks of 12,288, where 7,195 is what is left with no tables at all.

## Same answers

The real 35B (IQ2_XS, the same kind of attention) on a Linux processor:

- 8,192 tokens of GGFAT's own pages and code in chunks of 2,048, half of them scored: groups of 512 gave the same file of probabilities, byte for
  byte (perplexity 6.3824). Groups of 300: the same most likely token every time, no probability off by more than 0.005 points of 100.
- A prompt of 4,670 tokens and 60 written: groups of 1,024 gave the same tokens with the same probabilities. Groups of 512 gave another word at
  the 38th, where two were nearly as likely. They leave a rest of fewer than 64 tokens, which the processor code works out another way. A plain
  change of the chunk from 2,048 to 1,024, without groups, moves the probabilities more than that did.
- With the groups broken on purpose (every group sees the places of the first) perplexity goes from 4.63 to 6.30 on the first half.

The Metal code has not run with groups, and neither has the 180B.

What the groups cost in time on a GPU is not known: `NONOS_LOCAL_CONTEXT=131072 ggfat speed --prompt --groups` measures it. `NONOS_LOCAL_CONTEXT=131072 ggfat speed --long`
reads 125,000 tokens with and without them. At 128k the model's memory
is kept in 4 bits, and each group unpacks it again.

## Where the sizes come from

The engine itself worked them out without loading weights (`no_alloc`), on Linux, from the header of the real model file and with
the extra room Metal asks for. Nothing was run on a Mac for this page. For chunks of 1,024 at 32k it gives 640 MiB of working
memory; the engine's log from the M5 (bench/2026-12-13) says 604. How that splits into a GPU and a CPU part differs, so only the sum is used.
What fits is judged by the largest setup that has run on the M5, once, with 0.55 GB of swap and normal memory pressure (bench/2026-12-31), not by
a limit that was looked for.
