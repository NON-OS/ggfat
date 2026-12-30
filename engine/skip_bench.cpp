// What a skipped expert costs the GPU, at the 180B's shapes: 48 layers, 10 experts per token, 2560 x 640 weights.
//
// Split-phase computes a layer's experts in two passes, and each pass skips the experts of the other one. This runs both
// passes with made-up weights and prints milliseconds per pass and a checksum of the result, so that two builds or two
// settings of LLAMA_MOE_ZERO_ONCE or LLAMA_METAL_IQ can be compared, and how far the GPU is from the same sum on the processor.
// No model is needed. The formats are those of the 180B: two parts of an expert in the one asked for, the third at Q2_0.
//
//     skip_bench [tokens per pass, default 5] [share found in the cache, default 0.9] [iq2_s, iq2_xxs, iq1_m or q2_0, default iq2_s]
#include "ggml.h"
#include "ggml-alloc.h"
#include "ggml-backend.h"

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <random>
#include <vector>

static constexpr int LAYERS = 48, USED = 10, EMBD = 2560, FF = 640, SLOTS = 64, ROUNDS = 40, ROWS = 32;

int main(int argc, char ** argv) {
    const int   tokens = argc > 1 ? atoi(argv[1]) : 5;
    const float found  = argc > 2 ? (float) atof(argv[2]) : 0.9f;
    ggml_type type = GGML_TYPE_COUNT;
    const char * asked = argc > 3 ? argv[3] : "iq2_s";
    for (ggml_type t : { GGML_TYPE_IQ2_S, GGML_TYPE_IQ2_XXS, GGML_TYPE_IQ1_M, GGML_TYPE_Q2_0 }) {
        if (strcmp(ggml_type_name(t), asked) == 0) { type = t; }
    }
    if (type == GGML_TYPE_COUNT) {
        fprintf(stderr, "not a format this knows: %s\n", asked);
        return 2;
    }
    ggml_backend_t gpu = ggml_backend_init_by_type(GGML_BACKEND_DEVICE_TYPE_GPU, nullptr);
    if (gpu == nullptr) {
        fprintf(stderr, "no GPU\n");
        return 2;
    }

    ggml_init_params params = { 4096*ggml_tensor_overhead(), nullptr, true };
    ggml_context * weights = ggml_init(params);
    ggml_tensor * up   = ggml_new_tensor_3d(weights, type, EMBD, FF, SLOTS);
    ggml_tensor * gate = ggml_new_tensor_3d(weights, type, EMBD, FF, SLOTS);
    ggml_tensor * down = ggml_new_tensor_3d(weights, GGML_TYPE_Q2_0, FF, EMBD, SLOTS);
    ggml_tensor * x    = ggml_new_tensor_3d(weights, GGML_TYPE_F32, EMBD, 1, tokens);
    ggml_tensor * h    = ggml_new_tensor_3d(weights, GGML_TYPE_F32, FF, USED, tokens);
    ggml_tensor * all  = ggml_new_tensor_2d(weights, GGML_TYPE_I32, USED, tokens);
    ggml_tensor * hits = ggml_new_tensor_2d(weights, GGML_TYPE_I32, USED, tokens);
    ggml_tensor * miss = ggml_new_tensor_2d(weights, GGML_TYPE_I32, USED, tokens);
    ggml_backend_buffer_t buffer = ggml_backend_alloc_ctx_tensors(weights, gpu);

    std::mt19937 random(7);
    for (ggml_tensor * w : { up, gate, down }) {
        // some rows are packed for real and repeated in another order, as packing 100 million weights would take minutes
        const int64_t cols = w->ne[0];
        const size_t row = ggml_row_size(w->type, cols);
        std::vector<float> values(ROWS*cols), importance(cols, 1.0f);
        for (float & f : values) { f = (float) (random() % 2000)/1000.0f - 1.0f; }
        std::vector<uint8_t> some(ROWS*row), bytes(ggml_nbytes(w));
        ggml_quantize_init(w->type);
        ggml_quantize_chunk(w->type, values.data(), some.data(), 0, ROWS, cols, importance.data());
        for (size_t i = 0; i < bytes.size()/row; ++i) { memcpy(bytes.data() + i*row, some.data() + (random() % ROWS)*row, row); }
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

    // the first expert of every token, the same sum on the processor: the largest error as a share of what was added up
    auto error = [&](ggml_tensor * w, ggml_tensor * in, ggml_tensor * out) {
        const int64_t cols = w->ne[0], rows = w->ne[1];
        const size_t row = ggml_row_size(w->type, cols);
        std::vector<uint8_t> packed(rows*row);
        std::vector<float> plain(cols), from(cols), got(rows);
        double worst = 0;
        for (int t = 0; t < tokens; ++t) {
            ggml_backend_tensor_get(w,   packed.data(), a[USED*t]*w->nb[2], packed.size());
            ggml_backend_tensor_get(in,  from.data(),   t*in->nb[2],        cols*sizeof(float));
            ggml_backend_tensor_get(out, got.data(),    t*out->nb[2],       rows*sizeof(float));
            for (int64_t r = 0; r < rows; ++r) {
                ggml_get_type_traits(w->type)->to_float(packed.data() + r*row, plain.data(), cols);
                double sum = 0, size = 0;
                for (int64_t i = 0; i < cols; ++i) { sum += (double) plain[i]*from[i]; size += std::fabs((double) plain[i]*from[i]); }
                const double e = std::fabs(got[r] - sum)/size;
                if (!(e <= worst)) { worst = e; }
            }
        }
        return worst;
    };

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
        if (passes.size() == 1) {
            const double worst = std::max({ error(up, x, last[0]), error(gate, x, last[1]), error(down, h, last[2]) });
            printf("largest error against the processor: %.1e, %s\n", worst, worst < 1e-5 ? "fine" : "WRONG");
        }
        std::sort(ms.begin(), ms.end());
        printf("%-34s %7.2f ms   (fastest %.2f)   checksum %016llx, %.0f%% zeros\n", name, ms[ms.size()/2], ms[0], (unsigned long long) sum, 100.0*zeros/count);
        ggml_backend_buffer_free(results);
        ggml_free(ctx);
        return ms[ms.size()/2];
    };
    ggml_time_init();
    printf("%s, %s, %d tokens per pass, %.0f%% of the experts in the cache\n", ggml_backend_name(gpu), ggml_type_name(type), tokens, found*100);
    const double once = run("every expert, one pass", { all });
    const double two  = run("cached first, then the missing", { hits, miss });
    printf("the second pass costs %.2f ms, %.2f per token\n", two - once, (two - once)/tokens);
    ggml_backend_buffer_free(buffer);
    ggml_free(weights);
    ggml_backend_free(gpu);
    return 0;
}
