// Writes down which experts a model picks for every token of some texts, in every layer, for replay.sh.
//
//   picks tokens.txt picks.bin model.gguf [further parts ...]
//
// tokens.txt has one text a line, as token numbers. A record is: text, position, layer, how many experts, and the experts.
#include "ggml-backend.h"
#include "llama.h"

#include <algorithm>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <sstream>
#include <string>
#include <thread>
#include <vector>

static const int AT_ONCE = 128, LONGEST = 4096;
static const char PICKS[] = "ffn_moe_topk-";

struct place { FILE * out; int text, first; };

[[noreturn]] static void stop(const std::string & why) {
    fprintf(stderr, "picks: %s\n", why.c_str());
    exit(1);
}

static bool keep(ggml_tensor * t, bool ask, void * data) {
    const size_t prefix = sizeof(PICKS) - 1;
    const bool wanted = strncmp(t->name, PICKS, prefix) == 0;
    if (ask || !wanted) { return wanted; }
    const place & at = *(const place *) data;
    std::vector<int32_t> ids(t->ne[0]);
    for (int i = 0; i < t->ne[1]; ++i) {
        ggml_backend_tensor_get(t, ids.data(), i*t->nb[1], ids.size()*sizeof(int32_t));
        const int32_t head[4] = { at.text, at.first + i, atoi(t->name + prefix), (int32_t) ids.size() };
        if (fwrite(head, sizeof(head), 1, at.out) != 1 || fwrite(ids.data(), sizeof(int32_t), ids.size(), at.out) != ids.size()) { stop("cannot write"); }
    }
    return true;
}

int main(int argc, char ** argv) {
    if (argc < 4) { stop("usage: picks tokens.txt picks.bin model.gguf [further parts ...]"); }
    std::ifstream in(argv[1]);
    place at = { fopen(argv[2], "wb"), 0, 0 };
    if (!in || !at.out) { stop("cannot open the texts or the answer"); }
    llama_backend_init();
    auto how = llama_model_default_params();
    how.lazy_mode = LLAMA_LAZY_MODE_ON;
    how.use_extra_bufts = false;
    llama_model * model = argc == 4 ? llama_model_load_from_file(argv[3], how) : llama_model_load_from_splits((const char **) argv + 3, argc - 3, how);
    if (!model) { stop("the model does not load"); }
    auto params = llama_context_default_params();
    params.n_ctx = LONGEST;
    params.n_batch = params.n_ubatch = AT_ONCE;
    params.n_threads = params.n_threads_batch = std::thread::hardware_concurrency();
    params.cb_eval = keep;
    params.cb_eval_user_data = &at;
    llama_context * ctx = llama_init_from_model(model, params);
    if (!ctx) { stop("no memory for a context"); }
    llama_batch_ext * batch = llama_batch_ext_init(ctx);
    for (std::string line; std::getline(in, line); ++at.text) {
        std::vector<llama_token> text;
        std::istringstream numbers(line);
        for (llama_token t; numbers >> t; ) { text.push_back(t); }
        text.resize(std::min<size_t>(text.size(), LONGEST));
        llama_memory_clear(llama_get_memory(ctx), true);
        for (at.first = 0; at.first < (int) text.size(); at.first += AT_ONCE) {
            llama_batch_ext_clear(batch);
            for (llama_pos pos = at.first; pos < std::min<int>(at.first + AT_ONCE, text.size()); ++pos) {
                const int i = llama_batch_ext_add_token(batch, 0, text[pos]);
                if (i < 0 || !llama_batch_ext_set_pos(batch, i, &pos)) { stop("cannot fill a batch"); }
            }
            if (llama_process(ctx, LLAMA_PROCESS_TYPE_DECODE, batch) != 0) { stop("a pass failed"); }
        }
        fprintf(stderr, "text %d\n", at.text + 1);
    }
    if (fclose(at.out) != 0) { stop("cannot write"); }
}
