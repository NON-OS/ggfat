# Unpacking each expert once per chunk: not built

While a prompt is read, `kernel_mul_mm_id_tensor` unpacks an expert again for every tile of 32 tokens that picked it.
Unpacking it once sounds like a large saving. The arithmetic says it is not. `python3 research/unpack-once/limit.py`:

```
an expert is unpacked 5.5 times a chunk of 8192 tokens
all unpacking: at most 0.28 of 6.88 ms a token, 4.1%
unpacking once saves at most 0.23 ms a token, 3.4%
keeping the unpacked experts in main memory adds 0.90 ms a token of reading
for a saving of 10% this kernel would have to unpack 3.0 times slower than assumed
```

There are two ways to unpack once:

- **Keep the unpacked experts in main memory.** They are about seven times as big as in the file, and every tile reads
  them. At 153 GB/s that alone costs more than the unpacking it saves. A cache on the chip could hide part of it; that is
  not measured.
- **Give a tile more tokens**, so that one unpacked piece in the GPU's own small memory serves them all. This is what the
  saving above is the limit for, and no tile size reaches it.

## What is assumed

The unpacking speed comes from `ggfat speed --gpu`, which runs another kernel, the one for a few tokens at a time. Its
time includes multiplying and reading, which makes the limit too high. But the kernel for prompts may unpack slower,
which would make it too low. The last line says how much slower it would have to be to matter. `ggfat speed --where
--prompt` on a Mac shows the share of all experts' work, and so whether that is possible.

Nothing here was run on a Mac. The inputs are Mac measurements of 31 December 2026 and the header of the model file.
