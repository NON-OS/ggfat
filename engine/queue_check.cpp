// Runs the real engine on a graphics card made of software: a thread that works off a queue in order, memory of its own kind, events,
// and the gate of the hand-over. So a wait that never ends, a read that comes too late or a map in the wrong place shows without a Mac.
//
//   queue_check model.gguf MiB          prints a hash of every probability the model gave, and what the expert cache did
//
// The hash must be the same with and without LLAMA_MOE_QUEUE=1 LLAMA_MOE_HANDOVER=1, and "gates" above 0 with them. Use a small
// mixture of experts and a cache that holds about half of its experts. It says nothing about speed, nor about the Metal code.
// To build it, in a llama.cpp with the patch that was built with cmake -B build -DBUILD_SHARED_LIBS=OFF -DGGML_VULKAN=OFF:
//   g++ -O1 -std=c++17 -I include -I ggml/include -I ggml/src -I ggml/src/ggml-cpu engine/queue_check.cpp -o queue_check
//     build/src/libllama.a build/ggml/src/libggml.a build/ggml/src/libggml-cpu.a build/ggml/src/libggml-base.a -lgomp -lpthread -ldl -lm
#include "ggml-backend-impl.h"
#include "ggml-cpu.h"
#include "ggml-impl.h"
#include "llama.h"

#include <unistd.h>

#include <condition_variable>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <deque>
#include <functional>
#include <mutex>
#include <random>
#include <string>
#include <thread>
#include <vector>

namespace {

struct queue {
    std::mutex m;
    std::condition_variable cv;
    std::deque<std::function<void()>> todo;
    bool busy = false;
    uint64_t gates = 0, opened = 0;

