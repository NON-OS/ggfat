// The cache for stops_main.cpp: the engine's class llama_moe_cache, with a small model of two kinds of layers in a real file.
// Only its constructor is made up, because the real one needs a loaded model. `size` is the number of slots of each kind.
// As in the engine the cache owns its slots and its maps, and the experts belong to the model.
#include "late_gpu.h"
#include "moe_cache_impl.inc"
#include "moe_cache_class.inc"

static constexpr int LAYERS = 6, EXPERTS = 12, USED = 3, TENSORS = 3;
static constexpr size_t SIZE[TENSORS] = { 20000, 300, 9000 };   // not whole pages, as in a model file

static uint8_t byte_of(int il, int ip, int e, size_t i) { return (uint8_t) (i*7 + il*53 + ip*101 + e*29 + (i >> 8)*13); }

static struct small_model {
    ggml_context * ctx = ggml_init({ 1u << 20, nullptr, true });
    ggml_backend_buffer host { true };
    bool writable = false;                          // the processor writes into the memory of the GPU, as on a Mac
    ggml_tensor * experts[LAYERS][TENSORS];

    void open(uint8_t * file) {                     // the experts of all layers, one tensor after the other
        for (auto & l : experts) {
            for (int ip = 0; ip < TENSORS; ++ip) {
                l[ip] = ggml_new_tensor_3d(ctx, GGML_TYPE_I8, SIZE[ip], 1, EXPERTS);
                l[ip]->buffer = &host;
                l[ip]->data = file;
                file += ggml_nbytes(l[ip]);
            }
        }
    }
} the_model;

static ggml_tensor * own(ggml_context * ctx, ggml_backend_buffer * buf, ggml_type type, int64_t a, int64_t n, size_t & at) {
    ggml_tensor * t = ggml_new_tensor_3d(ctx, type, a, type == GGML_TYPE_I32 ? n : 1, type == GGML_TYPE_I32 ? 1 : n);
    t->buffer = buf;
    t->data = buf->memory.data() + at;
    at += ggml_nbytes(t);
    return t;
}

llama_moe_cache::llama_moe_cache(const llama_model &, bool, const std::vector<ggml_backend_t> & backends, const std::vector<ggml_backend_buffer_type_t> &, size_t size, float) :
    pimpl(new impl()) {
    auto & c = *pimpl;
    c.n_expert_used = USED;
    c.layers.resize(LAYERS);
    c.devices.emplace_back();
    auto & d = c.devices[0];
    d.backend = backends[0];
    d.ctx.reset(ggml_init({ 1u << 16, nullptr, true }));
    d.buf.reset(new ggml_backend_buffer { the_model.writable, std::vector<uint8_t>(2*size*(SIZE[0] + SIZE[1] + SIZE[2])) });
    c.ctx_host.reset(ggml_init({ 1u << 16, nullptr, true }));
    c.buf_host.reset(new ggml_backend_buffer { true, std::vector<uint8_t>(2*LAYERS*EXPERTS*sizeof(int32_t)) });
    c.ctx_views.reset(ggml_init({ 4096, nullptr, true }));
    c.groups.resize(2);
    size_t at = 0, at_host = 0;
    for (auto & g : c.groups) {
        g.id = 0;
        g.n_slots = (int32_t) size;
        for (int ip = 0; ip < TENSORS; ++ip) {
            g.banks.push_back(own(d.ctx.get(), d.buf.get(), GGML_TYPE_I8, SIZE[ip], g.n_slots, at));
        }
        g.scale_banks.resize(TENSORS);
        g.scale_rows.resize(TENSORS);
        g.lru.init(LAYERS, EXPERTS, g.n_slots);
    }
    for (int il = 0; il < LAYERS; ++il) {
        auto & l = c.layers[il];
        l.ig = il % 2;
        auto & g = c.groups[l.ig];
        g.layers.push_back(il);
        l.experts.assign(the_model.experts[il], the_model.experts[il] + TENSORS);
        l.scales.resize(TENSORS);
        l.n_used = USED;
        for (int ip = 0; ip < TENSORS; ++ip) {
            c.bindings[l.experts[ip]] = { il, ip, g.banks[ip], {} };
        }
        l.slot_map = own(c.ctx_host.get(), c.buf_host.get(), GGML_TYPE_I32, 1, EXPERTS, at_host);
        std::fill_n((int32_t *) l.slot_map->data, EXPERTS, g.lru.empty);
        g.lru.slot_map[il] = (int32_t *) l.slot_map->data;
        c.layer_of[l.slot_map] = { il, false };
        if (moe_split_enabled()) {
            l.slot_map_b = own(c.ctx_host.get(), c.buf_host.get(), GGML_TYPE_I32, 1, EXPERTS, at_host);
            c.split_of[l.slot_map_b] = il;
        }
    }
}
