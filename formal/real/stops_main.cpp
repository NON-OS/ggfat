// Stops the engine's own expert cache at random places while it reads prompts and writes answers, and changes its size in between.
//   stops_main model-file seed calls writable(0|1) chance-of-a-stop(one in n, 0 for none)
// Word for word from the engine: the class llama_moe_cache with its reads, and from src/llama-context.cpp sched_copy_experts,
// set_reading, new_moe_cache, and in decode the switch before a pass and the new cache after a stop. Made up are the model, the
// graph, the scheduler's memory and the GPU (late_gpu.h). The disk answers late, so that reads are still under way.
// A stop comes where the engine looks for one: before each piece of the graph, when the GPU has finished what was queued.
// Every byte the GPU uses is looked at. For each call it prints tokens:result:bytes of memory in use.
#include <iostream>
#include <random>
#include <unistd.h>

#include "stops_cache.h"

#if defined(__linux__)
#include <sys/syscall.h>
extern "C" ssize_t pread(int fd, void * to, size_t n, off_t off) {
    static thread_local std::minstd_rand rng((unsigned) syscall(SYS_gettid));
    usleep(rng() % 4 ? rng() % 60 : rng() % 1500);
    return syscall(SYS_pread64, fd, to, n, off);
}
#endif
#ifndef __has_feature
#define __has_feature(name) 0                       // GCC says it with the macro, Clang with the feature
#endif
#if defined(__SANITIZE_ADDRESS__) || __has_feature(address_sanitizer)
extern "C" size_t __sanitizer_get_current_allocated_bytes();
static size_t in_use() { return __sanitizer_get_current_allocated_bytes(); }
#else
static size_t in_use() { return 0; }
#endif

static std::mt19937 rng;
static int upto(int n) { return (int) (rng() % (n + 1)); }
static void fail(const std::string & why) {
    std::cerr << "WRONG: " << why << "\n";
    _exit(1);
}
static void check(const uint8_t * p, int il, int ip, int e, const char * where) {
    for (size_t b = 0; b < SIZE[ip]; ++b) {
        if (p[b] != byte_of(il, ip, e, b)) {
            fail(std::string(where) + " of layer " + std::to_string(il) + " does not find expert " + std::to_string(e));
        }
    }
}

// the memory a graph works in
struct scheduler {
    ggml_backend_buffer gpu { the_model.writable, std::vector<uint8_t>(EXPERTS*SIZE[0] + 2*EXPERTS*sizeof(int32_t)) };
    ggml_context_ptr ctx { ggml_init({ 1u << 14, nullptr, true }) };
    ggml_tensor * map[2], * weight[TENSORS];
    scheduler() {
        size_t at = 0;
        map[0] = own(ctx.get(), &gpu, GGML_TYPE_I32, 1, EXPERTS, at);
        map[1] = own(ctx.get(), &gpu, GGML_TYPE_I32, 1, EXPERTS, at);
        for (int ip = 0; ip < TENSORS; ++ip) {
            size_t same = at;                       // one weight is used after the other, in the same place
            weight[ip] = own(ctx.get(), &gpu, GGML_TYPE_I8, SIZE[ip], EXPERTS, same);
        }
    }
};
struct graph { void reset() {} };

struct llama_context {
    struct { bool no_alloc() const { return false; } operator const llama_model &() const { return *(const llama_model *) this; } llm_arch arch = LLM_ARCH_QWEN3MOE; } model;
    struct { uint32_t n_ubatch; size_t moe_cache_size; float moe_cache_cpu_share = 0; bool causal_attn = true, embeddings = false; } cparams;
    ggml_backend backend;
    std::vector<ggml_backend_t> backend_ptrs { &backend };
    std::vector<ggml_backend_buffer_type_t> backend_buft;
    std::unique_ptr<llama_moe_cache> moe_cache;
    std::unique_ptr<scheduler> sched;
    std::unique_ptr<graph> gf_res_reserve { new graph };
    std::vector<std::unique_ptr<graph>> gf_res_prev;
    graph * gf_res_prev_active = nullptr;
    bool sched_need_reserve = true;
    int one_in = 0;
#include "reading_state.inc"
#include "reading_picks.inc"

