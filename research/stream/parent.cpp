// Requests go out on stdout, one per line, and the parent answers each group with a dot on stdin:
//   layer N                    the experts of layer N
//   page OFFSET LENGTH PATH    part of the lookup table, any number of these
//   go                         after the pages
#include "parent.h"

#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <sys/mman.h>
#include <sys/syscall.h>
#include <unistd.h>

static constexpr size_t PAGE_BYTES = 4096;
static bool asking  = false;
static bool pending = false;                // pages were asked for, "go" was not said yet

void fail(const std::string & why) {
    fprintf(stderr, "walk: %s\n", why.c_str());
    exit(1);
}

static void wait_for_answer() {
    fflush(stdout);
    if (getchar() != '.') {
        fail("the feeder stopped");
    }
}

void ask_for_pages(bool on) {
    asking = on;
}

void wait_for_pages() {
    if (pending) {
        pending = false;
        printf("go\n");
        wait_for_answer();
    }
}

void wait_for_layer(int layer) {
    printf("layer %d\n", layer);
    wait_for_answer();
}

struct mapping {
    unsigned long begin, end, offset;       // addresses, and where in the file they start
    std::string path;
};

static mapping find_mapping(uintptr_t address) {
    std::ifstream maps("/proc/self/maps");
    for (std::string line; std::getline(maps, line);) {
        mapping m;
        int path = 0;
        if (sscanf(line.c_str(), "%lx-%lx %*s %lx %*s %*s %n", &m.begin, &m.end, &m.offset, &path) == 3 &&
                address >= m.begin && address < m.end) {
            m.path = line.substr(path);
            return m;
        }
    }
    fail("asked to prefetch memory that is not a file");
}

// These three replace libc's. llama.cpp announces the table rows it is about to read with madvise. While it loads it
// asks for whole files with the other two, which would fill memory with the holes of a sparse copy.
extern "C" int madvise(void * address, size_t length, int advice) noexcept {
    if (!asking || advice != MADV_WILLNEED) {
        return (int) syscall(SYS_madvise, address, length, advice);
    }
    static mapping m = find_mapping((uintptr_t) address);
    const uintptr_t first = (uintptr_t) address;
    if (first < m.begin || first >= m.end) {
        m = find_mapping(first);
    }
    for (size_t at = 0; at < length; at += PAGE_BYTES) {
        printf("page %zu %zu %s\n", (size_t) (first - m.begin + m.offset + at), PAGE_BYTES, m.path.c_str());
    }
    pending = true;
    return 0;
}

extern "C" int posix_madvise(void *, size_t, int) noexcept {
    return 0;
}

extern "C" void * mmap(void * address, size_t length, int protection, int flags, int file, off_t offset) noexcept {
    return (void *) syscall(SYS_mmap, address, length, protection, flags & ~MAP_POPULATE, file, offset);
}
