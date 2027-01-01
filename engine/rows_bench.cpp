// How long it takes to read scattered rows of the table that stays on the SSD (per_layer_token_embd): every token needs 16 of them.
//
//   rows_bench model.gguf [further parts ...]
//
// Two sizes: 88 rows, what a writing pass of 6 tokens finds new, and 67,646, a prompt chunk of 8,192. The ways take turns, each time with
// rows nobody has asked for before, so nothing is in memory but what an earlier way left there by chance.
//   hint   as llama.cpp does: tell the system which pages are wanted, one call a page, then unpack the rows, which waits for them
//   N      N threads read the blocks of 4 KB that hold the rows, past the system's own cache, and unpack them
// Only reads. Needs no GPU, no server and less than 1 GB of memory.
#include "ggml.h"
#include "gguf.h"
#include "crew.h"

#include <fcntl.h>
#include <sys/mman.h>
#include <unistd.h>

#include <algorithm>
#include <atomic>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <map>
#include <random>
#include <string>
#include <vector>

static const size_t BLOCK = 4096;

[[noreturn]] static void stop(const std::string & why) {
    fprintf(stderr, "rows_bench: %s\n", why.c_str());
    exit(1);
}

struct rows_file {
    std::string path;
    size_t at = 0, row = 0, width = 0, count = 0, size = 0;
    ggml_to_float_t unpack = nullptr;
    int fd = -1, direct = -1;
    const char * map = nullptr;
};

static rows_file open_table(int argc, char ** argv) {
    for (int i = 1; i < argc; ++i) {
        ggml_context * meta = nullptr;
        gguf_context * in = gguf_init_from_file(argv[i], { true, &meta });
        if (!in) { stop(std::string("cannot read ") + argv[i]); }
        const ggml_tensor * t = ggml_get_tensor(meta, "per_layer_token_embd.weight");
        if (!t) { continue; }
        rows_file f;
        f.path = argv[i];
        f.at = gguf_get_data_offset(in) + gguf_get_tensor_offset(in, gguf_find_tensor(in, t->name));
        f.row = t->nb[1]; f.width = t->ne[0]; f.count = t->ne[1]; f.size = f.at + ggml_nbytes(t);
        f.unpack = ggml_get_type_traits(t->type)->to_float;
        f.fd = open(argv[i], O_RDONLY);
#ifdef __APPLE__
        f.direct = open(argv[i], O_RDONLY);
        fcntl(f.direct, F_NOCACHE, 1);
#else
        f.direct = open(argv[i], O_RDONLY | O_DIRECT);
#endif
        f.map = (const char *) mmap(nullptr, f.size, PROT_READ, MAP_SHARED, f.fd, 0);
        if (f.fd < 0 || f.direct < 0 || f.map == MAP_FAILED || !f.unpack) { stop(std::string("cannot open ") + argv[i]); }
        madvise((void *) f.map, f.size, MADV_RANDOM);      // as llama.cpp does for tables it reads row by row
        printf("%zu rows of %zu bytes, %.1f GB\n", f.count, f.row, f.count*f.row/1e9);
        return f;
    }
    stop("no part holds per_layer_token_embd.weight");
}

static void by_hint(const rows_file & f, const std::vector<size_t> & rows, std::vector<float> & out, crew & c) {
    const size_t page = sysconf(_SC_PAGESIZE);
    std::vector<size_t> pages;
    for (size_t r : rows) { for (size_t p = (f.at + r*f.row)/page; p <= (f.at + (r + 1)*f.row - 1)/page; ++p) { pages.push_back(p); } }
    std::sort(pages.begin(), pages.end());
    pages.erase(std::unique(pages.begin(), pages.end()), pages.end());
    for (size_t p : pages) { madvise((void *) (f.map + p*page), page, MADV_WILLNEED); }
    const size_t n = c.threads.size();
    c.run(n, [&](size_t j) { for (size_t i = rows.size()*j/n; i < rows.size()*(j + 1)/n; ++i) { f.unpack(f.map + f.at + rows[i]*f.row, &out[i*f.width], f.width); } });
}

static void direct(const rows_file & f, const std::vector<size_t> & rows, std::vector<float> & out, crew & c) {
    std::vector<std::pair<size_t, size_t>> order(rows.size());      // row, place in rows
    for (size_t i = 0; i < rows.size(); ++i) { order[i] = { rows[i], i }; }
    std::sort(order.begin(), order.end());
    auto block_of = [&](size_t i) { return (f.at + order[i].first*f.row)/BLOCK; };
    std::vector<size_t> first;      // where the rows of another block begin: those of one are read together
    for (size_t i = 0; i < order.size(); ++i) { if (i == 0 || block_of(i) != block_of(i - 1)) { first.push_back(i); } }
    first.push_back(order.size());
    std::atomic<bool> failed{false};
    c.run(first.size() - 1, [&](size_t j) {
        alignas(16384) thread_local char data[2*BLOCK];
        const size_t block = block_of(first[j]), end = f.at + (order[first[j + 1] - 1].first + 1)*f.row;     // the last row may reach into the next one
        const size_t want = end > (block + 1)*BLOCK ? 2*BLOCK : BLOCK;
        const ssize_t got = pread(f.direct, data, want, block*BLOCK);
        if (got < 0 || (size_t) got < end - block*BLOCK) { failed = true; return; }
        for (size_t i = first[j]; i < first[j + 1]; ++i) {
            f.unpack(data + f.at + order[i].first*f.row - block*BLOCK, &out[order[i].second*f.width], f.width);
        }
    });
    if (failed) { stop("a read failed"); }
}

int main(int argc, char ** argv) {
    const rows_file f = open_table(argc, argv);
    std::mt19937_64 random(std::random_device{}());
    crew few(4);                        // unpacks what the hint brought, as many threads as llama.cpp computes with
    std::map<int, crew> crews;
    for (int n : { 8, 16, 32, 64 }) { crews.try_emplace(n, n); }
    for (size_t size : { (size_t) 88, (size_t) 67646 }) {
        const int turns = size < 1000 ? 60 : 5;
        std::map<int, std::vector<double>> took;
        std::vector<float> out(size*f.width), again(out.size());
        for (int turn = 0; turn < turns; ++turn) {
            for (int way : { 0, 8, 16, 32, 64 }) {
                std::vector<size_t> rows(size);
                for (size_t & r : rows) { r = random() % f.count; }
                const auto begin = std::chrono::steady_clock::now();
                if (way == 0) { by_hint(f, rows, out, few); } else { direct(f, rows, out, crews.at(way)); }
                took[way].push_back(std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - begin).count());
                if (turn == 0 && way == 16) {
                    by_hint(f, rows, again, few);
                    if (out != again) { stop("the two ways read different numbers"); }
                }
            }
        }
        printf("%zu rows, ms in the middle of %d (fastest, slowest):", size, turns);
        for (auto & [way, ms] : took) {
            std::sort(ms.begin(), ms.end());
            printf("  %s %.2f (%.2f, %.2f)", way == 0 ? "hint" : std::to_string(way).c_str(), ms[ms.size()/2], ms.front(), ms.back());
        }
        printf("\n");
    }
}
