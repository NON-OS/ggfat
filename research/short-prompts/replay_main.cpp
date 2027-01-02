// Appended to the cache code by replay.sh. The records are those of picks.cpp.
static const size_t PASS = 5, WRITTEN = 200, FIRST = 20, BEFORE = 700, TALK = 200;

struct cache {
    moe_cache_lru lru;
    std::vector<std::vector<int32_t>> maps;
    cache(int layers, int experts, int slots) : maps(layers, std::vector<int32_t>(experts, slots)) { lru.init(layers, experts, slots); point(); }
    cache(const cache & o) : lru(o.lru), maps(o.maps) { point(); }
    void point() { for (size_t il = 0; il < maps.size(); ++il) { lru.slot_map[il] = maps[il].data(); } }
};

using text_t = std::vector<std::vector<std::vector<int32_t>>>;     // position, layer, experts

// reads through the cache, `pass` tokens at a time. The experts that had to be read, for each layer
static double through(cache & c, const text_t & t, size_t from, size_t n, size_t pass) {
    std::vector<moe_cache_lru::fill> fills, cpu;
    size_t missed = 0;
    for (size_t i = from; i < from + n; i += pass) {
        const size_t m = std::min(pass, from + n - i);
        for (size_t il = 0; il < c.maps.size(); ++il) {
            std::vector<int32_t> ids;
            for (size_t k = i; k < i + m; ++k) { ids.insert(ids.end(), t[k][il].begin(), t[k][il].end()); }
            size_t hit = 0;
            GGML_ASSERT(c.lru.plan(il, ids.data(), ids.size(), m, t[i][il].size(), 0, [](size_t) { return (size_t) 0; }, fills, cpu, hit));
            missed += fills.size();
        }
    }
    return (double) missed/c.maps.size();
}

// reads in one pass beside the cache, which stays as it is
static double beside(const cache & c, const text_t & t, size_t from, size_t n) {
    size_t missed = 0;
    for (size_t il = 0; il < c.maps.size(); ++il) {
        std::vector<bool> used(c.lru.n_expert);
        for (size_t k = from; k < from + n; ++k) { for (int32_t e : t[k][il]) { used[e] = true; } }
        for (int32_t e = 0; e < c.lru.n_expert; ++e) { missed += used[e] && c.maps[il][e] >= c.lru.n_slots; }
    }
    return (double) missed/c.maps.size();
}

int main(int argc, char ** argv) {
    GGML_ASSERT(argc == 4);
    FILE * f = fopen(argv[1], "rb");
    GGML_ASSERT(f);
    const int experts = atoi(argv[2]);
    std::vector<text_t> texts;
    size_t layers = 0;
    for (int32_t head[4]; fread(head, sizeof(head), 1, f) == 1; ) {
        texts.resize(std::max<size_t>(texts.size(), head[0] + 1));
        text_t & t = texts[head[0]];
        t.resize(std::max<size_t>(t.size(), head[1] + 1));
        t[head[1]].resize(std::max<size_t>(t[head[1]].size(), head[2] + 1));
        layers = std::max<size_t>(layers, head[2] + 1);
        auto & ids = t[head[1]][head[2]];
        ids.resize(head[3]);
        GGML_ASSERT(fread(ids.data(), sizeof(int32_t), ids.size(), f) == ids.size());
    }
    printf("%zu texts, %zu layers. Experts read from the SSD, for each layer: the prompt + the first %zu tokens of the answer + the %zu after them\n", texts.size(), layers, FIRST, WRITTEN - FIRST);
    for (bool talk : { false, true }) {
        for (size_t n : { 44, 64, 128, 264 }) {
            double sum[2][3] = {};
            int cases = 0;
            for (size_t k = 0; k < texts.size(); ++k) {
                if (texts[k].size() < TALK + 264 + WRITTEN) { continue; }
                cache c(layers, experts, (int) (atof(argv[3])*layers*experts));
                for (size_t other : { 5, 7 }) { const text_t & t = texts[(k + other)%texts.size()]; through(c, t, 0, std::min(t.size(), BEFORE), PASS); }
                const size_t from = talk ? TALK : 0;
                through(c, texts[k], 0, from, PASS);
                for (int kept : { 0, 1 }) {
                    cache now(c);
                    sum[kept][0] += kept ? through(now, texts[k], from, n, n) : beside(now, texts[k], from, n);
                    sum[kept][1] += through(now, texts[k], from + n, FIRST, PASS);
                    sum[kept][2] += through(now, texts[k], from + n + FIRST, WRITTEN - FIRST, PASS);
                }
                cases++;
            }
            GGML_ASSERT(cases > 0);
            printf("%-20s %3zu tokens:", talk ? "the same talk" : "another subject", n);
            for (auto & s : sum) { printf("  %s %5.1f + %4.1f + %5.1f = %5.1f", &s == sum ? "forgotten" : "kept", s[0]/cases, s[1]/cases, s[2]/cases, (s[0] + s[1] + s[2])/cases); }
            printf("\n");
        }
    }
}
