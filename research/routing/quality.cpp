// What does it cost to prefer experts in memory? The router's picks of a text are changed the way a cache of a given size would
// have changed them in passes of P tokens, and the text is predicted with those picks. One layer's cache only depends on that
// layer, so a big batch can be used and still every pass sees the cache the pass before it left.
#include "llama.h"
#include "ggml-backend.h"
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <vector>
struct rule { char mode; float a; int b; };   // n: none, l: lean a after the first b, m/s: give up at most a share a of the weight (s: an expert the pass reads anyway is free)
static rule R; static const int P = 5; static float SHARE = .3f;
struct cache { std::vector<float> score; std::vector<char> in; };
static std::vector<cache> C; static std::vector<std::vector<float>> probs;
static long long uses, misses, swaps, picks; static double lost; static bool count_on;
static bool cb(ggml_tensor * t, bool ask, void *) {
    const bool p = !strncmp(t->name, "ffn_moe_probs-", 14), k = !strncmp(t->name, "ffn_moe_topk-", 13);
    if (ask) return p || k;
    if (!p && !k) return true;
    const int il = atoi(strchr(t->name, '-') + 1);
    if ((int) C.size() <= il) { C.resize(il + 1); probs.resize(il + 1); }
    if (p) { probs[il].resize(ggml_nelements(t)); GGML_ASSERT(ggml_is_contiguous(t) && t->type == GGML_TYPE_F32); memcpy(probs[il].data(), t->data, ggml_nbytes(t)); return true; }
    const int K = t->ne[0], N = t->ne[1], E = probs[il].size()/N; cache & c = C[il];
    if (c.score.empty()) { c.score.assign(E, 0); c.in.assign(E, 0); for (int e = 0; e < E*SHARE; ++e) c.in[e] = 1; }
    std::vector<int> ord(E); std::vector<char> need(E);
    for (int s = 0; s < N; s += P) {
        const int n = std::min(P, N - s);
        std::fill(need.begin(), need.end(), 0);
        std::vector<std::vector<int>> sel(n);
        for (int i = 0; i < n; ++i) { const int32_t * d = (const int32_t *) ((char *) t->data + (s + i)*t->nb[1]); sel[i].assign(d, d + K); const float * q = &probs[il][(size_t)(s + i)*E]; std::sort(sel[i].begin(), sel[i].end(), [&](int a, int b) { return q[a] > q[b]; }); }
        if (R.mode == 's') for (int i = 0; i < n; ++i) for (int j = 0; j < R.b; ++j) need[sel[i][j]] = 1;   // read whatever happens
        if (R.mode == 'w') {   // a missing expert is read only if its share of the weight, added up over the pass, reaches a
            std::vector<double> W(E, 0); std::vector<double> all(n, 0); std::vector<char> first(E, 0);
            for (int i = 0; i < n; ++i) { const float * q = &probs[il][(size_t)(s + i)*E]; for (int e : sel[i]) all[i] += q[e]; for (int e : sel[i]) W[e] += q[e]/all[i]; for (int j = 0; j < R.b; ++j) first[sel[i][j]] = 1; }
            for (int i = 0; i < n; ++i) {
                const float * q = &probs[il][(size_t)(s + i)*E]; std::vector<int> ok; double now = 0;
                for (int e = 0; e < E; ++e) if (c.in[e] || W[e] >= R.a || first[e]) ok.push_back(e);
                if ((int) ok.size() < K) continue;
                std::partial_sort(ok.begin(), ok.begin() + K, ok.end(), [&](int a, int b) { return q[a] > q[b]; });
                for (int j = 0; j < K; ++j) { now += q[ok[j]]; if (count_on && std::find(sel[i].begin(), sel[i].end(), ok[j]) == sel[i].end()) swaps++; }
                if (count_on) lost += 1 - now/all[i];
                sel[i].assign(ok.begin(), ok.begin() + K);
                int32_t * d = (int32_t *) ((char *) t->data + (s + i)*t->nb[1]); std::copy(sel[i].begin(), sel[i].end(), d);
            }
        }
        for (int i = 0; i < n && R.mode != 'n' && R.mode != 'w'; ++i) {
            const float * q = &probs[il][(size_t)(s + i)*E];
            for (int e = 0; e < E; ++e) ord[e] = e;
            std::vector<char> have(E, 0); double all = 0; for (int e : sel[i]) { have[e] = 1; all += q[e]; }
            std::vector<int> alt; for (int e = 0; e < E; ++e) if (!have[e] && (c.in[e] || need[e])) alt.push_back(e);
            const int m = std::min<int>(K, alt.size()); std::partial_sort(alt.begin(), alt.begin() + m, alt.end(), [&](int a, int b) { return q[a] > q[b]; });
            double left = R.a*all; int at = 0;
            for (int j = K - 1; j >= R.b && at < m; --j) {
                const int e = sel[i][j]; if (c.in[e] || need[e]) continue;
                const float loss = q[e] - q[alt[at]];
                if (R.mode == 'l' ? q[alt[at]]*(1 + R.a) <= q[e] : loss > left) { if (R.mode == 'l') continue; break; }
                left -= loss; if (count_on) { swaps++; lost += loss/all; } sel[i][j] = alt[at++];
            }
            int32_t * d = (int32_t *) ((char *) t->data + (s + i)*t->nb[1]); std::copy(sel[i].begin(), sel[i].end(), d);
        }
        std::vector<char> used(E, 0); for (auto & v : sel) for (int e : v) { used[e] = 1; }
        if (count_on) for (int e = 0; e < E; ++e) if (used[e]) { uses++; misses += !c.in[e]; }
        if (count_on) picks += n*K;
        for (float & x : c.score) x *= std::pow(.97f, n);
        for (auto & v : sel) for (int e : v) c.score[e] += 1;
        for (int e = 0; e < E; ++e) ord[e] = e;
        const int cap = E*SHARE; std::nth_element(ord.begin(), ord.begin() + cap, ord.end(), [&](int a, int b) { const float x = c.score[a] + 1e3f*used[a], y = c.score[b] + 1e3f*used[b]; return x != y ? x > y : a < b; });
        std::fill(c.in.begin(), c.in.end(), 0); for (int i = 0; i < cap; ++i) c.in[ord[i]] = 1;
    }
    return true;
}
int main(int c, char ** v) {
    std::string text; { FILE * f = fopen(v[2], "rb"); char b[65536]; size_t n; while ((n = fread(b,1,sizeof b,f))) text.append(b,n); fclose(f); }
    const int max = atoi(v[3]), B = 512;
    llama_log_set([](ggml_log_level, const char *, void *) {}, nullptr); llama_backend_init();
    auto mp = llama_model_default_params(); mp.n_gpu_layers = 0; mp.lazy_mode = LLAMA_LAZY_MODE_ON; mp.use_extra_bufts = false; mp.load_mode = LLAMA_LOAD_MODE_MMAP;
    auto * m = llama_model_load_from_file(v[1], mp); auto * vo = llama_model_get_vocab(m); const int V = llama_vocab_n_tokens(vo);
    std::vector<llama_token> tk(text.size() + 8); int n = std::min(max, llama_tokenize(vo, text.data(), text.size(), tk.data(), tk.size(), true, true));
    std::vector<float> base; std::vector<int> top;
    for (int a = 4; a < c; ++a) {
        R = {'n', 0, 0}; sscanf(v[a], "%c,%f,%d", &R.mode, &R.a, &R.b); C.clear(); probs.clear(); uses = misses = swaps = picks = 0; lost = 0;
        auto cp = llama_context_default_params(); cp.n_ctx = n + 8; cp.n_batch = cp.n_ubatch = B; cp.n_threads = cp.n_threads_batch = 4; cp.cb_eval = cb;
        auto * x = llama_init_from_model(m, cp); std::vector<float> nll; std::vector<int> t1; auto b = llama_batch_init(B, 0, 1);
        for (int i = 0; i < n; i += B) {
            b.n_tokens = std::min(B, n - i); count_on = i > 0;
            for (int j = 0; j < b.n_tokens; ++j) { b.token[j] = tk[i+j]; b.pos[j] = i+j; b.n_seq_id[j] = 1; b.seq_id[j][0] = 0; b.logits[j] = 1; }
            if (llama_decode(x, b)) { printf("decode failed\n"); return 1; }
            for (int j = 0; j < b.n_tokens; ++j) if (i > 0 && i + j + 1 < n) {
                const float * l = llama_get_logits_ith(x, j); const float mx = *std::max_element(l, l + V); double s = 0; for (int k = 0; k < V; ++k) s += exp(l[k] - mx);
                nll.push_back(log(s) + mx - l[tk[i+j+1]]); t1.push_back(std::max_element(l, l + V) - l);
            }
        }
        llama_batch_free(b); llama_free(x);
        if (base.empty()) { base = nll; top = t1; }
        double d = 0, d2 = 0, s = 0, h[2] = {0}; int same = 0; const int M = nll.size();
        for (int i = 0; i < M; ++i) { const double e = nll[i] - base[i]; d += e; d2 += e*e; s += nll[i]; h[i >= M/2] += e; same += t1[i] == top[i]; }
        d /= M; const double se = sqrt((d2/M - d*d)/M);
        printf("%-10s ppl %.3f  nll %+.4f +- %.4f (first half %+.4f, second %+.4f)  same top %.1f%%  hit %.1f%%  misses/layer %.2f  swapped %.1f%%  weight given up %.2f%%\n",
            v[a], exp(s/M), d, se, h[0]/(M/2), h[1]/(M - M/2), 100.0*same/M, 100 - 100.0*misses/uses, (double) misses*P*8/picks, 100.0*swaps/picks, 100*lost*8/picks);
        fflush(stdout);
    }
}
