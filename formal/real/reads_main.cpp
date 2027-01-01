// Runs the engine's own prompt reads on the cases of tests/test_formal_reads.py and notes every request to the disk.
//   reads_main model-file
// One case per line: way, start of the tensor in the file, bytes of an expert, then one 0 or 1 for each expert: is it wanted.
//   direct   llama_moe_fast_upload into memory the processor can write
//   staged   the same for a GPU with memory of its own
//   ahead    the read-ahead for long prompts
// Each line that comes back holds the requests, offset:bytes. Every wanted byte and every other one is looked at.
#include <sys/syscall.h>
#include <unistd.h>

#include <iostream>
#include <sstream>

#include "late_gpu.h"
#include "moe_cache_impl.inc"

static std::mutex asked_mutex;
static std::vector<std::pair<size_t, size_t>> asked;

extern "C" ssize_t pread(int fd, void * to, size_t n, off_t off) {
    {
        std::lock_guard<std::mutex> lock(asked_mutex);
        asked.push_back({ (size_t) off, n });
    }
    return syscall(SYS_pread64, fd, to, n, off);
}

int main(int, char ** argv) {
    llama_file file(argv[1], "rb");
    llama_mmap map(&file, 0, false);
    ggml_backend backend;
    for (std::string line; std::getline(std::cin, line); ) {
        std::stringstream in(line);
        std::string way, wanted;
        size_t start, bytes;
        in >> way >> start >> bytes >> wanted;
        ggml_backend_buffer buf { way == "direct" };
        ggml_context * ctx = ggml_init({ 1u << 16, nullptr, true });
        ggml_tensor * src = ggml_new_tensor_3d(ctx, GGML_TYPE_I8, bytes, 1, wanted.size());
        ggml_tensor * dst = ggml_dup_tensor(ctx, src);
        src->data = (uint8_t *) map.addr() + start;
        dst->buffer = &buf;
        std::vector<uint8_t> memory;
        asked.clear();
        bool ok;
        if (way == "ahead") {
            moe_prompt_reader::item x;
            x.w = src;
            for (char c : wanted) {
                x.have.push_back(c == '1');
            }
            ok = moe_prompt_reader::read(x);
            dst->data = x.mem.get();
            for (size_t e = 0; ok && e < wanted.size(); ++e) {
                ok = wanted[e] == '0' || memcmp(x.mem.get() + e*bytes, (uint8_t *) src->data + e*bytes, bytes) == 0;
            }
        } else {
            memory.assign(ggml_nbytes(dst), 0xEE);
            dst->data = memory.data();
            std::vector<std::pair<size_t, size_t>> ranges;
            for (size_t e = 0; e < wanted.size(); ++e) {
                if (wanted[e] == '1') {
                    if (!ranges.empty() && ranges.back().first + ranges.back().second == e*bytes) {
                        ranges.back().second += bytes;
                    } else {
                        ranges.push_back({ e*bytes, bytes });
                    }
                }
            }
            ok = llama_moe_fast_upload(&backend, src, dst, ranges);
            for (size_t e = 0; ok && e < wanted.size(); ++e) {
                const uint8_t * got = memory.data() + e*bytes;
                ok = wanted[e] == '1' ? memcmp(got, (uint8_t *) src->data + e*bytes, bytes) == 0
                                      : std::all_of(got, got + bytes, [](uint8_t b) { return b == 0xEE; });
            }
        }
        std::sort(asked.begin(), asked.end());
        std::cout << (ok ? "" : "WRONG BYTES ");
        for (size_t i = 0; i < asked.size(); ++i) {
            std::cout << (i > 0 ? "," : "") << asked[i].first << ":" << asked[i].second;
        }
        std::cout << "\n";
        ggml_free(ctx);
    }
    std::cout.flush();
    _exit(0);
}
