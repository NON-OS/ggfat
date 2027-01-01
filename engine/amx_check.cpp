// Multiplies a weight with one and with three matrices at once, on the matrix unit of an Intel processor (AMX) and the plain way, and
// says how far apart the two are. Ends with 1 when any is wrong, and with 77 where there is no such unit. Without the fix in
// moe-fast-read.patch every product with three is wrong, some of it is written past the end, and the 16-bit format crashes.
// To build it, in a llama.cpp that was built with cmake -B build -DBUILD_SHARED_LIBS=OFF -DGGML_VULKAN=OFF:
//   g++ -O1 -std=c++17 -I ggml/include -I ggml/src engine/amx_check.cpp -o amx_check
//     build/ggml/src/libggml.a build/ggml/src/libggml-cpu.a build/ggml/src/libggml-base.a -lgomp -lpthread -ldl -lm
#include "ggml.h"
#include "ggml-cpu.h"
#include "ggml-alloc.h"
#include "ggml-backend.h"
#include "ggml-backend-impl.h"
#include <cmath>
#include <cstdio>
#include <cstring>
#include <random>
#include <string>
#include <vector>

static std::vector<float> run(ggml_backend_buffer_type_t buft, ggml_type type, int m, int batch, bool & used) {
    const int K = 512, N = 64;
    std::mt19937 rng(1); std::normal_distribution<float> d;
    std::vector<float> w(K*N), x((size_t) K*m*batch);
    for (auto & v : w) v = d(rng);
    for (auto & v : x) v = d(rng);
    std::vector<uint8_t> q(ggml_row_size(type, K)*N);
    ggml_quantize_chunk(type, w.data(), q.data(), 0, N, K, nullptr);
    ggml_context * c = ggml_init({ggml_tensor_overhead()*8 + ggml_graph_overhead(), nullptr, true});
    ggml_tensor * a = ggml_new_tensor_2d(c, type, K, N);
    ggml_backend_buffer_t ab = ggml_backend_alloc_ctx_tensors_from_buft(c, buft);
    ggml_backend_buffer_set_usage(ab, GGML_BACKEND_BUFFER_USAGE_WEIGHTS);
    ggml_backend_tensor_set(a, q.data(), 0, q.size());
    ggml_tensor * b = ggml_new_tensor_3d(c, GGML_TYPE_F32, K, m, batch);
    ggml_tensor * r = ggml_mul_mat(c, a, b);
    ggml_tensor * guard = ggml_new_tensor_1d(c, GGML_TYPE_F32, (int64_t) N*m*batch*8);       // takes what is written past the end
    ggml_backend_buffer_t cb = ggml_backend_alloc_ctx_tensors_from_buft(c, ggml_backend_cpu_buffer_type());
    ggml_backend_buffer_clear(cb, 0);
    memcpy(b->data, x.data(), ggml_nbytes(b));
    ggml_cgraph * g = ggml_new_graph(c);
    ggml_build_forward_expand(g, r);
    ggml_backend_t cpu = ggml_backend_cpu_init();
    ggml_backend_cpu_set_n_threads(cpu, 2);
    used = ggml_backend_dev_supports_op(ggml_backend_get_device(cpu), r);
    ggml_backend_graph_compute(cpu, g);
    std::vector<float> out((float *) r->data, (float *) r->data + ggml_nelements(r));
    size_t past = 0;
    for (int64_t i = 0; i < ggml_nelements(guard); ++i) past += ((float *) guard->data)[i] != 0;
    if (past) printf("  %zu numbers written past the end\n", past);
    ggml_backend_free(cpu);
    ggml_backend_buffer_free(cb);
    ggml_backend_buffer_free(ab);
    ggml_free(c);
    return out;
}

int main() {
    ggml_backend_dev_t dev = ggml_backend_dev_by_type(GGML_BACKEND_DEVICE_TYPE_CPU);
    auto get = (ggml_backend_dev_get_extra_bufts_t) ggml_backend_reg_get_proc_address(ggml_backend_dev_backend_reg(dev), "ggml_backend_dev_get_extra_bufts");
    ggml_backend_buffer_type_t amx = nullptr;
    for (auto * p = get(dev); p && *p; ++p) if (std::string(ggml_backend_buft_name(*p)) == "AMX") amx = *p;
    if (!amx) { puts("no AMX here"); return 77; }
    int bad = 0;
    for (auto type : { GGML_TYPE_Q4_0, GGML_TYPE_Q4_1, GGML_TYPE_Q8_0, GGML_TYPE_Q4_K, GGML_TYPE_Q5_K, GGML_TYPE_Q6_K, GGML_TYPE_IQ4_XS, GGML_TYPE_F16 })
        for (int m : { 1, 2, 3, 4, 40 }) for (int batch : { 1, 3 }) {
            bool u; auto x = run(amx, type, m, batch, u); auto y = run(ggml_backend_cpu_buffer_type(), type, m, batch, u);
            double e = 0, s = 0; for (size_t i = 0; i < x.size(); ++i) { e += (x[i]-y[i])*(x[i]-y[i]); s += y[i]*y[i]; }
            const bool wrong = !(std::sqrt(e/s) < 0.02); bad += wrong;
            printf("%-7s rows %2d batch %d: off by %.4f %s\n", ggml_type_name(type), m, batch, std::sqrt(e/s), wrong ? "WRONG" : "ok");
        }
    return bad ? 1 : 0;
}
