// A model of 12 tokens for guess_main.cpp: it stands in for the GPU and the vocabulary, and for nothing else.
// The numbers of a position depend only on the tokens up to it. That is the assumption the theorem names (PassAgrees),
// so this cannot show whether a GPU keeps it.
#include "common.h"
#include "log.h"
#include "sampling.h"
#include "llama-vocab.h"

static constexpr int N_TOK = 12;            // 10 and 11 end the answer

// the tokens of one pass: what was there, then the token written last and the guesses
struct fake_pass {
    std::vector<llama_token> before, batch;
    float logits[N_TOK];
};

// the same sum as Nonos.GuessCase.number in Lean; no two tokens get the same number
static void numbers_after(const std::vector<llama_token> & before, const std::vector<llama_token> & batch, size_t n, float * out) {
    uint64_t h = 17;
    for (llama_token t : before) {
        h = (h*131 + t + 7) % 1000003;
    }
    for (size_t i = 0; i < n; ++i) {
        h = (h*131 + batch.at(i) + 7) % 1000003;
    }
    for (uint64_t t = 0; t < N_TOK; ++t) {
        out[t] = (float) (((h*(t + 3) + t*t*31) % 10007)*N_TOK + t)/1000.0f;
    }
}

extern "C" {
float * llama_get_logits_ith(llama_context * ctx, int32_t i) {
    auto * pass = (fake_pass *) ctx;
    numbers_after(pass->before, pass->batch, i + 1, pass->logits);
    return pass->logits;
}
const llama_model * llama_get_model(const llama_context *) { return nullptr; }
const llama_vocab * llama_model_get_vocab(const llama_model *) { static const llama_vocab v; return &v; }
int32_t llama_vocab_n_tokens(const llama_vocab *) { return N_TOK; }
bool llama_vocab_is_eog(const llama_vocab *, llama_token t) { return t >= 10; }
const llama_token * llama_vocab_get_suppress_tokens(const llama_vocab *, int32_t * n) { *n = 0; return nullptr; }
llama_sampler_chain_params llama_sampler_chain_default_params() { return { true }; }
void llama_synchronize(llama_context *) {}
// nothing was sampled on the GPU
llama_token llama_get_sampled_token_ith(llama_context *, int32_t) { return LLAMA_TOKEN_NULL; }
float * llama_get_sampled_probs_ith(llama_context *, int32_t) { return nullptr; }
float * llama_get_sampled_logits_ith(llama_context *, int32_t) { return nullptr; }
llama_token * llama_get_sampled_candidates_ith(llama_context *, int32_t) { return nullptr; }
int64_t ggml_time_us(void) { return 0; }
void ggml_abort(const char * file, int line, const char * fmt, ...) {
    fprintf(stderr, "%s:%d: abort: %s\n", file, line, fmt);
    abort();
}
}

// token 0 is the letter a, token 9 is j: enough for a grammar
struct llama_vocab::impl {};
llama_vocab::llama_vocab() {}
llama_vocab::~llama_vocab() {}
uint32_t llama_vocab::n_tokens() const { return N_TOK; }
bool llama_vocab::is_eog(llama_token t) const { return t >= 10; }
const std::string & llama_vocab::token_to_piece(llama_token t) const {
    static const std::vector<std::string> pieces = { "a", "b", "c", "d", "e", "f", "g", "h", "i", "j", "", "" };
    return pieces.at(t);
}
std::string llama_vocab::detokenize(const std::vector<llama_token> & tokens, bool) const {
    std::string s;
    for (llama_token t : tokens) {
        s += token_to_piece(t);
    }
    return s;
}
std::vector<llama_token> llama_vocab::tokenize(const std::string & text, bool, bool) const {
    std::vector<llama_token> out;
    for (char c : text) {
        if (c >= 'a' && c <= 'j') {
            out.push_back(c - 'a');
        }
    }
    return out;
}

common_time_meas::common_time_meas(int64_t & t_acc, bool) : t_start_us(0), t_acc(t_acc) {}
common_time_meas::~common_time_meas() {}
int common_log_get_verbosity_thold(void) { return -1; }   // no log lines
common_log * common_log_main() { return nullptr; }
void common_log_add(common_log *, ggml_log_level, const char *, ...) {}
