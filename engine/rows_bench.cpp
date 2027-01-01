// Which Metal kernel is fastest for 1 to 8 tokens at a time, in the formats and shapes of the 35B and the 180B that stay in memory.
//
// A pass with guesses has 3 to 5 tokens. llama.cpp chooses its kernel by limits measured on an M3 Ultra, and this measures them on the
// Mac it runs on: every way of LLAMA_METAL_ROWS in turn, on weights that are too many for the GPU's cache, one operation after the other.
// Results are compared with the same sum on the processor. No model is needed; it takes about half a minute and 400 MB.
//
//     rows_bench [tokens, default 1, 3 and 5 in turn]
#include "ggml.h"
#include "ggml-alloc.h"
#include "ggml-backend.h"

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <map>
#include <random>
#include <string>
#include <vector>

extern "C" void nonos_rows_set(const char * name); // ggml-metal-common.cpp

static constexpr int    ROUNDS = 12, MADE = 16; // rows of weights that are packed for real
static constexpr size_t ENOUGH = 128u << 20;    // bytes of weights, far more than the GPU's cache

static const std::vector<const char *> WAYS = { "auto", "one", "ext", "mma", "mm", "own" };

struct Kind { const char * model; ggml_type type; int64_t cols, rows; int per_pass; };
static const std::vector<Kind> KINDS = {
    { "35B",  GGML_TYPE_Q6_K,    2048, 12288, 30 },
    { "35B",  GGML_TYPE_Q6_K,    4096,  2048, 40 },
    { "35B",  GGML_TYPE_Q6_K,    2048,  8192, 11 },
    { "35B",  GGML_TYPE_Q6_K,    2048,   512, 100 },
    { "35B",  GGML_TYPE_Q5_K,    8192,   260, 80 },
    { "35B",  GGML_TYPE_Q5_K,     256,  8192, 80 },
    { "180B", GGML_TYPE_IQ4_XS,  2560, 10240, 46 },
    { "180B", GGML_TYPE_IQ4_XS,  2560,  6144, 22 },
    { "180B", GGML_TYPE_IQ4_XS,  2560,   640, 57 },
    { "180B", GGML_TYPE_IQ3_S,   2560,  6144, 12 },
    { "180B", GGML_TYPE_Q8_0,    6144,  2560, 48 },
    { "180B", GGML_TYPE_BF16,   10240,   320, 96 },
    { "180B", GGML_TYPE_BF16,     320, 10240, 96 },
    { "180B", GGML_TYPE_BF16,    2560,   512, 60 },
};

static std::mt19937 dice(7);

static std::vector<float> numbers(int64_t n) {
    std::vector<float> v(n);
    for (float & f : v) { f = (float) (dice() % 2001)/1000.0f - 1.0f; }
    return v;
}

// some rows packed for real, and repeated in another order: packing them all would take minutes
static std::vector<uint8_t> packed(const Kind & k, size_t bytes) {
    const size_t row = ggml_row_size(k.type, k.cols);
    const std::vector<float> plain = numbers(MADE*k.cols), importance(k.cols, 1.0f);
    std::vector<uint8_t> some(MADE*row), all(bytes);
    ggml_quantize_init(k.type);
    ggml_quantize_chunk(k.type, plain.data(), some.data(), 0, MADE, k.cols, importance.data());
    for (size_t at = 0; at < bytes; at += row) { memcpy(all.data() + at, some.data() + (dice() % MADE)*row, row); }
    return all;
}

// the largest error of some results, as a share of what was added up
static double error(const Kind & k, const std::vector<uint8_t> & weights, const std::vector<float> & x, ggml_tensor * out) {
    std::vector<float> got(ggml_nelements(out)), plain(k.cols);
    ggml_backend_tensor_get(out, got.data(), 0, ggml_nbytes(out));
    const size_t row = ggml_row_size(k.type, k.cols);
    double worst = 0;
    for (int64_t r = 0; r < k.rows; r += r + 64 < k.rows ? 61 : 1) {
        if (k.type == GGML_TYPE_BF16) { ggml_bf16_to_fp32_row((const ggml_bf16_t *) (weights.data() + r*row), plain.data(), k.cols); }
        else                          { ggml_get_type_traits(k.type)->to_float(weights.data() + r*row, plain.data(), k.cols); }
        for (int64_t t = 0; t < out->ne[1]; ++t) {
            double sum = 0, size = 0;
            for (int64_t i = 0; i < k.cols; ++i) { const double p = (double) plain[i]*x[t*k.cols + i]; sum += p; size += std::fabs(p); }
            const double e = std::fabs(got[t*k.rows + r] - sum)/size;
            if (!(e <= worst)) { worst = e; }
        }
    }
    return worst;
}