    void synchronize() { ggml_backend_synchronize(&backend); }
    void drop_graphs() {}      // no graph is kept here
    void set_reading(bool on);
    void new_moe_cache(bool on);
    void sched_reserve() {
        if (sched_need_reserve) {
            sched_need_reserve = false;
            sched.reset(new scheduler);
        }
    }
    void start() {
#include "reading_start.inc"
    }
    static bool sched_copy_experts(ggml_backend_t backend, const ggml_tensor * src, ggml_tensor * dst, ggml_cgraph * graph, void * user_data);

    void some() { gpu_run_until(gpu_done + (upto(2) == 0 ? upto((int) (gpu_queued - gpu_done)) : 0)); }
    bool stopped() {
        some();
        if (one_in == 0 || upto(one_in - 1) != 0) {
            return false;
        }
        synchronize();
        return true;
    }

    // one layer for n tokens. False when it was stopped
    bool layer(int il, int n) {
        std::shared_ptr<ggml_context> step(ggml_init({ 1u << 18, nullptr, false }), ggml_free);
        const int guesses = moe_cache->early_top(il + 1, n);
        std::vector<int32_t> picks;
        for (int liked = upto(EXPERTS - 1), i = 0; i < n*(USED + guesses); ++i) {
            picks.push_back(((i % USED == 0 && upto(3) == 0 ? liked = upto(EXPERTS - 1) : liked) + i % USED) % EXPERTS);
        }
        ggml_tensor * both = ggml_new_tensor_1d(step.get(), GGML_TYPE_I32, picks.size());
        both->buffer = &sched->gpu;
        ggml_set_name(both, "moe_early");
        gpu_add([=] { memcpy(both->data, picks.data(), ggml_nbytes(both)); });       // the router
        ggml_cgraph * gf = ggml_new_graph(step.get());
        return n > llama_moe_cache::impl::max_batch ? big(il, n, step, both, picks, gf) : small(il, n, step, both, picks, gf);
    }

    // a small pass: slots of pass A, pass A, slots of pass B, pass B
    bool small(int il, int n, std::shared_ptr<ggml_context> step, ggml_tensor * both, const std::vector<int32_t> & picks, ggml_cgraph * gf) {
        ggml_tensor * sel = both->ne[0] > n*USED ? ggml_view_1d(step.get(), both, n*USED, 0) : both;
        sel->buffer = &sched->gpu;
        ggml_tensor * lookup = ggml_get_rows(step.get(), sched->map[0], sel);
        ggml_graph_add_node(gf, lookup);
        auto times = std::make_shared<std::vector<int>>(n*USED, 0);
        const auto & l = moe_cache->pimpl->layers[il];
        const auto * g = &moe_cache->pimpl->groups[l.ig];
        ggml_tensor * const from[2] = { l.slot_map, moe_cache->pimpl->get_slot_map_b(il, n) };
        for (int pass = 0; pass < 2 && from[pass] != nullptr; ++pass) {
            if (stopped()) {
                return false;
            }
            if (!sched_copy_experts(&backend, from[pass], sched->map[pass], gf, this)) {
                fail("the cache did not answer");
            }
            gpu_add([=, map = sched->map[pass]] {
                for (int i = 0; i < n*USED; ++i) {
                    const int32_t s = ((const int32_t *) map->data)[picks[i]];
                    for (int ip = 0; s >= 0 && ip < TENSORS; ++ip) {
                        check((const uint8_t *) g->banks[ip]->data + s*SIZE[ip], il, ip, picks[i], pass ? "pass B" : "pass A");
                    }
                    (*times)[i] += s >= 0;
                }
            });
        }
        gpu_add([=] {
            (void) step;                            // the picks are in its memory
            if (std::any_of(times->begin(), times->end(), [](int t) { return t != 1; })) {
                fail("an expert of layer " + std::to_string(il) + " is not computed once");
            }
        });
        return true;
    }

