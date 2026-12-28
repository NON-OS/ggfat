// What a skipped expert costs the GPU, at the 180B's shapes: 48 layers, 10 experts per token, 2560 x 640 weights at IQ2_XS.
//
// Split-phase computes a layer's experts in two passes, and each pass skips the experts of the other one. This runs both
// passes with made-up weights and prints milliseconds per pass and a checksum of the result, so that two builds or two
// settings of LLAMA_MOE_ZERO_ONCE can be compared. No model is needed.
//
//     skip_bench [tokens per pass, default 5] [share found in the cache, default 0.9]
#include "ggml.h"
#include "ggml-alloc.h"
#include "ggml-backend.h"

#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <random>
#include <vector>

static constexpr int LAYERS = 48, USED = 10, EMBD = 2560, FF = 640, SLOTS = 64, ROUNDS = 40;

int main(int argc, char ** argv) {
    const int   tokens = argc > 1 ? atoi(argv[1]) : 5;
    const float found  = argc > 2 ? (float) atof(argv[2]) : 0.9f;
    ggml_backend_t gpu = ggml_backend_init_by_type(GGML_BACKEND_DEVICE_TYPE_GPU, nullptr);
    if (gpu == nullptr) {
        fprintf(stderr, "no GPU\n");
        return 2;
    }

    ggml_init_params params = { 4096*ggml_tensor_overhead(), nullptr, true };
    ggml_context * weights = ggml_init(params);
    ggml_tensor * up   = ggml_new_tensor_3d(weights, GGML_TYPE_IQ2_XS, EMBD, FF, SLOTS);
    ggml_tensor * gate = ggml_new_tensor_3d(weights, GGML_TYPE_IQ2_XS, EMBD, FF, SLOTS);
    ggml_tensor * down = ggml_new_tensor_3d(weights, GGML_TYPE_IQ2_XS, 768, EMBD, SLOTS);   // 640 is not whole blocks of 256
    ggml_tensor * x    = ggml_new_tensor_3d(weights, GGML_TYPE_F32, EMBD, 1, tokens);
    ggml_tensor * h    = ggml_new_tensor_3d(weights, GGML_TYPE_F32, 768, USED, tokens);
    ggml_tensor * all  = ggml_new_tensor_2d(weights, GGML_TYPE_I32, USED, tokens);
    ggml_tensor * hits = ggml_new_tensor_2d(weights, GGML_TYPE_I32, USED, tokens);
    ggml_tensor * miss = ggml_new_tensor_2d(weights, GGML_TYPE_I32, USED, tokens);
    ggml_backend_buffer_t buffer = ggml_backend_alloc_ctx_tensors(weights, gpu);

    std::mt19937 random(7);
    for (ggml_tensor * w : { up, gate, down }) {
        std::vector<uint8_t> bytes(ggml_nbytes(w));
        for (uint8_t & b : bytes) { b = (uint8_t) random(); }
        const size_t block = ggml_type_size(w->type);
        for (size_t i = 0; i < bytes.size(); i += block) {      // a block starts with its scale, a half float: 2^-10
            bytes[i] = 0x00; bytes[i + 1] = 0x14;
        }
        ggml_backend_tensor_set(w, bytes.data(), 0, bytes.size());
    }
    for (ggml_tensor * v : { x, h }) {
        std::vector<float> values(ggml_nelements(v));
        for (float & f : values) { f = (float) (random() % 2000)/1000.0f - 1.0f; }
        ggml_backend_tensor_set(v, values.data(), 0, ggml_nbytes(v));
    }
    std::vector<int32_t> a(USED*tokens), b(USED*tokens), c(USED*tokens);
    for (int i = 0; i < USED*tokens; ++i) {
        a[i] = (int32_t) (random() % SLOTS);
        const bool cached = (random() % 1000) < found*1000;
        b[i] = cached ? a[i] : -1;
        c[i] = cached ? -1 : a[i];
    }
    ggml_backend_tensor_set(all,  a.data(), 0, ggml_nbytes(all));
    ggml_backend_tensor_set(hits, b.data(), 0, ggml_nbytes(hits));
    ggml_backend_tensor_set(miss, c.data(), 0, ggml_nbytes(miss));

    auto run = [&](const char * name, std::vector<ggml_tensor *> passes) {
        ggml_init_params p = { 4096*ggml_tensor_overhead() + ggml_graph_overhead_custom(4096, false), nullptr, true };
        ggml_context * ctx = ggml_init(p);
        ggml_cgraph * graph = ggml_new_graph_custom(ctx, 4096, false);
        std::vector<ggml_tensor *> last;
        for (int layer = 0; layer < LAYERS; ++layer) {
            last.clear();
            for (ggml_tensor * ids : passes) {
                for (ggml_tensor * out : { ggml_mul_mat_id(ctx, up, x, ids), ggml_mul_mat_id(ctx, gate, x, ids), ggml_mul_mat_id(ctx, down, h, ids) }) {
                    ggml_build_forward_expand(graph, out);
                    last.push_back(out);
                }
            }
        }
        ggml_backend_buffer_t results = ggml_backend_alloc_ctx_tensors(ctx, gpu);
        std::vector<double> ms;
        for (int i = 0; i < ROUNDS; ++i) {
            const int64_t t = ggml_time_us();
            if (ggml_backend_graph_compute(gpu, graph) != GGML_STATUS_SUCCESS) { fprintf(stderr, "%s failed\n", name); exit(1); }
            ms.push_back((double) (ggml_time_us() - t)/1000.0);
        }
        uint64_t sum = 1469598103934665603ull;
        size_t zeros = 0, count = 0;
        for (ggml_tensor * t : last) {
            std::vector<float> values(ggml_nelements(t));
            ggml_backend_tensor_get(t, values.data(), 0, ggml_nbytes(t));
            for (float v : values) {
                uint32_t bits;
                memcpy(&bits, &v, 4);
                sum = (sum ^ bits)*1099511628211ull;
                zeros += v == 0.0f;
                count++;
            }
        }
        std::sort(ms.begin(), ms.end());
        printf("%-34s %7.2f ms   (fastest %.2f)   checksum %016llx, %.0f%% zeros\n", name, ms[ms.size()/2], ms[0], (unsigned long long) sum, 100.0*zeros/count);
        ggml_backend_buffer_free(results);
        ggml_free(ctx);
        return ms[ms.size()/2];
    };
    ggml_time_init();
    printf("%s, %d tokens per pass, %.0f%% of the experts in the cache\n", ggml_backend_name(gpu), tokens, found*100);
    const double once = run("every expert, one pass", { all });
    const double two  = run("cached first, then the missing", { hits, miss });
    printf("the second pass costs %.2f ms, %.2f per token\n", two - once, (two - once)/tokens);
    ggml_backend_buffer_free(buffer);
    ggml_free(weights);
    ggml_backend_free(gpu);
    return 0;
}
