#define _GNU_SOURCE
#include <dlfcn.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unwind.h>

extern int64_t asm_rsp_bridge(int64_t mode);

struct Trace {
    const char *names[32];
    int count;
};

static _Unwind_Reason_Code trace_cb(struct _Unwind_Context *ctx, void *arg) {
    struct Trace *t = (struct Trace *)arg;
    uintptr_t ip = _Unwind_GetIP(ctx);
    if (ip == 0 || t->count >= 32) {
        return _URC_END_OF_STACK;
    }
    Dl_info info;
    const char *name = "<unknown>";
    if (dladdr((void *)(ip - 1), &info) && info.dli_sname) {
        name = info.dli_sname;
    }
    t->names[t->count++] = name;
    return _URC_NO_REASON;
}

static const char *const EXPECTED[] = {
    "target_leaf",
    "asm_leave_bridge",
    "asm_rbp_bridge",
    "asm_rsp_bridge",
    "c_outer",
    "main",
};

__attribute__((noinline))
int64_t target_leaf(int64_t mode) {
    struct Trace t;
    t.count = 0;
    _Unwind_Backtrace(trace_cb, &t);

    int want = (int)(sizeof(EXPECTED) / sizeof(EXPECTED[0]));
    int pos = 0;
    for (int i = 0; i < t.count && pos < want; i++) {
        if (strcmp(t.names[i], EXPECTED[pos]) == 0) {
            pos++;
        }
    }
    if (pos != want) {
        fprintf(stderr, "unexpected backtrace (%d frames):\n", t.count);
        for (int i = 0; i < t.count; i++) {
            fprintf(stderr, "  #%d %s\n", i, t.names[i]);
        }
        abort();
    }
    return mode + 7;
}

__attribute__((noinline))
int64_t c_outer(int64_t mode) {
    int64_t r = asm_rsp_bridge(mode);
    asm volatile("" : "+r"(r));
    return r;
}

int main(void) {
    if (c_outer(0) != 99) {
        fprintf(stderr, "early return failed\n");
        return 1;
    }
    if (c_outer(5) != 5 + 7 + 1 + 10 + 100) {
        fprintf(stderr, "full bridge call failed\n");
        return 2;
    }
    return 0;
}
