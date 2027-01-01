// A GPU for split_main.cpp that does its work as late as it is allowed to. What is queued runs in order, but only when
// the engine waits for it or when the test lets a few steps run. Data is read from its source at that moment, not when it
// was queued. So a slot that is written too early or a list that changes too early shows up as a wrong expert.
#include <cstring>
#include <deque>
#include <functional>

#include "ggml.h"
#include "ggml-backend.h"

struct ggml_backend { int unused; };
struct ggml_backend_buffer { bool host; };
struct ggml_backend_event { uint64_t at; };

static std::deque<std::function<void()>> gpu_queue;
static uint64_t gpu_queued = 0, gpu_done = 0;

static void gpu_add(std::function<void()> step) {
    gpu_queue.push_back(std::move(step));
    gpu_queued++;
}

static void gpu_run_until(uint64_t n) {
    while (gpu_done < n) {
        auto step = std::move(gpu_queue.front());
        gpu_queue.pop_front();
        step();
        gpu_done++;
    }
}

extern "C" {
void ggml_backend_synchronize(ggml_backend_t) { gpu_run_until(gpu_queued); }
void ggml_backend_tensor_set_async(ggml_backend_t, ggml_tensor * t, const void * data, size_t off, size_t n) {
    gpu_add([=] { memcpy((uint8_t *) t->data + off, data, n); });
}
void ggml_backend_tensor_get_async(ggml_backend_t, const ggml_tensor * t, void * data, size_t off, size_t n) {
    gpu_add([=] { memcpy(data, (const uint8_t *) t->data + off, n); });
}
ggml_backend_dev_t ggml_backend_get_device(ggml_backend_t) { return nullptr; }
ggml_backend_event_t ggml_backend_event_new(ggml_backend_dev_t) { return new ggml_backend_event { 0 }; }
void ggml_backend_event_free(ggml_backend_event_t e) { delete e; }
void ggml_backend_event_record(ggml_backend_event_t e, ggml_backend_t) { e->at = gpu_queued; }
void ggml_backend_event_synchronize(ggml_backend_event_t e) { gpu_run_until(e->at); }
bool ggml_backend_buffer_is_host(ggml_backend_buffer_t b) { return b->host; }
const char * ggml_backend_buffer_name(ggml_backend_buffer_t) { return "late GPU"; }
void * ggml_backend_buffer_get_base(ggml_backend_buffer_t) { return nullptr; }
void ggml_backend_buffer_free(ggml_backend_buffer_t) {}
}
