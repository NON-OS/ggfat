// Runs the engine's own code that lends the memory of the expert cache to a long prompt, on the cases of
// tests/test_formal_budget.py. Word for word from src/llama-context.cpp: what it makes of LLAMA_MOE_READ, set_reading,
// new_moe_cache, and in decode the switch before a pass and the new cache after a stop. The cache and the scheduler only
// count the bytes they hold.
//
// One case per line: LLAMA_MOE_READ or -, -ub, bytes of the cache, working memory of the usual and of the big chunks, calls.
// A call is its number of tokens, with ! when it is stopped, ? when there is no memory for a new cache and % when there is none
// for the bigger working memory. After each call it prints on:cache:work:caches made so far, at the end the peak.
#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <iostream>
#include <memory>
#include <sstream>
#include <vector>

#define LLAMA_LOG_INFO(...)
#define LLAMA_LOG_WARN(...)
enum ggml_status { GGML_STATUS_SUCCESS, GGML_STATUS_ABORTED };
static int64_t ggml_time_us() { return 0; }

static size_t held = 0, peak = 0, made = 0, most_work = SIZE_MAX;
static bool cache_fits = true;
static void take(size_t n) { peak = std::max(peak, held += n); }

struct llama_moe_cache {
    size_t size;
    template <typename M, typename V> llama_moe_cache(const M &, bool, const V &, const V &, size_t size, float) : size(size) {
        if (!cache_fits) {
            throw std::bad_alloc();
        }
        take(size);
        made++;
    }
    ~llama_moe_cache() { held -= size; }
};
struct scheduler {
    size_t size = 0;
    ~scheduler() { held -= size; }
    // like the real one it keeps its memory and only grows
    void reserve(size_t n) {
        if (n > most_work) {
            throw std::runtime_error("failed to allocate compute pp buffers");
        }
        if (n > size) {
            take(n - size);
            size = n;
        }
    }
};
struct graph { void reset() {} };

struct llama_context {
    struct { bool no_alloc() const { return false; } } model;
    struct { uint32_t n_ubatch; size_t moe_cache_size; float moe_cache_cpu_share = 0; bool causal_attn = true, embeddings = false; } cparams;
    std::vector<int> backend_ptrs, backend_buft;
    std::unique_ptr<llama_moe_cache> moe_cache;
    std::unique_ptr<scheduler> sched;
    std::unique_ptr<graph> gf_res_reserve { new graph };
    std::vector<std::unique_ptr<graph>> gf_res_prev;
    graph * gf_res_prev_active = nullptr;
    bool sched_need_reserve = true;
    uint32_t big;
    size_t work_usual, work_big;
#include "reading_state.inc"

    void synchronize() {}
    void drop_graphs() {}      // no graph is kept here
    void set_reading(bool on);
    void new_moe_cache(bool on);
    void sched_reserve() {
        if (sched_need_reserve) {
            sched_need_reserve = false;
            if (!sched) {
                sched.reset(new scheduler);
            }
            sched->reserve(cparams.n_ubatch == big ? work_big : work_usual);
        }
    }
    void start() {
#include "reading_start.inc"
    }
    void decode(uint32_t n_tokens_all, ggml_status status) {
#include "reading_switch.inc"
        sched_reserve();
#include "reading_stopped.inc"
    }
};
#include "reading_change.inc"

int main() {
    for (std::string line; std::getline(std::cin, line); ) {
        std::stringstream in(line);
        std::string setting, calls, call;
        llama_context ctx;
        in >> setting >> ctx.big >> ctx.cparams.moe_cache_size >> ctx.work_usual >> ctx.work_big >> calls;
        ctx.cparams.n_ubatch = ctx.big;
        setting == "-" ? unsetenv("LLAMA_MOE_READ") : setenv("LLAMA_MOE_READ", setting.c_str(), 1);
        held = peak = made = 0;
        ctx.start();
        std::stringstream all(calls);
        while (std::getline(all, call, ',')) {
            cache_fits = call.back() != '?';
            most_work = call.back() == '%' ? ctx.work_usual : SIZE_MAX;
            try {
                ctx.decode(std::stoul(call), call.back() == '!' ? GGML_STATUS_ABORTED : GGML_STATUS_SUCCESS);
            } catch (const std::exception &) {      // the server catches it too, ends the answer and goes on with this context
                std::cout << "ended,";
                continue;
            }
            if (!ctx.moe_cache || !ctx.sched) {
                std::cout << "NOTHING TO COMPUTE WITH,";
                continue;
            }
            std::cout << ctx.reading.on << ":" << ctx.moe_cache->size << ":" << ctx.sched->size << ":" << made << ",";
            if (held != ctx.moe_cache->size + ctx.sched->size) {
                std::cout << "LOST COUNT,";
            }
        }
        std::cout << peak << "\n";
    }
}
