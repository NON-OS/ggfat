// Runs llama.cpp's own common_sampler_sample_and_accept_n and the server's server_accept_replay on the cases of
// tests/test_formal_guess.py. One case per line: way, sampler, tokens before, guesses. Tokens are split by commas and
// guesses by ';', '-' is empty. One line per case comes back: the tokens of each pass, passes split by ';'.
//
//   one     every token on its own; the field of the guesses holds how many
//   guess   one pass for each guess
//   again   the same, but a guess that was partly wrong is computed a second time, as the server does for a model that
//           can only go back to a checkpoint
#include <iostream>
#include <numeric>
#include <sstream>

#include "guess_model.h"
#include "server_accept_replay.inc"

static std::vector<std::string> split(const std::string & s, char by) {
    std::vector<std::string> out;
    std::stringstream in(s);
    for (std::string part; std::getline(in, part, by); ) {
        out.push_back(part);
    }
    return out;
}

static llama_tokens tokens_of(const std::string & s) {
    llama_tokens out;
    for (const auto & t : split(s == "-" ? "" : s, ',')) {
        out.push_back(std::stoi(t));
    }
    return out;
}

static common_params_sampling sampler_of(const std::string & name) {
    common_params_sampling p;
    p.temp = 0.0f;
    if (name == "repeats") {                // samplers that remember what was written
        p.penalty_repeat  = 1.7f;
        p.penalty_present = 20.0f;
        p.dry_multiplier  = 15.0f;
    } else if (name == "grammar") {
        p.grammar = { COMMON_GRAMMAR_TYPE_USER, "root ::= (\"a\" [b-f] | \"g\" [h-j] [a-c])+" };
    } else if (name == "probabilities") {   // the list of likely tokens is asked for, which takes another sampler at the end
        p.n_probs = 3;
    } else if (name != "plain") {
        throw std::runtime_error("unknown sampler " + name);
    }
    return p;
}

int main() {
    for (std::string line; std::getline(std::cin, line); ) {
        std::stringstream in(line);
        std::string way, sampler, before, guesses;
        in >> way >> sampler >> before >> guesses;
        auto params = sampler_of(sampler);
        common_sampler_ptr smpl(common_sampler_init(nullptr, params));
        fake_pass pass;
        pass.before = tokens_of(before);
        for (llama_token t : pass.before) {
            common_sampler_accept(smpl.get(), t, false);
        }
        // the last token is computed together with the guesses, as in the server
        pass.batch = { pass.before.back() };
        pass.before.pop_back();
        auto * ctx = (llama_context *) &pass;
        const auto drafts = way == "one" ? std::vector<std::string>(std::stoi(guesses), "-") : split(guesses, ';');
        for (size_t n = 0; n < drafts.size(); ++n) {
            llama_tokens draft = tokens_of(drafts[n]), out;
            if (way == "one") {
                out = { common_sampler_sample(smpl.get(), ctx, 0) };
                common_sampler_accept(smpl.get(), out[0], true);
            } else {
                pass.batch.insert(pass.batch.end(), draft.begin(), draft.end());
                common_sampler_ptr saved(common_sampler_clone(smpl.get()));
                out = common_sampler_sample_and_accept_n(smpl.get(), ctx, draft);
                if (way == "again" && out.size() < draft.size() + 1) {
                    common_sampler_copy(saved.get(), smpl.get());
                    pass.batch.resize(1);
                    pass.batch.insert(pass.batch.end(), out.begin(), out.end());
                    std::vector<int32_t> at(out.size() + 1);
                    std::iota(at.begin(), at.end(), 0);
                    out = server_accept_replay(smpl.get(), ctx, at, llama_tokens(out));
                }
            }
            pass.before.push_back(pass.batch[0]);
            pass.before.insert(pass.before.end(), out.begin(), out.end() - 1);
            pass.batch = { out.back() };
            for (size_t i = 0; i < out.size(); ++i) {
                std::cout << (i > 0 ? "," : n > 0 ? ";" : "") << out[i];
            }
        }
        std::cout << "\n";
    }
}
