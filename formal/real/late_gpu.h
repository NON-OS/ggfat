// A GPU for split_main.cpp that does its work as late as it is allowed to. What is queued runs in order, but only when
// the engine waits for it or when the test lets a few steps run. Data is read from its source at that moment, not when it
// was queued. So a slot that is written too early or a list that changes too early shows up as a wrong expert.
#include <cstring>
#include <deque>
#include <functional>
#include <vector>

#include "ggml.h"
#include "ggml-backend.h"

struct ggml_backend { int unused; };
struct ggml_backend_buffer { bool host; std::vector<uint8_t> memory = {}; };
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
void ggml_backend_buffer_free(ggml_backend_buffer_t b) { delete b; }
enum ggml_status ggml_backend_view_init(ggml_tensor * t) {
    t->buffer = t->view_src->buffer;
    t->data = (uint8_t *) t->view_src->data + t->view_offs;
    return GGML_STATUS_SUCCESS;
}
void ggml_backend_tensor_copy_async(ggml_backend_t, ggml_backend_t, const ggml_tensor * from, ggml_tensor * to) {
    gpu_add([a = from->data, b = to->data, n = ggml_nbytes(from)] { memcpy(b, a, n); });     // the two views may be gone by then
}
}
