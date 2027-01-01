// A small expert cache for split_main.cpp: the engine's struct with two kinds of layers, and the experts in a real file.
#include "late_gpu.h"
#include "moe_cache_impl.inc"

static constexpr int LAYERS = 5, EXPERTS = 12, USED = 3, TENSORS = 2, MAX_TOKENS = 4;
static constexpr size_t SIZE[TENSORS] = { 20000, 300 };   // not whole pages, as in a model file

static uint8_t byte_of(int il, int ip, int e, size_t i) { return (uint8_t) (i*7 + il*53 + ip*101 + e*29 + (i >> 8)*13); }

struct small_cache {
    ggml_backend backend;
    ggml_backend_buffer host { true }, gpu;
    ggml_context * ctx = ggml_init({ 1u << 20, nullptr, false });
    std::vector<std::vector<uint8_t>> banks;
    llama_moe_cache::impl * cache = new llama_moe_cache::impl();

    ggml_tensor * tensor(ggml_type type, int64_t a, int64_t b, int64_t c, ggml_backend_buffer * buf) {
        ggml_tensor * t = ggml_new_tensor_3d(ctx, type, a, b, c);
        t->buffer = buf;
        return t;
    }

    // file: the experts of all layers, one tensor after the other. writable: the processor writes into the slots, as on a Mac
    small_cache(uint8_t * file, bool writable) : gpu { writable } {
        ggml_set_no_alloc(ctx, true);
        cache->n_expert_used = USED;
        cache->layers.resize(LAYERS);
        cache->devices.emplace_back();
        cache->devices[0].backend = &backend;
        cache->groups.resize(2);
        for (auto & g : cache->groups) {
            g.id = 0;
            g.n_slots = USED*MAX_TOKENS + 1;
            for (int ip = 0; ip < TENSORS; ++ip) {
                g.banks.push_back(tensor(GGML_TYPE_I8, SIZE[ip], 1, g.n_slots, &gpu));
                banks.emplace_back(ggml_nbytes(g.banks[ip]));
                g.banks[ip]->data = banks.back().data();
            }
            g.scale_banks.resize(TENSORS);
            g.scale_rows.resize(TENSORS);
            g.lru.init(LAYERS, EXPERTS, g.n_slots);
        }
        for (int il = 0; il < LAYERS; ++il) {
            auto & l = cache->layers[il];
            l.ig = il % 2;
            auto & g = cache->groups[l.ig];
            g.layers.push_back(il);
            for (int ip = 0; ip < TENSORS; ++ip) {
                l.experts.push_back(tensor(GGML_TYPE_I8, SIZE[ip], 1, EXPERTS, &host));
                l.experts[ip]->data = file;
                file += ggml_nbytes(l.experts[ip]);
            }
            l.scales.resize(TENSORS);
            l.n_used = USED;
            ggml_set_no_alloc(ctx, false);
            l.slot_map = tensor(GGML_TYPE_I32, 1, EXPERTS, 1, &host);
            std::fill_n((int32_t *) l.slot_map->data, EXPERTS, g.lru.empty);
            g.lru.slot_map[il] = (int32_t *) l.slot_map->data;
            cache->layer_of[l.slot_map] = { il, false };
            if (moe_split_enabled()) {
                l.slot_map_b = tensor(GGML_TYPE_I32, 1, EXPERTS, 1, &host);
                cache->split_of[l.slot_map_b] = il;
            }
            ggml_set_no_alloc(ctx, true);
        }
    }

    // as llama_context::new_moe_cache: the cache goes, and the memory of its slots with it
    ~small_cache() {
        delete cache;
        ggml_free(ctx);
    }
};
