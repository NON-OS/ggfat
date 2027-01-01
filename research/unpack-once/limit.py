"""The most that unpacking each expert once per chunk could save while the 180B reads a prompt: python3 research/unpack-once/limit.py

Today `kernel_mul_mm_id_tensor` unpacks an expert again for every tile of 32 tokens that picked it."""
from __future__ import annotations

LAYERS, EXPERTS, PICKS = 48, 512, 10            # from the header of the IQ2_XS file, as are the next two
WEIGHTS = 3 * 2560 * 640                        # of one expert: gate, up and down
PACKED = 35.455e9 / (LAYERS * EXPERTS)          # bytes of one expert in the file, on average
CHUNK, TILE = 8192, 32                          # tokens
GPU_MS = 82e3 / 11_917                          # a prompt token, GPU at work: M5, 31 December 2026, chunks of 8,192
PASS_S, PASS_TOKENS = 41.0e-3, 5                # ggfat speed --gpu, same day: every expert of a pass of 5 tokens, unpacked and multiplied
MEMORY = 153e9                                  # bytes a second


def limit() -> dict[str, float]:
    """Milliseconds for one prompt token."""
    tiles = CHUNK * PICKS / EXPERTS / TILE + 0.5                     # for each expert: its last tile is half full on average
    rate = PASS_TOKENS * PICKS * LAYERS * WEIGHTS / PASS_S           # weights a second. It includes multiplying, so unpacking costs less
    all_experts = LAYERS * EXPERTS
    unpack = all_experts * WEIGHTS * tiles / rate / CHUNK * 1e3
    return {"tiles": tiles, "unpack": unpack, "saved": unpack * (1 - 1 / tiles),
            # kept as 16-bit numbers in main memory, every tile reads them from there and no longer the packed ones
            "kept_read": all_experts * (2 * WEIGHTS * tiles - PACKED * tiles) / MEMORY / CHUNK * 1e3}


def main() -> None:
    at = limit()
    print(f"an expert is unpacked {at['tiles']:.1f} times a chunk of {CHUNK} tokens")
    print(f"all unpacking: at most {at['unpack']:.2f} of {GPU_MS:.2f} ms a token, {at['unpack'] / GPU_MS:.1%}")
    print(f"unpacking once saves at most {at['saved']:.2f} ms a token, {at['saved'] / GPU_MS:.1%}")
    print(f"keeping the unpacked experts in main memory adds {at['kept_read']:.2f} ms a token of reading")
    print(f"for a saving of 10% this kernel would have to unpack {0.1 * GPU_MS / at['saved']:.1f} times slower than assumed")


if __name__ == "__main__":
    main()
