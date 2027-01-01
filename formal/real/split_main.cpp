// Runs the engine's own expert cache (struct impl of src/llama-moe-cache.cpp: copy, fetch, queue_ahead, fetch_queued and
// copy_b, its tables and its reads from a real file) in front of late_gpu.h, with random picks.
//   split_main model-file seed rounds writable(0|1) stops(0|1)
// Every layer runs as the graph of the engine does: router, slots of pass A, pass A, slots of pass B, pass B. With stops an
// answer now and then ends between the two passes, and the cache is thrown away and made again, as llama_context does it.
// Each line is: layer/picks/slots pass A used/slots pass B used, or "new" for a new cache.
#include "split_cache.h"

#include <iostream>
#include <random>

static void fail(const std::string & why) {
    std::cerr << "WRONG: " << why << "\n";
    std::cout.flush();
    _exit(1);                               // threads may still be reading
}

static std::string show(const std::vector<int32_t> & v) {
    std::string s;
    for (int32_t x : v) {
        s += (s.empty() ? "" : ",") + std::to_string(x);
    }
    return s;
}

// one layer of one pass: what the router picked and what the two passes found
struct work {
    int il;
    std::vector<int32_t> picks, guess, slots[2], times;
};

static void compute(const std::shared_ptr<work> & w, int pass, const ggml_tensor * map, const llama_moe_cache::impl::group & g) {
    for (size_t i = 0; i < w->picks.size(); ++i) {
        const int32_t e = w->picks[i], s = ((const int32_t *) map->data)[e];
        w->slots[pass].push_back(s);
        const std::string where = "pass " + std::to_string(pass) + " of layer " + std::to_string(w->il);
        if (s >= g.n_slots) {
            fail(where + " uses a slot that is not there");
        }
        for (int ip = 0; s >= 0 && ip < TENSORS; ++ip) {
            const uint8_t * p = (const uint8_t *) g.banks[ip]->data + s*SIZE[ip];
            for (size_t b = 0; b < SIZE[ip]; ++b) {
                if (p[b] != byte_of(w->il, ip, e, b)) {
                    fail(where + " does not find expert " + std::to_string(e) + " in slot " + std::to_string(s));
                }
            }
        }
        w->times[i] += s >= 0;      // below 0 it reads as zero
    }
}

static void finish(const std::shared_ptr<work> & w) {
    for (size_t i = 0; i < w->picks.size(); ++i) {
        if (w->times[i] != 1) {
            fail("expert " + std::to_string(w->picks[i]) + " of layer " + std::to_string(w->il) + " computed " + std::to_string(w->times[i]) + " times");
        }
    }
    std::cout << w->il << "/" << show(w->picks) << "/" << show(w->slots[0]) << "/" << show(w->slots[1]) << "\n";
}

int main(int, char ** argv) {
    std::mt19937 rng(atoi(argv[2]));
    auto upto = [&](int n) { return (int) (rng() % (n + 1)); };
    const bool writable = atoi(argv[4]) != 0, stops = atoi(argv[5]) != 0;
    llama_file file(argv[1], "rb");
    llama_mmap map(&file, 0, false);
    auto sc = std::make_unique<small_cache>((uint8_t *) map.addr(), writable);

    // one piece of GPU memory for the slots of pass A of all layers and one for pass B, as the engine's allocator does it
    ggml_backend_buffer gpu { writable };
    ggml_context * ctx = ggml_init({ 1u << 16, nullptr, false });
    ggml_tensor * dst[2];
    for (auto & d : dst) {
        d = ggml_new_tensor_3d(ctx, GGML_TYPE_I32, 1, EXPERTS, 1);
        d->buffer = &gpu;
    }
    auto some = [&] { gpu_run_until(gpu_done + (upto(2) == 0 ? upto((int) (gpu_queued - gpu_done)) : 0)); };
    for (int round = 0; round < atoi(argv[3]); ++round) {
        const int n_tokens = 1 + upto(MAX_TOKENS - 1), liked = upto(EXPERTS - 1);
        for (int il = 0; il < LAYERS; ++il) {
            auto & cache = *sc->cache;
            auto & l = cache.layers[il];
            auto & g = cache.groups[l.ig];
            auto w = std::make_shared<work>();
            w->il = il;
            auto pick = [&](std::vector<int32_t> & out) {
                for (int t = 0; t < n_tokens; ++t) {
                    const int base = upto(2) ? liked : upto(EXPERTS - 1);
                    for (int k = 0; k < USED; ++k) {
                        out.push_back((base + k*(1 + t)) % EXPERTS);
                    }
                }
            };
            pick(w->picks);
            w->times.assign(w->picks.size(), 0);
            const bool guesses = moe_early_budget() > 0 && il + 1 < LAYERS;
            if (guesses) {
                pick(w->guess);
            }
            // the picks, and behind them the guess for the next layer
            const int64_t n = (int64_t) w->picks.size();
            ggml_context * step = ggml_init({ 1u << 20, nullptr, false });
            ggml_tensor * both = ggml_new_tensor_1d(step, GGML_TYPE_I32, n + (int64_t) w->guess.size());
            both->buffer = &gpu;
            ggml_set_name(both, "moe_early");
            ggml_tensor * sel = guesses ? ggml_view_1d(step, both, n, 0) : both;
            sel->buffer = &gpu;
            gpu_add([=] {                                   // the router
                std::copy(w->picks.begin(), w->picks.end(), (int32_t *) both->data);
                std::copy(w->guess.begin(), w->guess.end(), (int32_t *) both->data + n);
            });
            ggml_cgraph * graph = ggml_new_graph(step);
            ggml_graph_add_node(graph, ggml_get_rows(step, dst[0], sel));     // only the lookup: the router ran in an earlier step
            some();
            if (!cache.copy(&sc->backend, l.slot_map, dst[0], graph)) {
                fail("the cache did not answer");
            }
            gpu_add([=, &g] { compute(w, 0, dst[0], g); });
            some();
            if (stops && upto(30) == 0) {
                ggml_backend_synchronize(&sc->backend);
                sc.reset();
                sc = std::make_unique<small_cache>((uint8_t *) map.addr(), writable);
                std::cout << "new\n";
                ggml_free(step);
                break;
            }
            if (l.slot_map_b != nullptr) {
                cache.copy(&sc->backend, l.slot_map_b, dst[1], graph);
                gpu_add([=, &g] { compute(w, 1, dst[1], g); });
                some();
            }
            gpu_add([=] {
                finish(w);
                ggml_free(step);
            });
        }
    }
    gpu_run_until(gpu_queued);
    std::cout.flush();
    _exit(0);                               // threads may still read ahead
}