    void push(std::function<void()> f) {
        std::lock_guard<std::mutex> lock(m);
        todo.push_back(std::move(f));
        cv.notify_all();
    }
    void drain() {
        std::unique_lock<std::mutex> lock(m);
        cv.wait(lock, [&] { return todo.empty() && !busy; });
    }
    void run() {
        std::mt19937 late(7);
        for (;;) {
            std::function<void()> f;
            {
                std::unique_lock<std::mutex> lock(m);
                busy = false;
                cv.notify_all();
                cv.wait(lock, [&] { return !todo.empty(); });
                f = std::move(todo.front());
                todo.pop_front();
                busy = true;
            }
            usleep(late() % 200);      // the queue and the CPU must not depend on who is first
            f();
        }
    }
} q;

struct event { std::mutex m; std::condition_variable cv; uint64_t asked = 0, reached = 0; };

ggml_backend_t cpu;
ggml_backend_buffer_type buft;
ggml_backend_device dev;
ggml_backend_reg reg;

void * buffer_base(ggml_backend_buffer_t b) { return b->context; }

ggml_backend_buffer_t buffer_new(ggml_backend_buffer_type_t t, size_t size) {
    ggml_backend_buffer_i i = {};
    i.free_buffer   = [](ggml_backend_buffer_t b) { free(b->context); };
    i.get_base      = buffer_base;
    i.memset_tensor = [](ggml_backend_buffer_t, ggml_tensor * x, uint8_t v, size_t o, size_t n) { memset((char *) x->data + o, v, n); };
    i.set_tensor    = [](ggml_backend_buffer_t, ggml_tensor * x, const void * d, size_t o, size_t n) { memcpy((char *) x->data + o, d, n); };
    i.get_tensor    = [](ggml_backend_buffer_t, const ggml_tensor * x, void * d, size_t o, size_t n) { memcpy(d, (const char *) x->data + o, n); };
    i.clear         = [](ggml_backend_buffer_t b, uint8_t v) { memset(b->context, v, b->size); };
    return ggml_backend_buffer_init(t, i, aligned_alloc(64, GGML_PAD(size + 64, 64)), size);
}

void set_async(ggml_backend_t, ggml_tensor * x, const void * d, size_t o, size_t n) {
    std::vector<char> copy((const char *) d, (const char *) d + n);        // as Metal does, when it is queued
    q.push([=] { memcpy((char *) x->data + o, copy.data(), n); });
}

void * hold(ggml_backend_t, ggml_tensor * x, size_t n, int) {
    void * from = calloc(1, n);     // never freed: a map written too late must give wrong numbers and not a crash
    void * to   = x->data;
    std::lock_guard<std::mutex> lock(q.m);
    const uint64_t gate = ++q.gates;
    q.todo.push_back([=] {
        {
            std::unique_lock<std::mutex> wait(q.m);
            q.cv.wait(wait, [&] { return q.opened >= gate; });
        }
        memcpy(to, from, n);
    });
    q.cv.notify_all();
    return from;
}

void open_gate(ggml_backend_t) {
    std::lock_guard<std::mutex> lock(q.m);
    q.opened = q.gates;
    q.cv.notify_all();
}

const char * name(ggml_backend_dev_t) { return "MTL0"; }

ggml_backend_t backend_new(ggml_backend_dev_t d, const char *) {
    static uint8_t id[16] = "soft queue";
    auto * b = new ggml_backend {};
    b->guid   = &id;
    b->device = d;
    b->iface.get_name         = [](ggml_backend_t) { return "MTL0"; };
    b->iface.free             = [](ggml_backend_t x) { q.drain(); delete x; };
    b->iface.set_tensor_async = set_async;
    b->iface.get_tensor_async = [](ggml_backend_t, const ggml_tensor * x, void * to, size_t o, size_t n) {
        q.push([=] { memcpy(to, (const char *) x->data + o, n); });
    };
    b->iface.synchronize   = [](ggml_backend_t) { q.drain(); };
    b->iface.graph_compute = [](ggml_backend_t, ggml_cgraph * g) {
        ggml_cgraph copy = *g;
        q.push([copy]() mutable { GGML_ASSERT(ggml_backend_graph_compute(cpu, &copy) == GGML_STATUS_SUCCESS); });
        return GGML_STATUS_SUCCESS;
    };
    b->iface.event_record = [](ggml_backend_t, ggml_backend_event_t e) {
        auto * x = (event *) e->context;
        const uint64_t n = ++x->asked;
        q.push([=] { std::lock_guard<std::mutex> lock(x->m); x->reached = n; x->cv.notify_all(); });
    };
    return b;
}

void make_device() {
    cpu = ggml_backend_cpu_init();
    ggml_backend_cpu_set_n_threads(cpu, 2);

    buft.device = &dev;
    buft.iface.get_name      = [](ggml_backend_buffer_type_t) { return "MTL0"; };
    buft.iface.alloc_buffer  = buffer_new;
    buft.iface.get_alignment = [](ggml_backend_buffer_type_t) -> size_t { return 64; };

    dev.reg = &reg;
    dev.iface.get_name        = name;
    dev.iface.get_description = name;
    dev.iface.get_memory      = [](ggml_backend_dev_t, size_t * f, size_t * t) { *f = *t = (size_t) 8 << 30; };
    dev.iface.get_type        = [](ggml_backend_dev_t) { return GGML_BACKEND_DEVICE_TYPE_GPU; };
    dev.iface.get_props       = [](ggml_backend_dev_t d, ggml_backend_dev_props * p) {
        *p = {};
        p->name = p->description = "MTL0";
        p->type = GGML_BACKEND_DEVICE_TYPE_GPU;
        d->iface.get_memory(d, &p->memory_free, &p->memory_total);
        p->caps.async = p->caps.events = p->caps.mmap_support = true;
    };
    dev.iface.init_backend    = backend_new;
    dev.iface.get_buffer_type = [](ggml_backend_dev_t) { return &buft; };
    dev.iface.supports_op     = [](ggml_backend_dev_t, const ggml_tensor *) { return true; };
    dev.iface.supports_buft   = [](ggml_backend_dev_t, ggml_backend_buffer_type_t t) { return t == &buft; };
    dev.iface.event_new       = [](ggml_backend_dev_t d) { return new ggml_backend_event { d, new event }; };
    dev.iface.event_free      = [](ggml_backend_dev_t, ggml_backend_event_t e) { delete (event *) e->context; delete e; };
    dev.iface.event_synchronize = [](ggml_backend_dev_t, ggml_backend_event_t e) {
        auto * x = (event *) e->context;
        std::unique_lock<std::mutex> lock(x->m);
        x->cv.wait(lock, [&] { return x->reached >= x->asked; });
    };

    reg.api_version = GGML_BACKEND_API_VERSION;
    reg.iface.get_name         = [](ggml_backend_reg_t) { return "MTL"; };
    reg.iface.get_device_count = [](ggml_backend_reg_t) -> size_t { return 1; };
    reg.iface.get_device       = [](ggml_backend_reg_t, size_t) { return &dev; };
    reg.iface.get_proc_address = [](ggml_backend_reg_t, const char * n) -> void * {
        return strcmp(n, "ggml_metal_nonos_hold") == 0 ? (void *) hold : strcmp(n, "ggml_metal_nonos_open") == 0 ? (void *) open_gate : nullptr;
    };
    ggml_backend_register(&reg);
}

uint64_t hash = 1469598103934665603ull;

void pass(llama_context * ctx, std::vector<llama_token> tokens, int n_vocab) {
    llama_batch b = llama_batch_get_one(tokens.data(), (int) tokens.size());
    GGML_ASSERT(llama_decode(ctx, b) == 0);
    const auto * p = (const uint8_t *) llama_get_logits(ctx);
    for (size_t i = 0; i < n_vocab*sizeof(float); ++i) { hash = (hash ^ p[i])*1099511628211ull; }
}

}