// microseconds per operation for every way, the middle of all rounds. Each way takes its turn in every round, so that a clock that
// changes hits them all
static std::map<std::string, double> measure(ggml_backend_t gpu, const Kind & k, int tokens, bool & right) {
    const int copies = (int) (ENOUGH/(ggml_row_size(k.type, k.cols)*k.rows)) + 1;
    ggml_init_params p = { (size_t) (copies*2 + 8)*ggml_tensor_overhead() + ggml_graph_overhead(), nullptr, true };
    ggml_context * ctx = ggml_init(p);
    ggml_cgraph * graph = ggml_new_graph(ctx);
    ggml_tensor * x = ggml_new_tensor_2d(ctx, GGML_TYPE_F32, k.cols, tokens);
    std::vector<ggml_tensor *> weights;
    for (int i = 0; i < copies; ++i) {
        weights.push_back(ggml_new_tensor_2d(ctx, k.type, k.cols, k.rows));
        ggml_build_forward_expand(graph, ggml_mul_mat(ctx, weights.back(), x));
    }
    ggml_backend_buffer_t buffer = ggml_backend_alloc_ctx_tensors(ctx, gpu);
    const std::vector<uint8_t> bytes = packed(k, ggml_nbytes(weights[0]));
    for (ggml_tensor * w : weights) { ggml_backend_tensor_set(w, bytes.data(), 0, bytes.size()); }
    const std::vector<float> in = numbers(ggml_nelements(x));
    ggml_backend_tensor_set(x, in.data(), 0, ggml_nbytes(x));

    std::map<std::string, std::vector<double>> took;
    for (int round = -1; round < ROUNDS; ++round) {     // the first one also builds the kernels, and is not counted
        for (const char * way : WAYS) {
            nonos_rows_set(way);
            const int64_t t = ggml_time_us();
            if (ggml_backend_graph_compute(gpu, graph) != GGML_STATUS_SUCCESS) { fprintf(stderr, "%s failed\n", way); exit(1); }
            if (round >= 0) { took[way].push_back((double) (ggml_time_us() - t)/copies); continue; }
            const double e = error(k, bytes, in, ggml_graph_node(graph, 0));
            if (!(e < 1e-3)) { printf("WRONG RESULTS: %s, %s, %d tokens, error %g\n", way, ggml_type_name(k.type), tokens, e); right = false; }
        }
    }
    std::map<std::string, double> middle;
    for (auto & [way, us] : took) { std::sort(us.begin(), us.end()); middle[way] = us[us.size()/2]; }
    ggml_backend_buffer_free(buffer);
    ggml_free(ctx);
    return middle;
}

int main(int argc, char ** argv) {
    setenv("GGML_METAL_CONCURRENCY_DISABLE", "1", 1);   // one operation after the other, as they depend on each other in a model
    ggml_backend_t gpu = ggml_backend_init_by_type(GGML_BACKEND_DEVICE_TYPE_GPU, nullptr);
    if (gpu == nullptr) { fprintf(stderr, "no GPU\n"); return 2; }

    bool right = true;
    std::map<std::string, std::map<std::string, double>> pass;
    printf("microseconds per operation, and GB/s of weights for the fastest\n%-5s %-7s %-12s %6s", "model", "format", "shape", "tokens");
    for (const char * way : WAYS) { printf(" %7s", way); }
    printf("\n");
    for (const Kind & k : KINDS) {
        const std::vector<int> asked = argc > 1 ? std::vector<int>{ atoi(argv[1]) } : std::vector<int>{ 1, 3, 5 };
        for (int tokens : asked) {
            const auto us = measure(gpu, k, tokens, right);
            const auto best = std::min_element(us.begin(), us.end(), [](auto & a, auto & b) { return a.second < b.second; });
            const std::string shape = std::to_string(k.cols) + "x" + std::to_string(k.rows), sum = std::string(k.model) + ", " + std::to_string(tokens) + " tokens";
            printf("%-5s %-7s %-12s %6d", k.model, ggml_type_name(k.type), shape.c_str(), tokens);
            for (const char * way : WAYS) { printf(" %7.1f", us.at(way)); pass[sum][way] += us.at(way)*k.per_pass/1000; }
            printf("  %s %.0f GB/s\n", best->first.c_str(), (double) ggml_row_size(k.type, k.cols)*k.rows/best->second/1000);
            pass[sum]["best of each"] += best->second*k.per_pass/1000;
            fflush(stdout);
        }
    }
    for (auto & [sum, ways] : pass) {
        printf("%s, ms for these operations in one pass:", sum.c_str());
        for (auto & [way, ms] : ways) { printf("  %s %.1f", way.c_str(), ms); }
        printf("\n");
    }
    printf(right ? "all results fine\n" : "SOME RESULTS ARE WRONG\n");
    ggml_backend_free(gpu);
    return right ? 0 : 1;
}
