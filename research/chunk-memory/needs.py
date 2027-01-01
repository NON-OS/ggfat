"""What reading a long prompt in big chunks needs in memory, from sizes the engine's own allocator gave. python3 needs.py"""

# MiB for chunks of that many tokens: the engine's working memory, GPU and CPU part together, by length of the context
WORKING = {
    32768: {1024: 640, 8192: 4797, 12288: 7195},
    131072: {1024: 1263, 4096: 3788, 8192: 7572, 12288: 11355, 16384: 15138},
}
IN_GROUPS = {4096: 2893, 8192: 5206, 12288: 7808, 16384: 10409}      # the same at 131072 with LLAMA_QSA_GROUP=1024
FIXED = 3682                              # the weights that stay in memory, without the experts
KEPT = {32768: 1071, 131072: 1197}        # what the model keeps of the text: 16 bits a value at 32k, 4 bits at 128k
HELPER = 2300                             # the MTP head with small chunks: weights 1746, working memory 469, its own context about 85
EXPERTS_GB, SSD_GB_S = 33 * 1.0737, 6.9   # every chunk reads all the experts once


def needs(context: int, chunk: int, cache: int, working: float | None = None) -> float:
    return FIXED + KEPT[context] + cache + HELPER + (WORKING[context][chunk] if working is None else working)


# the largest setup that has run on the 24 GB Mac, with half a gigabyte of swap. What lies above it was not tried
FITS = needs(32768, 12288, 2048)


def without_tables(chunk: int) -> float:
    """Working memory at 128k if nothing in it grew with the context: what the same chunk takes per token at 32k."""
    return WORKING[32768][12288] / 12288 * chunk


def ssd_seconds(tokens: int, chunk: int) -> float:
    return tokens / chunk * EXPERTS_GB / SSD_GB_S


def main() -> None:
    print(f"at most {FITS:.0f} MiB has run on 24 GB")
    for context, chunk, cache in ((32768, 8192, 3072), (32768, 12288, 2048), (131072, 4096, 3072), (131072, 8192, 3072),
                                  (131072, 8192, 1024), (131072, 12288, 1024), (131072, 16384, 1024)):
        total = needs(context, chunk, cache)
        line = f"context {context:6} chunk {chunk:5} cache {cache}: {total:6.0f} MiB, {'fits' if total <= FITS else 'too much'}"
        if context == 131072:
            less = needs(context, chunk, cache, IN_GROUPS[chunk])
            line += f"; in groups {less:6.0f}, {'fits' if less <= FITS else 'too much'}; SSD {ssd_seconds(131072, chunk):4.0f} s"
        print(line)


if __name__ == "__main__":
    main()