int main(int argc, char ** argv) {
    if (argc != 3) { fprintf(stderr, "queue_check model.gguf MiB\n"); return 1; }
    alarm(50);      // a wait that never ends
    std::thread([] { q.run(); }).detach();
    llama_backend_init();
    make_device();

    llama_model_tensor_buft_override experts[] = { { "\\.ffn_(up|down|gate)_exps", ggml_backend_cpu_buffer_type() }, { nullptr, nullptr } };
    ggml_backend_dev_t devices[] = { &dev, nullptr };
    auto mp = llama_model_default_params();
    mp.devices = devices;
    mp.n_gpu_layers = 99;
    mp.tensor_buft_overrides = experts;
    llama_model * model = llama_model_load_from_file(argv[1], mp);
    GGML_ASSERT(model != nullptr);
    auto cp = llama_context_default_params();
    cp.n_ctx = 256;
    cp.moe_cache_size = (size_t) atoi(argv[2]) << 20;
    llama_context * ctx = llama_init_from_model(model, cp);
    GGML_ASSERT(ctx != nullptr);

    const llama_vocab * vocab = llama_model_get_vocab(model);
    const int n_vocab = llama_vocab_n_tokens(vocab);
    const std::string text = "Once upon a time there was a little dog who lived in a big red house by the sea. Every morning he ran to the "
        "water and looked at the boats. One day a boat came near, and a girl called his name. He was happy and ran to her. They played all day";
    std::vector<llama_token> ids(200);
    ids.resize(llama_tokenize(vocab, text.data(), (int) text.size(), ids.data(), (int) ids.size(), true, false));
    size_t at = 0;
    // a prompt, then passes of every size a guess can have, and single tokens
    for (size_t n : { 20, 1, 1, 7, 1, 4, 2, 8, 1, 1, 5, 3 }) {
        n = std::min(n, ids.size() - at);
        if (n > 0) { pass(ctx, { ids.begin() + at, ids.begin() + at + n }, n_vocab); }
        at += n;
    }
    printf("probabilities %016llx after %zu tokens, %llu gates\n", (unsigned long long) hash, at, (unsigned long long) q.gates);
    llama_free(ctx);
    llama_model_free(model);
    fflush(nullptr);
    _exit(0);       // the queue has no end
}
