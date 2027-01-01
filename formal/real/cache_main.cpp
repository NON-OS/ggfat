// Runs the engine's own moe_cache_lru on the cases of tests/test_formal_cache.py. One case per line:
//   layers experts slots zero cpu pass;pass;...    a pass is layer/picks per token/picks
// `cpu` of the missing experts of each pass are left to the processor, which has `zero` places for them.
// For each pass: hits/fills/on the processor/what each slot holds/the slot of each expert, or "full" when it does not fit.
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <iostream>
#include <sstream>
#include <string>
#include <vector>

#define GGML_ASSERT(x) do { if (!(x)) { fprintf(stderr, "assert %s\n", #x); abort(); } } while (0)
#define GGML_ABORT(...) do { fprintf(stderr, __VA_ARGS__); abort(); } while (0)

#include "moe_cache_lru.inc"

static std::vector<std::string> split(const std::string & s, char by) {
    std::vector<std::string> out;
    std::stringstream in(s);
    for (std::string part; std::getline(in, part, by); ) {
        out.push_back(part);
    }
    return out;
}

static std::string show(const std::vector<int32_t> & v) {
    std::string s;
    for (int32_t x : v) {
        s += (s.empty() ? "" : ",") + std::to_string(x);
    }
    return s;
}

static std::string show(const std::vector<moe_cache_lru::fill> & v) {
    std::string s;
    for (const auto & f : v) {
        s += (s.empty() ? "" : ",") + std::to_string(f.expert) + ":" + std::to_string(f.slot);
    }
    return s.empty() ? "-" : s;
}

// the search for a slot to give away walks these lists: a slot missing from them could never be given away again
static void check_lists(const moe_cache_lru & lru) {
    std::vector<int> seen(lru.n_slots, 0);
    for (int c = 0; c < moe_cache_lru::n_class; ++c) {
        int32_t before = -1;
        for (int32_t s = lru.head[c]; s >= 0; before = s, s = lru.next[s]) {
            GGML_ASSERT(s < lru.n_slots && lru.prev[s] == before && lru.list_of[s] == c && seen[s]++ == 0);
        }
        GGML_ASSERT(lru.tail[c] == before);
    }
    GGML_ASSERT(std::count(seen.begin(), seen.end(), 1) == lru.n_slots);
}

int main() {
    for (std::string line; std::getline(std::cin, line); ) {
        std::stringstream in(line);
        int32_t layers, experts, slots, zero;
        size_t n_cpu;
        std::string passes;
        in >> layers >> experts >> slots >> zero >> n_cpu >> passes;
        moe_cache_lru lru;
        lru.init(layers, experts, slots);
        std::vector<std::vector<int32_t>> maps(layers, std::vector<int32_t>(experts, lru.empty));
        for (int32_t il = 0; il < layers; ++il) {
            lru.slot_map[il] = maps[il].data();
        }
        std::string out;
        for (const auto & pass : split(passes, ';')) {
            const auto part = split(pass, '/');
            const int32_t il = std::stoi(part.at(0)), n_used = std::stoi(part.at(1));
            std::vector<int32_t> ids;
            for (const auto & e : split(part.at(2), ',')) {
                ids.push_back(std::stoi(e));
            }
            std::vector<moe_cache_lru::fill> fills, cpu;
            size_t hits = 0;
            out += out.empty() ? "" : ";";
            if (!lru.plan(il, ids.data(), ids.size(), ids.size()/n_used, n_used, zero, [&](size_t) { return n_cpu; }, fills, cpu, hits)) {
                out += "full";
                continue;
            }
            check_lists(lru);
            std::vector<int32_t> where;
            for (const auto & m : maps) {
                for (int32_t s : m) {
                    where.push_back(s < slots ? s : -1);
                }
            }
            out += std::to_string(hits) + "/" + show(fills) + "/" + show(cpu) + "/" + show(lru.key_of) + "/" + show(where);
        }
        std::cout << out << "\n";
    }
}
