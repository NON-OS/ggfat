// Appended to the cache code by replay.sh. Trace format: write_trace_header() and write_trace() in llama-moe-cache.cpp.
static uint32_t u32(FILE * f) { uint32_t v; GGML_ASSERT(fread(&v, 4, 1, f) == 1); return v; }
static uint64_t u64(FILE * f) { uint64_t v; GGML_ASSERT(fread(&v, 8, 1, f) == 1); return v; }

struct pool {
    moe_cache_lru lru;
    std::vector<std::vector<int32_t>> maps;
};

int main(int argc, char ** argv) {
    FILE * f = fopen(argv[1], "rb");
    char magic[4];
    GGML_ASSERT(f && fread(magic, 1, 4, f) == 4 && memcmp(magic, "MCT1", 4) == 0);
    const uint32_t n_layer = u32(f);
    u32(f);
    std::vector<pool> pools(u32(f));
    std::map<int32_t, std::pair<pool *, int32_t>> where;   // layer of the model -> its pool
    const double share = argc > 2 ? atof(argv[2]) : 0;
    for (auto & p : pools) {
        u32(f);
        const uint32_t n_expert = u32(f);
        std::vector<int32_t> layers(u32(f));
        for (int32_t & il : layers) {
            il = (int32_t) u32(f);
            where[il] = { &p, (int32_t) n_expert };
        }
        for (int i = 0; i < 5; ++i) {
            u64(f);                                         // budget split, not needed here
        }
        for (uint32_t n = u32(f); n > 0; --n) {
            u64(f);
        }
        const int32_t slots = (int32_t) (share*layers.size()*n_expert);
        p.lru.init(n_layer, n_expert, slots);
        p.maps.assign(n_layer, std::vector<int32_t>(n_expert, slots));
        for (uint32_t il = 0; il < n_layer; ++il) {
            p.lru.slot_map[il] = p.maps[il].data();
        }
    }
    std::vector<int32_t> ids;
    std::vector<moe_cache_lru::fill> fills, cpu;
    std::vector<std::pair<size_t, size_t>> steps;          // hits, wanted
    size_t tokens = 0;
    int32_t rec[3];
    while (fread(rec, 4, 3, f) == 3) {
        ids.resize(rec[2]);
        if (fread(ids.data(), 4, ids.size(), f) != ids.size()) {
            break;                                          // recording stopped mid-write
        }
        auto & p = *where.at(rec[0]).first;
        size_t hit = 0;
        GGML_ASSERT(p.lru.plan(rec[0], ids.data(), ids.size(), rec[2]/rec[1], rec[1], 0,
                               [](size_t) { return (size_t) 0; }, fills, cpu, hit));
        steps.push_back({ hit, hit + fills.size() });
        tokens += rec[0] == where.begin()->first ? rec[2]/rec[1] : 0;
    }
    size_t hit = 0, want = 0;
    for (size_t i = steps.size()/5; i < steps.size(); ++i) { // the first fifth fills the cache
        hit  += steps[i].first;
        want += steps[i].second;
    }
    printf("%.1f%% hits, %.2f experts read per token and layer (%zu tokens, %.1f per pass)\n", 100.0*hit/want,
        (want - hit)/(0.8*tokens*where.size()), tokens, (double) tokens*where.size()/steps.size());
}
