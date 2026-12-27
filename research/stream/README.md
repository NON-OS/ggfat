# Running a model that fits neither the memory nor the disk

Before you download 223 GB, you want to know two things: does this build of the model work, and how often will your
machine find an expert in memory instead of on the SSD. The second one sets the speed, and no file header tells you.

This runs the real model to find out, on a small machine, without keeping it:

```bash
LLAMA_SRC=~/local-ai/src/llama.cpp python3 research/stream/record.py \
  AtomicChat/DeepSeek-V4.1-Flash-1214-Uncensored-GSQ-RCO-GGUF \
  DeepSeek-V4.1-Flash-1214-GSQ-RCO-IQ2_XXS-Engram-Q3_K-00001-of-00007.gguf /tmp/routing 1024 some-code.txt some-prose.txt
research/eviction/replay.sh /tmp/routing/some-code-1.trace 0.073      # 0.073: the cache holds 7.3% of the experts
```

## How it works

A mixture-of-experts model runs its layers in order, and one pass over the whole text needs each layer once. So only
three layers of experts are ever on the disk: the one running and the next two, which are fetched meanwhile. A layer
that is done is punched out of the file again.

- llama.cpp gets a sparse file: the full size, but only the parts in use take up space.
- Weights that every token needs are fetched once and stay.
- The router's choice is the last thing computed before a layer's experts are read. The program stops there, writes the
  choice down and waits until the layer is on the disk.
- DeepSeek V4.1 and Qwen3.8 look up n-grams in a table that is tens of GB. llama.cpp announces the rows it will read,
  and only those are fetched.

llama.cpp itself is not changed. It prints how well the model predicts the second half of each text: a build that does
not work shows there at once.

It needs Linux, a built llama.cpp, a fast line, and memory for the weights every token uses. It downloads the model
minus its table, every time. The pieces come over HTTPS from Hugging Face, but parts of a file cannot be checked against
the hash of the whole one, so use this to measure and `scripts/setup.sh`, which checks the hashes, to install.

Two builds do not pick exactly the same experts. Against an earlier walker on the same machine and texts, the first four
layers agree on 99 to 100% of the picks and all 40 on 88 to 92%: rounding differs a little, and it adds up with depth.
