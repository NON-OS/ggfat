// Writes some tables of a model a second time, in a lighter format, into a small file of their own. The model is not changed.
// llama-server takes that file with --shard and uses its tables in place of the model's.
//
//   lighter out.gguf q4_K "<which tables>" model.gguf [further parts of the model ...] [--matters imatrix.gguf]
//
// <which tables> is a regular expression for name and format, for example "q[56]_K$" or "^output.weight ". Of those it takes the ones
// with two dimensions that get smaller. Lookup tables and experts are never taken: they are read row by row, or from the SSD.
// The file after --matters is what llama-imatrix writes: how strongly a text used each column. Those that matter are then kept closest.
#include "ggml.h"
#include "gguf.h"
#include "llama-nonos-lighter.h"

#include <algorithm>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <regex>
#include <string>
#include <thread>
#include <vector>

struct table { std::string file; size_t at; ggml_tensor * from, * to; std::vector<float> matters; };

[[noreturn]] static void stop(const std::string & why) {
    fprintf(stderr, "lighter: %s\n", why.c_str());
    exit(1);
}

static std::vector<char> read(const table & t, size_t at, size_t size) {
    std::vector<char> data(size);
    std::ifstream in(t.file, std::ios::binary);
    if (!in.seekg(t.at + at) || !in.read(data.data(), size)) { stop("cannot read " + std::string(t.from->name)); }
    return data;
}

// for every column of a table the mean of its squared inputs. Empty where the text did not reach the table
static std::vector<float> columns(ggml_context * used, const ggml_tensor * t) {
    const ggml_tensor * sums = used ? ggml_get_tensor(used, (std::string(t->name) + ".in_sum2").c_str()) : nullptr;
    const ggml_tensor * counts = used ? ggml_get_tensor(used, (std::string(t->name) + ".counts").c_str()) : nullptr;
    if (!sums || !counts || ggml_nelements(sums) != t->ne[0] || ggml_nelements(counts) != 1 || ((const float *) counts->data)[0] <= 0) { return {}; }
    std::vector<float> out((const float *) sums->data, (const float *) sums->data + t->ne[0]);
    for (float & x : out) { x /= ((const float *) counts->data)[0]; }
    return out;
}

// a share of the rows for every thread; each reads, unpacks and packs its own
static std::vector<char> packed(const table & t) {
    const int64_t width = t.from->ne[0], rows = t.from->ne[1], jobs = std::max(1u, std::thread::hardware_concurrency());
    std::vector<char> out(ggml_nbytes(t.to));
    std::vector<std::thread> threads;
    for (int64_t j = 0; j < jobs; ++j) {
        threads.emplace_back([&, first = rows*j/jobs, last = rows*(j + 1)/jobs] {
            std::vector<float> plain(width);
            for (int64_t r = first; r < last; ++r) {
                const auto row = read(t, r*t.from->nb[1], t.from->nb[1]);
                if (t.from->type == GGML_TYPE_F32) { memcpy(plain.data(), row.data(), row.size()); }
                else { ggml_get_type_traits(t.from->type)->to_float(row.data(), plain.data(), width); }
                ggml_quantize_chunk(t.to->type, plain.data(), out.data() + r*t.to->nb[1], 0, 1, width, t.matters.empty() ? nullptr : t.matters.data());
            }
        });
    }
    for (auto & thread : threads) { thread.join(); }
    return out;
}

int main(int argc, char ** argv) {
    ggml_context * used = nullptr;
    if (argc > 6 && !strcmp(argv[argc - 2], "--matters")) {
        if (!gguf_init_from_file(argv[argc - 1], { false, &used })) { stop(std::string("cannot read ") + argv[argc - 1]); }
        argc -= 2;
    }
    if (argc < 5) { stop("usage: lighter out.gguf q4_K \"<which tables>\" model.gguf [further parts ...] [--matters imatrix.gguf]"); }
    ggml_type type = GGML_TYPE_COUNT;
    for (int i = 0; i < GGML_TYPE_COUNT; ++i) { if (ggml_type_name((ggml_type) i) && !strcmp(ggml_type_name((ggml_type) i), argv[2])) { type = (ggml_type) i; } }
    if (type == GGML_TYPE_COUNT || !ggml_is_quantized(type) || ggml_quantize_requires_imatrix(type)) { stop(std::string("cannot write ") + argv[2]); }
    const std::regex wanted(argv[3]), never("_exps|token_embd");

    ggml_init_params params = { ggml_tensor_overhead()*65536, nullptr, true };
    ggml_context * ctx = ggml_init(params);
    gguf_context * out = gguf_init_empty();
    std::vector<table> tables;
    uint64_t of = NONOS_LIGHTER_NONE;
    double before = 0, after = 0;
    size_t known = 0;
    for (int i = 4; i < argc; ++i) {
        ggml_context * meta = nullptr;
        gguf_context * in = gguf_init_from_file(argv[i], { true, &meta });
        if (!in) { stop(std::string("cannot read ") + argv[i]); }
        for (ggml_tensor * t = ggml_get_first_tensor(meta); t; t = ggml_get_next_tensor(meta, t)) {
            if (ggml_n_dims(t) != 2 || !std::regex_search(std::string(t->name) + " " + ggml_type_name(t->type), wanted) || std::regex_search(t->name, never)
                || t->ne[0] % ggml_blck_size(type) || ggml_row_size(type, t->ne[0]) >= t->nb[1]) { continue; }
            table one = { argv[i], gguf_get_data_offset(in) + gguf_get_tensor_offset(in, gguf_find_tensor(in, t->name)), t, ggml_new_tensor_2d(ctx, type, t->ne[0], t->ne[1]), columns(used, t) };
            known += !one.matters.empty();
            ggml_set_name(one.to, t->name);
            const auto begin = read(one, 0, std::min(NONOS_LIGHTER_BEGIN, ggml_nbytes(t)));
            of = nonos_lighter_add(of, begin.data(), begin.size());
            before += ggml_nbytes(t); after += ggml_nbytes(one.to);
            gguf_add_tensor(out, one.to);
            tables.push_back(one);
        }
    }
    if (tables.empty()) { stop("no table fits"); }
    if (used && !known) { stop("the file after --matters is about other tables"); }
    gguf_set_val_u64(out, NONOS_LIGHTER_KEY, of);

    const std::string half = std::string(argv[1]) + ".part";      // the name is only given to a whole file
    std::ofstream file(half, std::ios::binary);
    std::vector<char> head(gguf_get_meta_size(out));
    gguf_get_meta_data(out, head.data());
    file.write(head.data(), head.size());
    for (const auto & t : tables) {
        const auto data = packed(t);
        file.seekp(GGML_PAD(head.size(), gguf_get_alignment(out)) + gguf_get_tensor_offset(out, gguf_find_tensor(out, t.to->name)));
        file.write(data.data(), data.size());
    }
    const size_t end = GGML_PAD((size_t) file.tellp(), gguf_get_alignment(out));
    for (char zero = 0; file && (size_t) file.tellp() < end; ) { file.write(&zero, 1); }
    file.close();
    if (!file || rename(half.c_str(), argv[1])) { remove(half.c_str()); stop("cannot write " + half); }
    printf("%zu tables, %.0f MB in place of %.0f MB: %s\n", tables.size(), after/1e6, before/1e6, argv[1]);
    if (used) { printf("%zu of them by what matters\n", known); }
}
