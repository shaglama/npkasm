#include <cstdint>
#include <cstdio>
#include <cstdlib>

struct Boom {
    int code;
};

extern "C" int64_t asm_rsp_bridge(int64_t mode);

extern "C" __attribute__((noinline))
int64_t target_leaf(int64_t mode) {
    if (mode < 0) {
        throw Boom{static_cast<int>(-mode)};
    }
    return mode + 3;
}

// Keep all five GPR callee-saved registers pinned to known canaries across the
// call so C++ unwinding through the three assembly %procs must restore every
// one of them from .eh_frame.
__attribute__((noinline))
static int64_t invoke_with_canaries(int64_t mode, uint64_t *after) {
    uint64_t v_rbx = 0x0123456789abcdefULL;
    uint64_t v_r12 = 0x1122334455667788ULL;
    uint64_t v_r13 = 0x2233445566778899ULL;
    uint64_t v_r14 = 0x33445566778899aaULL;
    uint64_t v_r15 = 0x445566778899aabbULL;
    int64_t result = 0;

    // Force values into live C++ variables across the try/catch boundary;
    // the empty asm barriers keep the compiler from rematerializing constants.
    asm volatile("" : "+r"(v_rbx), "+r"(v_r12), "+r"(v_r13), "+r"(v_r14), "+r"(v_r15));
    try {
        result = asm_rsp_bridge(mode);
    } catch (const Boom &b) {
        asm volatile("" : "+r"(v_rbx), "+r"(v_r12), "+r"(v_r13), "+r"(v_r14), "+r"(v_r15));
        after[0] = v_rbx;
        after[1] = v_r12;
        after[2] = v_r13;
        after[3] = v_r14;
        after[4] = v_r15;
        return -b.code;
    }
    after[0] = v_rbx;
    after[1] = v_r12;
    after[2] = v_r13;
    after[3] = v_r14;
    after[4] = v_r15;
    return result;
}

int main() {
    static const uint64_t WANT[5] = {
        0x0123456789abcdefULL,
        0x1122334455667788ULL,
        0x2233445566778899ULL,
        0x33445566778899aaULL,
        0x445566778899aabbULL,
    };
    uint64_t got[5] = {0, 0, 0, 0, 0};

    int64_t ok = invoke_with_canaries(10, got);
    if (ok != 10 + 3 + 1 + 10 + 100) {
        std::fprintf(stderr, "normal path returned %lld\n", (long long)ok);
        return 1;
    }
    for (int i = 0; i < 5; i++) {
        if (got[i] != WANT[i]) {
            std::fprintf(stderr, "normal path clobbered canary %d\n", i);
            return 2;
        }
    }

    int64_t caught = invoke_with_canaries(-42, got);
    if (caught != -42) {
        std::fprintf(stderr, "throw path returned %lld, want -42\n", (long long)caught);
        return 3;
    }
    for (int i = 0; i < 5; i++) {
        if (got[i] != WANT[i]) {
            std::fprintf(stderr, "throw path corrupted canary %d: got 0x%llx want 0x%llx\n",
                         i, (unsigned long long)got[i], (unsigned long long)WANT[i]);
            return 4;
        }
    }
    return 0;
}
