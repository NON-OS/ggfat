// Runs a model once over some texts, layer by layer, and writes down which experts each token used.
// Usage: walk MODEL.gguf OUT.ids TOKENS TEXT...     every text is cut to TOKENS tokens
#include "ggml-backend.h"
#include "llama.h"
#include "parent.h"

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <iterator>
#include <string>
#include <thread>
#include <vector>

static FILE * ids_out = nullptr;

static void log_problems(ggml_log_level level, const char * text, void *) {
    if (level >= GGML_LOG_LEVEL_WARN && level != GGML_LOG_LEVEL_CONT) {
        fputs(text, stderr);
    }
}

// The router's choice is the last thing computed before the experts are read.
static bool on_tensor(ggml_tensor * t, bool ask, void *) {
    static const std::string choice = "ffn_moe_topk-";
    wait_for_pages();                      // the first question comes before the first computation
    const std::string name = t->name;
    if (name.rfind(choice, 0) != 0 || name.find(' ') != std::string::npos) {
        return false;
    }
    if (ask) {
        return true;
    }
    const int32_t layer = atoi(name.c_str() + choice.size());
    const int32_t used = (int32_t) t->ne[0], tokens = (int32_t) t->ne[1];
    std::vector<int32_t> ids((size_t) used*tokens);
    for (int32_t i = 0; i < tokens; ++i) {
        ggml_backend_tensor_get(t, ids.data() + (size_t) i*used, i*t->nb[1], used*sizeof(int32_t));
    }
    const int32_t head[3] = { layer, used, tokens };
    if (fwrite(head, sizeof head, 1, ids_out) != 1 || fwrite(ids.data(), sizeof(int32_t), ids.size(), ids_out) != ids.size()) {
        fail("cannot write the experts");
    }
    wait_for_layer(layer);
    return true;
}

static std::vector<llama_token> read_tokens(const llama_vocab * vocab, const char * path, int count) {
    std::ifstream file(path, std::ios::binary);
    const std::string text((std::istreambuf_iterator<char>(file)), {});
    std::vector<llama_token> tokens(text.size() + 8);
    const int found = llama_tokenize(vocab, text.data(), (int32_t) text.size(), tokens.data(), (int32_t) tokens.size(), true, true);
    if (found < count) {
        fail(std::string(path) + " is missing or has too few tokens");
    }
    tokens.resize(count);
    return tokens;
}

// how well the model predicts the second half of a text: a broken copy shows here at once
static void score(llama_context * ctx, const std::vector<llama_token> & text, int first, const char * name) {
    const int words = llama_vocab_n_tokens(llama_model_get_vocab(llama_get_model(ctx)));
    const int count = (int) text.size(), half = count/2;
    double loss = 0;
    int right = 0;
    for (int i = half; i < count - 1; ++i) {
        const float * odds = llama_get_logits_ith(ctx, first + i);
        const float * best = std::max_element(odds, odds + words);
        double sum = 0;
        for (int w = 0; w < words; ++w) {
            sum += std::exp((double) (odds[w] - *best));
        }
        loss += *best + std::log(sum) - odds[text[i + 1]];
        right += best - odds == text[i + 1];
    }
    const int scored = count - 1 - half;
    fprintf(stderr, "%s: next token right %.1f%%, perplexity %.2f over %d tokens\n", name, 100.0*right/scored, std::exp(loss/scored), scored);
}

int main(int argc, char ** argv) {
    const int count = argc > 4 ? atoi(argv[3]) : 0, texts = argc - 4;
    if (count < 4 || !(ids_out = fopen(argv[2], "wb"))) {
        fail("usage: walk MODEL.gguf OUT.ids TOKENS TEXT...");
    }
    llama_log_set(log_problems, nullptr);
    llama_backend_init();
    ggml_backend_dev_t no_gpu[] = { nullptr };
    auto model_params = llama_model_default_params();
    model_params.devices = no_gpu;
    model_params.n_gpu_layers = 0;
    model_params.load_mode = LLAMA_LOAD_MODE_MMAP;
    model_params.lazy_mode = LLAMA_LAZY_MODE_ON;
    model_params.use_extra_bufts = false;             // repacking would read every expert while loading
    llama_model * model = llama_model_load_from_file(argv[1], model_params);
    if (!model) {
        fail("cannot load the model");
    }
    auto params = llama_context_default_params();
    params.n_ctx = params.n_batch = params.n_ubatch = count*texts;   // one pass, so each layer is needed once
    params.n_seq_max = texts;
    params.kv_unified = texts > 1;
    params.n_threads = params.n_threads_batch = (int) std::thread::hardware_concurrency();
    params.cb_eval = on_tensor;
    llama_context * ctx = llama_init_from_model(model, params);
    if (!ctx) {
        fail("cannot make a context: too many tokens for this machine's memory?");
    }
    llama_batch_ext * batch = llama_batch_ext_init(ctx);
    std::vector<std::vector<llama_token>> tokens;
    for (int s = 0; s < texts; ++s) {
        tokens.push_back(read_tokens(llama_model_get_vocab(model), argv[4 + s], count));
        for (llama_pos i = 0; i < count; ++i) {
            const int32_t at = llama_batch_ext_add_token(batch, s, tokens[s][i]);
            if (at < 0 || !llama_batch_ext_set_pos(batch, at, &i) || !llama_batch_ext_set_output_logits(batch, at, i >= count/2)) {
                fail("cannot add a token to the batch");
            }
        }
    }
    ask_for_pages(true);
    if (llama_process(ctx, LLAMA_PROCESS_TYPE_DECODE, batch) != 0 || fclose(ids_out) != 0) {
        fail("the run failed");
    }
    for (int s = 0; s < texts; ++s) {
        score(ctx, tokens[s], s*count, argv[4 + s]);
    }
    llama_batch_ext_free(batch);
    llama_free(ctx);
    llama_model_free(model);
}
