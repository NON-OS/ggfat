// What a model thinks at every position of a text, and what its draft head would guess there. Two files of this say what lighter tables change.
//
//   choices tokens.txt out.tsv as_it_is.tsv|- model.gguf [further parts ...] [lighter.gguf]
//
// tokens.txt has one text a line, as token numbers. A line of the answer is: text, position, the next token of the text and the log of the
// chance the model gave it, its own choice, the log of the chance of the choice in as_it_is.tsv, and the guess of the draft head.
// The draft head sees what it sees while the model writes: this token, and the state after the one before. It guesses the token after this one.
#include "llama.h"

#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <map>
#include <memory>
#include <sstream>
#include <string>
#include <thread>
#include <vector>

static const int AT_ONCE = 128;     // a row of all words is 1 MB

[[noreturn]] static void stop(const std::string & why) {
    fprintf(stderr, "choices: %s\n", why.c_str());
    exit(1);
}

static int best(const float * row, int n) { return std::max_element(row, row + n) - row; }

static double log_of_sum(const float * row, int n) {
    const float top = row[best(row, n)];
    double sum = 0;
    for (int i = 0; i < n; ++i) { sum += std::exp((double) row[i] - top); }
    return top + std::log(sum);
}

struct passes {
    std::unique_ptr<llama_context, decltype(&llama_free)> ctx;
    std::unique_ptr<llama_batch_ext, decltype(&llama_batch_ext_free)> batch;

    passes(llama_model * model, llama_context_type type, int longest) : ctx(nullptr, llama_free), batch(nullptr, llama_batch_ext_free) {
        auto params = llama_context_default_params();
        params.ctx_type = type;
        params.n_ctx = (longest/256 + 1)*256;
        params.n_batch = params.n_ubatch = AT_ONCE;
        params.n_threads = params.n_threads_batch = std::thread::hardware_concurrency();
        ctx.reset(llama_init_from_model(model, params));
        if (!ctx) { stop("no memory for a context"); }
        batch.reset(llama_batch_ext_init(ctx.get()));
        llama_set_embeddings_nextn(ctx.get(), true, type == LLAMA_CONTEXT_TYPE_MTP);
    }

    // states: one for each token, for the draft head only
    void run(const std::vector<llama_token> & text, size_t first, size_t n, float * states, size_t width) {
        llama_batch_ext_clear(batch.get());
        for (size_t i = 0; i < n; ++i) {
            const llama_pos pos = first + i;
            const int at = llama_batch_ext_add_token(batch.get(), 0, text[pos]);
            if (at < 0 || !llama_batch_ext_set_pos(batch.get(), at, &pos) || !llama_batch_ext_set_output_logits(batch.get(), at, true) ||
                (states && !llama_batch_ext_set_embd_state(batch.get(), at, { states + i*width, 1, width }))) { stop("cannot fill a batch"); }
        }
        if (llama_process(ctx.get(), LLAMA_PROCESS_TYPE_DECODE, batch.get()) != 0) { stop("a pass failed"); }
    }
};

int main(int argc, char ** argv) {
    if (argc < 5) { stop("usage: choices tokens.txt out.tsv as_it_is.tsv|- model.gguf [further parts ...] [lighter.gguf]"); }
    std::vector<std::vector<llama_token>> texts;
    size_t longest = 0;
    std::ifstream in(argv[1]);
    for (std::string line; std::getline(in, line); ) {
        std::istringstream numbers(line);
        texts.emplace_back();
        for (llama_token t; numbers >> t; ) { texts.back().push_back(t); }
        longest = std::max(longest, texts.back().size());
    }
    std::map<std::pair<int, int>, int> as_it_is;
    if (strcmp(argv[3], "-")) {
        std::ifstream old(argv[3]);
        int text, pos, next, top, guess;
        for (double chance, same; old >> text >> pos >> next >> chance >> top >> same >> guess; ) { as_it_is[{text, pos}] = top; }
        if (as_it_is.empty()) { stop(std::string("nothing in ") + argv[3]); }
    }

    llama_backend_init();
    auto params = llama_model_default_params();
    params.load_mtp = true;
    params.lazy_mode = LLAMA_LAZY_MODE_ON;
    params.use_extra_bufts = false;     // the same arithmetic for every format
    std::unique_ptr<llama_model, decltype(&llama_model_free)> model(
        argc == 5 ? llama_model_load_from_file(argv[4], params) : llama_model_load_from_splits((const char **) argv + 4, argc - 4, params), llama_model_free);
    if (!model) { stop("the model does not load"); }
    const int words = llama_vocab_n_tokens(llama_model_get_vocab(model.get()));
    const size_t width = llama_model_n_embd_out(model.get());
    passes writer(model.get(), LLAMA_CONTEXT_TYPE_DEFAULT, longest), drafter(model.get(), LLAMA_CONTEXT_TYPE_MTP, longest);

    std::ofstream out(argv[2]);
    for (size_t k = 0; k < texts.size(); ++k) {
        llama_memory_clear(llama_get_memory(writer.ctx.get()), true);
        llama_memory_clear(llama_get_memory(drafter.ctx.get()), true);
        std::vector<float> before(width), states;
        for (size_t first = 0; first + 1 < texts[k].size(); first += AT_ONCE) {
            const size_t n = std::min<size_t>(AT_ONCE, texts[k].size() - 1 - first);
            writer.run(texts[k], first, n, nullptr, width);
            const float * after = llama_get_embeddings_nextn(writer.ctx.get());
            if (!after) { stop("the model gives no state for its draft head"); }
            states = before;
            states.insert(states.end(), after, after + (n - 1)*width);
            before.assign(after + (n - 1)*width, after + n*width);
            drafter.run(texts[k], first, n, states.data(), width);
            for (size_t i = 0; i < n; ++i) {
                const float * row = llama_get_logits_ith(writer.ctx.get(), i);
                const int pos = first + i, next = texts[k][pos + 1], top = best(row, words);
                const auto old = as_it_is.find({(int) k, pos});
                const double all = log_of_sum(row, words);
                out << k << '\t' << pos << '\t' << next << '\t' << row[next] - all << '\t' << top << '\t' << row[old == as_it_is.end() ? top : old->second] - all
                    << '\t' << best(llama_get_logits_ith(drafter.ctx.get(), i), words) << '\n';
            }
            out.flush();
        }
        fprintf(stderr, "text %zu of %zu\n", k + 1, texts.size());
    }
}