    // a big chunk of a prompt: the experts of one weight after the other, in the order the graph asks for them
    bool big(int il, int n, std::shared_ptr<ggml_context> step, ggml_tensor * both, const std::vector<int32_t> & picks, ggml_cgraph *) {
        int order[TENSORS];
        std::iota(order, order + TENSORS, 0);
        std::shuffle(order, order + TENSORS, rng);
        ggml_tensor * ids = ggml_view_2d(step.get(), both, USED, n, USED*sizeof(int32_t), 0);
        ids->buffer = &sched->gpu;
        for (int ip : order) {
            if (stopped()) {
                return false;
            }
            ggml_tensor * dst = sched->weight[ip], * node = ggml_new_tensor_1d(step.get(), GGML_TYPE_F32, 1);
            node->op = GGML_OP_MUL_MAT_ID;
            node->src[0] = dst;
            node->src[2] = ids;
            ggml_cgraph * gf = ggml_new_graph_custom(step.get(), 8, false);
            ggml_graph_add_node(gf, node);
            if (!sched_copy_experts(&backend, the_model.experts[il][ip], dst, gf, this)) {
                fail("the experts of a big chunk were not copied");
            }
            gpu_add([=, used = std::vector<bool>(copy_experts.used)] {
                (void) step;
                for (int i = 0; i < n*USED; ++i) {
                    if (!used[picks[i]]) {
                        fail("an expert the router picked is not copied");
                    }
                }
                for (int e = 0; e < EXPERTS; ++e) {
                    if (used[e]) {
                        check((const uint8_t *) dst->data + e*SIZE[ip], il, ip, e, "a big chunk");
                    }
                }
            });
        }
        return true;
    }

    int decode(uint32_t n_tokens_all) {
#include "reading_switch.inc"
        sched_reserve();
        for (uint32_t done = 0; done < n_tokens_all; ) {
            const uint32_t n = std::min(n_tokens_all - done, cparams.n_ubatch);
            ggml_status status = GGML_STATUS_SUCCESS;
            copy_experts.reset();
            for (int il = 0; il < LAYERS && status == GGML_STATUS_SUCCESS; ++il) {
                status = layer(il, n) ? GGML_STATUS_SUCCESS : GGML_STATUS_ABORTED;
            }
#include "reading_stopped.inc"
            if (status != GGML_STATUS_SUCCESS) {
                return 2;
            }
            done += n;
        }
        return 0;
    }
};
#include "reading_change.inc"

int main(int, char ** argv) {
    rng.seed(atoi(argv[2]));
    the_model.writable = atoi(argv[4]) != 0;
    llama_file file(argv[1], "rb");
    llama_mmap map(&file, 0, false);
    the_model.open((uint8_t *) map.addr());
    setenv("LLAMA_MOE_READ", "32,1", 1);
    llama_context ctx;
    ctx.one_in = atoi(argv[5]);
    ctx.cparams.n_ubatch = 512;
    ctx.cparams.moe_cache_size = 24;
    ctx.start();
    ctx.reading.cache = 13;                         // here the cache counts slots, and the setting is in MiB
    for (int i = 0; i < atoi(argv[3]); ++i) {
        static const int sizes[] = { 1, 1, 2, 4, 4, 32, 50, 64, 65, 300, 512, 1100 };
        const int n = sizes[upto(11)], result = ctx.decode(n);
        std::cout << n << ":" << result << ":" << in_use() << "\n";
    }
    ctx.synchronize();
    ctx.moe_cache.reset();
    std::cout.flush();
    _exit(0);                                       // the threads that read live as long as the program
}
