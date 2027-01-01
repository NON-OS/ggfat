// Runs the engine's own sizing of the expert cache on the cases of tests/test_formal_budget.py: the part of the
// constructor that gives each group of layers its slots, word for word (give_slots, put together by the test).
//
// One case per line: budget, share of the device, all shares, alignment, experts per token, share of the processor, groups.
// A group is layers/experts/host bytes/single scales/bytes of an expert of each tensor/rows of each scale.
#include <iostream>
#include <sstream>

#include "late_gpu.h"
#include "moe_cache_impl.inc"

static size_t alignment_now;
extern "C" size_t ggml_backend_buft_get_alignment(ggml_backend_buffer_type_t) { return alignment_now; }

static std::vector<size_t> numbers(const std::string & s) {
    std::vector<size_t> out;
    std::stringstream in(s);
    for (std::string n; s != "-" && std::getline(in, n, ','); ) {
        out.push_back(std::stoull(n));
    }
    return out;
}

int main() {
    for (std::string line; std::getline(std::cin, line); ) {
        std::stringstream in(line);
        size_t size;
        double split, splits;
        std::string all, one;
        llama_moe_cache::impl c;
        in >> size >> split >> splits >> alignment_now >> c.n_expert_used >> c.cpu_share >> all;
        c.devices.resize(1);
        c.devices[0].split = split;
        ggml_context_ptr ctx(ggml_init({ 1u << 20, nullptr, true }));
        std::stringstream groups(all);
        while (std::getline(groups, one, ';')) {
            std::vector<std::string> f;
            std::stringstream fields(one);
            for (std::string x; std::getline(fields, x, '/'); ) {
                f.push_back(x);
            }
            auto & g = c.groups.emplace_back();
            g.id = 0;
            g.layers.resize(std::stoull(f[0]));
            g.host_bytes = std::stoull(f[2]);
            g.n_scalar   = std::stoull(f[3]);
            c.devices[0].host_bytes += g.host_bytes;
            for (size_t bytes : numbers(f[4])) {
                g.ref.push_back(ggml_new_tensor_3d(ctx.get(), GGML_TYPE_I8, bytes, 1, std::stoull(f[1])));
                g.scale_rows.push_back({});
            }
            const auto rows = numbers(f[5]);
            for (size_t i = 0; i < rows.size(); ++i) {
                g.scale_rows[i/LLAMA_MOE_CACHE_SCALE_COUNT][i%LLAMA_MOE_CACHE_SCALE_COUNT] = (int64_t) rows[i];
            }
        }
        c.give_slots(size, splits);
        for (size_t i = 0; i < c.groups.size(); ++i) {
            std::cout << (i > 0 ? "," : "") << c.groups[i].n_slots;
        }
        std::cout << "\n";
    }
    std::cout.flush();
    _exit(0);
}
