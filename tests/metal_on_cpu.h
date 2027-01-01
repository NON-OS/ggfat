// Enough of Apple's shader language to run a compute kernel on the processor, one lane after the other. A group of 32 lanes runs three
// times: first every lane writes its share of the threadgroup memory, for a kernel with a barrier behind that; then what each lane hands
// to simd_sum is added up; and the third time every lane gets the sum.
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <initializer_list>
#include <vector>

#define kernel
#define device
#define thread
#define threadgroup
#define constant const
#define FOR_UNROLL(x) for (x)
#define threadgroup_barrier(x)
#define QK_K 256
typedef _Float16 half;
typedef half ggml_half;
typedef uint16_t ushort;
using std::min;

struct uint3 { uint32_t x, y, z; };
struct short4 { short v[4]; short4(int a, int b, int c, int d) : v{(short) a, (short) b, (short) c, (short) d} {} };
struct float4 {
    float v[4];
    float4() = default;
    float4(float a, float b, float c, float d) : v{a, b, c, d} {}
    explicit float4(const short4 & s) : v{(float) s.v[0], (float) s.v[1], (float) s.v[2], (float) s.v[3]} {}
    float4 & operator+=(const float4 & o) { for (int i = 0; i < 4; ++i) { v[i] += o.v[i]; } return *this; }
};
inline float4 operator*(const float4 & a, const float4 & b) { return { a.v[0]*b.v[0], a.v[1]*b.v[1], a.v[2]*b.v[2], a.v[3]*b.v[3] }; }
inline float4 operator*(const float4 & a, float b) { return a*float4(b, b, b, b); }
inline float sum(const float4 & a) { return a.v[0] + a.v[1] + a.v[2] + a.v[3]; }
inline float dot(const float4 & a, const float4 & b) { return sum(a*b); }

static int                turn;       // 0, 1 or 2
static size_t             calls;       // of simd_sum, in this lane
static std::vector<float> summed;
inline float simd_sum(float x) {
    if (calls == summed.size()) { summed.push_back(0); }
    if (turn == 1) { summed[calls] += x; }
    return summed[calls++];
}

template<typename F> void simdgroup(F lane) {
    summed.clear();
    for (turn = 0; turn < 3; ++turn) {
        for (int i = 0; i < 32; ++i) { calls = 0; lane(i); }
    }
}
